"""
Argentina Food Data Extractor

This script extracts food-related data from Argentina's Ministry of Agriculture, Livestock and Fisheries (MAGYP).
The data includes slaughter numbers, production, consumption, and exports.

Data Source:
https://www.magyp.gob.ar/sitio/areas/ss_ganaderia/archivos/
"""

import pandas as pd
import requests as rq
import numpy as np
import sys
from datetime import datetime, timedelta
import ssl
import warnings
import logging
import urllib3
from pathlib import Path
from typing import Optional
from import_utils import ensure_datasets_dir, save_dataset

# Offline compatibility. Tolerant to import failure so extractor still runs.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from offline_io import track_run, record_series  # noqa: E402
OFFLINE_ENABLED = True

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Suppress warnings
warnings.filterwarnings("ignore")
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def create_session() -> rq.Session:
    """Create a requests session with default headers."""
    session = rq.Session()
    
    session.headers.update({
        'Upgrade-Insecure-Requests': '1',
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
        'sec-ch-ua': '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
        'sec-ch-ua-mobile': '?0',
        'sec-ch-ua-platform': '"Windows"',
    })
    
    return session

def fetch_data(session: rq.Session) -> Optional[pd.DataFrame]:
    """
    Fetch food data from the updated MAGYP data source.
    
    Args:
        session: Requests session
    
    Returns:
        DataFrame with food data or None if fetch fails
    """
    url = 'https://www.magyp.gob.ar/sitio/areas/ss_ganaderia/archivos/Principales_indicadores_bovinos_desde_1990_MENSUAL.xls'
    
    try:
        response = session.get(url, verify=True)
        response.raise_for_status()
        
        df = pd.read_excel(response.content, skiprows=2)
        df.columns = ['Index', 'Date', 'Slaughter_heads', 'Perc_Female', 'Production_k_tons',
                     'MeatWeight', 'CattlePrice_ARS', 'CattlePrice_USD', 'WeightLive',
                     'Consumption_k_tons', 'Consumption_per_capta', 'Consumption_per_capta_per_year',
                     'ExportVolume', 'ExportValue', 'PriceOfExports']
        
        # Clean and process the data
        df = df.drop(['Index', 'CattlePrice_ARS', 'Consumption_per_capta_per_year'], axis=1)
        df.drop(df.index[:2], inplace=True)
        df = df.dropna()
        df['Date'] = pd.to_datetime(df['Date'])
        df = df[df.Slaughter_heads > 0]
        
        logger.info("Successfully fetched data from updated MAGYP source")
        return df
        
    except Exception as e:
        logger.error(f"Error fetching data from updated source: {str(e)}")
        return None

def validate_data(df: pd.DataFrame) -> bool:
    """
    Validate the extracted data.
    
    Args:
        df: DataFrame to validate
    
    Returns:
        bool: True if validation passes, False otherwise
    """
    if df.empty:
        logger.error("Validation failed: DataFrame is empty")
        return False
    
    # Check for missing values
    missing = df.isnull().sum()
    if missing.any():
        logger.warning(f"Missing values found:\n{missing[missing > 0]}")
    
    # Check for invalid dates
    invalid_dates = df[~df['Date'].between('1990-01-01', datetime.today())]
    if not invalid_dates.empty:
        logger.error(f"Invalid dates found:\n{invalid_dates['Date'].unique()}")
        return False
    
    return True

def extract_argentina_food() -> pd.DataFrame:
    """
    Extract Argentina food data from MAGYP.
    
    Returns:
        DataFrame with food data
    """
    session = create_session()
    
    # Fetch data from the updated source
    df = fetch_data(session)
    
    if df is None:
        raise Exception("Failed to fetch data from updated MAGYP source")
    
    if not validate_data(df):
        raise Exception("Data validation failed")
    
    return df

def save_data(df: pd.DataFrame) -> None:
    """
    Save the extracted data to CSV.
    
    Args:
        df: DataFrame to save
    """
    datasets_dir = ensure_datasets_dir()
    file_path = datasets_dir / 'AR_FOOD.csv'
    
    save_dataset(df, file_path, index=False)
    logger.info(f"Data saved to {file_path}")

def main():
    """Main function to run the extractor."""
    with track_run("ar_food") as stats:
        try:
            df = extract_argentina_food()
            save_data(df)

            # Prepare offline compatibility data. Wide-format frame has 12 metric columns;
            # melt to long with dims.metric. Single series id AR_FOOD.
            metric_cols = [c for c in df.columns if c != "Date"]
            long = (
                df.melt(id_vars=["Date"], value_vars=metric_cols,
                        var_name="metric", value_name="value")
                  .dropna(subset=["value"])
                  .assign(
                      date=lambda d: pd.to_datetime(d["Date"]).dt.date,
                      dims=lambda d: d["metric"].map(lambda m: {"metric": m}),
                  )
                  [["date", "value", "dims"]]
            )
            result = record_series(long, series_id="AR_FOOD",
                                   run_id=stats["run_id"])
            stats["rows_written"] += result.rows_written
            stats["rows_added"]   += result.rows_added
            stats["rows_revised"] += result.rows_revised

            logger.info("Argentina food data extraction completed successfully")
        except Exception as e:
            logger.error(f"Error in Argentina food data extraction: {str(e)}")
            raise

if __name__ == "__main__":
    main() 