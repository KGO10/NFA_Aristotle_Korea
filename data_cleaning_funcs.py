import pandas as pd
import numpy as np

def clean_float(series):
    series = pd.to_numeric(series, errors="coerce")
    return series

def clean_int(series):
    series = pd.to_numeric(series, errors="coerce").astype("Int64")  # nullable int
    return series

def clean_str(series):
    series = series.astype(str).str.strip().str.lower()
    return series

def clean_datetime(series):
    series = pd.to_datetime(series, errors="coerce")
    return series

def clean_bool(series):
    series = series.map(
        lambda x: str(x).strip().lower() if pd.notnull(x) else x
    ).replace({
        'true': True, 'false': False,
        '1': True, '0': False,
        'yes': True, 'no': False,
        'y': True, 'n': False,
        'nan': pd.NA, 'none': pd.NA, 'null': pd.NA
    }).astype("boolean")  # pandas nullable bool
    return series
