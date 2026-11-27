"""AI tests: the saved models load, predict, detect, and match the validated numbers.

Run:  python tests/test_ai.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
import pandas as pd

from misbar_ai import RESULTS_DIR
from misbar_ai.anomaly import AnomalyDetector, fit_self, load_detector
from misbar_ai.data import load
from misbar_ai.forecast import load_model, predict
from misbar_ai.whatif import device_what_if

D = load()


def test_model_file_loads_and_is_2024_only():
    m = load_model()
    assert m["trained_on"].startswith("2024") and set(m["classifiers"]) == {3, 6, 12}
    assert 1.0 < m["spike_thr_ppb"] < 1.4                     # 2024 95th percentile = 1.19 ppb


def test_predict_returns_risk_forecast_reasons():
    t = pd.Timestamp("2025-03-01 03:00")                      # 4 h before a real 3.4 ppb spike
    p = predict(D.loc[t - pd.Timedelta(hours=96):t])
    assert p["state"] == "quiet" and set(p["risk"]) == {"3h", "6h", "12h"}
    assert p["warning"] is True                               # the model warned before the real spike
    assert p["forecast_6h_ppb"]["range_80pct"][0] <= p["forecast_6h_ppb"]["value"] <= p["forecast_6h_ppb"]["range_80pct"][1]
    assert p["reasons"] and all("text_ar" in r for r in p["reasons"])


def test_predict_uses_only_the_past():
    t = pd.Timestamp("2025-06-10 12:00")
    a = predict(D.loc[t - pd.Timedelta(hours=96):t])
    b = predict(D.loc[t - pd.Timedelta(hours=96):t + pd.Timedelta(hours=48)].loc[:t])
    assert a == b


def test_saved_metrics_match_research():
    m = json.load(open(os.path.join(RESULTS_DIR, "forecast_metrics.json")))
    r = json.load(open(os.path.join(ROOT, "research", "results", "forward_test_2025.json")))
    for H in ("3h", "6h", "12h"):
        assert m["new_episode_warning"][H]["AI"]["ROC_AUC"] == r["new_episode_warning"][H]["AI"]["ROC_AUC"]
    assert m["forecast_6h_MAE_ppb"]["AI"] == r["forecast_6h_MAE_ppb"]["AI"]


def test_anomaly_catches_stuck_and_missing_on_real_data():
    det = load_detector()
    d = D.loc["2025-05-01":"2025-05-20"].copy()
    d.loc["2025-05-10 00:00":"2025-05-10 07:00", "benzene_ppb"] = 0.42     # frozen sensor
    d.loc["2025-05-15 00:00":"2025-05-15 05:00", ["benzene_ppb", "toluene_ppb"]] = np.nan
    types = {e["type"] for e in det.detect(d)}
    assert {"stuck", "missing"} <= types


def test_device_anomaly_ignores_sensor_noise_but_sees_drift():
    rng = np.random.default_rng(1)
    idx = pd.date_range("2026-01-01", periods=24 * 10, freq="h")
    b = 0.5 + rng.normal(0, 0.3, len(idx))                    # outlet at noise level
    d = pd.DataFrame({"b": b, "t": 2 + rng.normal(0, 0.3, len(idx))}, index=idx)
    det = fit_self(d.iloc[:24 * 7], "b", "t", min_abs=1.0)
    assert not any(e["type"] == "drift" for e in det.detect(d.iloc[-48:]))
    d2 = d.copy(); d2.iloc[-36:, 0] += np.linspace(0, 6, 36)   # real breakthrough: +6 ppb over 36 h
    assert any(e["type"] == "drift" for e in det.detect(d2.iloc[-48:]))


def test_what_if_removal_drop_crosses_permit():
    r = device_what_if(80, 1.5, 300, 6, removal_drop_pct=20)
    assert r["now"]["hint"] == "ok" and r["what_if"]["over_permit"]


def test_replay_2025_beats_random():
    p = os.path.join(RESULTS_DIR, "replay_2025.json")
    if not os.path.exists(p):
        print("   (skip: run python -m misbar_ai.replay_2025 first)"); return
    r = json.load(open(p))
    assert r["episodes_warned_before_start"] > r["baseline_random_same_warning_time"]["episodes_warned_before_start_mean_of_20"]
    assert r["false_warnings_per_week"] <= r["baseline_benzene_now_same_warning_time"]["false_warnings_per_week"]


if __name__ == "__main__":
    n = 0
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); n += 1; print("ok ", k)
    print(f"\n{n} AI tests passed")
