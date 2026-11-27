"""Load the real EPA station data and build past-only features.

Station: EPA AQS 48-201-1039, Houston Deer Park #2 (TCEQ auto-GC, hourly).
The feature set is the one validated in research/real_data_model.py.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import DATA_DIR

FILES = {2024: "epa_deerpark_2024.csv", 2025: "epa_deerpark_2025.csv"}
SITE = {"id": "48-201-1039", "name": "Houston Deer Park #2", "operator": "TCEQ",
        "source": "EPA AirData hourly_VOCS / WIND / TEMP / RH_DP", "lat": 29.670552, "lon": -95.129933}
SECTORS = ["N-NE", "NE-E", "E-SE", "SE-S", "S-SW", "SW-W", "W-NW", "NW-N"]


def load(years=(2024, 2025)) -> pd.DataFrame:
    """Hourly table on a complete hourly index (missing hours stay NaN)."""
    parts = [pd.read_csv(os.path.join(DATA_DIR, FILES[y]), parse_dates=["timestamp_local"]) for y in years]
    d = pd.concat(parts).set_index("timestamp_local").sort_index()
    d = d[~d.index.duplicated()]
    full = pd.date_range(f"{min(years)}-01-01", f"{max(years)}-12-31 23:00", freq="h")
    d = d.reindex(full)
    d.index.name = "time"
    return d[["benzene_ppb", "toluene_ppb", "wind_speed_m_s", "wind_dir_deg", "temperature_C", "rh_percent"]]


def features(d: pd.DataFrame) -> pd.DataFrame:
    """Only information available at time t (current and past hours). Same as research/real_data_model.py."""
    b, t = d["benzene_ppb"], d["toluene_ppb"]
    f = pd.DataFrame(index=d.index)
    f["benzene"], f["toluene"] = b, t
    for L in (1, 2, 3, 6, 12, 24):
        f[f"benzene_lag{L}"] = b.shift(L)
        f[f"toluene_lag{L}"] = t.shift(L)
    for w in (6, 24):
        f[f"benzene_mean{w}"] = b.rolling(w, min_periods=w // 2).mean()
        f[f"benzene_max{w}"] = b.rolling(w, min_periods=w // 2).max()
        f[f"toluene_max{w}"] = t.rolling(w, min_periods=w // 2).max()
    f["benzene_change3"] = b - b.shift(3)
    f["bt_ratio"] = b / (t + 0.05)
    f["bt_ratio_med6"] = f["bt_ratio"].rolling(6, min_periods=3).median()
    wd = np.deg2rad(d["wind_dir_deg"])
    f["wind_speed"] = d["wind_speed_m_s"]
    f["wind_sin"], f["wind_cos"] = np.sin(wd), np.cos(wd)
    f["wind_speed_mean6"] = d["wind_speed_m_s"].rolling(6, min_periods=3).mean()
    f["temperature"], f["rh"] = d["temperature_C"], d["rh_percent"]
    hr = d.index.hour
    f["hour_sin"], f["hour_cos"] = np.sin(2 * np.pi * hr / 24), np.cos(2 * np.pi * hr / 24)
    f["dow"] = d.index.dayofweek
    return f


def future_max(b: pd.Series, h: int, min_obs: int) -> pd.Series:
    """max of benzene over (t, t+h]; NaN if fewer than min_obs hours observed."""
    return b[::-1].rolling(h, min_periods=min_obs).max()[::-1].shift(-1)


def sector(deg):
    """Wind direction (degrees, where the wind comes FROM) -> 8-sector label."""
    if deg is None or (isinstance(deg, float) and np.isnan(deg)):
        return None
    return SECTORS[min(7, int((float(deg) % 360) // 45))]
