from __future__ import annotations

import pandas as pd


def clean_float(series: pd.Series) -> pd.Series:
    """Return a float series, coercing invalid entries to NaN."""
    return pd.to_numeric(series, errors="coerce")


def clean_int(series: pd.Series) -> pd.Series:
    """Return a nullable Int64 series, coercing invalid entries to NA."""
    return pd.to_numeric(series, errors="coerce").astype("Int64")


def clean_str(series: pd.Series) -> pd.Series:
    """Normalize strings by stripping whitespace and lowering case."""
    # Keep missing values as <NA> and normalize null-like text tokens back to <NA>.
    cleaned = series.astype("string").str.strip().str.lower()
    return cleaned.replace({"": pd.NA, "nan": pd.NA, "none": pd.NA, "null": pd.NA, "<na>": pd.NA})


def clean_datetime(series: pd.Series) -> pd.Series:
    """Parse datetimes, coercing failures to NaT."""
    return pd.to_datetime(series, errors="coerce")


def clean_bool(series: pd.Series) -> pd.Series:
    """Normalize booleans using a forgiving mapping and return nullable bools."""
    normalized = series.map(
        lambda value: str(value).strip().lower() if pd.notnull(value) else value
    ).replace(
        {
            "true": True,
            "false": False,
            "1": True,
            "0": False,
            "yes": True,
            "no": False,
            "y": True,
            "n": False,
            "nan": pd.NA,
            "none": pd.NA,
            "null": pd.NA,
        }
    )
    return normalized.astype("boolean")


__all__ = [
    "clean_bool",
    "clean_datetime",
    "clean_float",
    "clean_int",
    "clean_str",
]
