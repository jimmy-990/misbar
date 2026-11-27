"""End-to-end proof that the AI is implemented: replay ALL of 2025 hour by hour.

At every hour the saved model gets only the past (exactly what the live dashboard
does with api.station()) and decides: warn or not. Then we check against what
really happened next. Nothing here was used for training or for any threshold.

  episode         = a NEW benzene rise: above the 2024 spike level after >= 6 quiet hours
  warned          = the AI raised a warning in the 12 h before the episode started
  lead time       = hours between the first warning and the start
  false warning   = a warning that starts and no episode follows within 12 h

Run:  python -m misbar_ai.replay_2025      (about 1-2 minutes)
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

from . import RESULTS_DIR
from .anomaly import load_detector
from .data import load
from .forecast import load_model, predict

WINDOW_H = 12


def main():
    d = load()
    m = load_model()
    thr = m["spike_thr_ppb"]
    hours = d.loc["2025"].index
    warn = pd.Series(False, index=hours)
    prob6 = pd.Series(np.nan, index=hours)
    for t in hours:
        p = predict(d.loc[t - pd.Timedelta(hours=96):t])
        if p.get("state") == "quiet":
            warn[t] = bool(p["warning"])
            prob6[t] = p["risk"]["6h"]["probability"]
    b = d["benzene_ppb"]
    quiet_before = b.shift(1).rolling(6, min_periods=3).max() < thr
    starts = [t for t in hours if b[t] > thr and quiet_before[t]]
    weeks = len(hours) / 168

    def score(w):
        leads, warned = [], 0
        for s in starts:
            x = w.loc[s - pd.Timedelta(hours=WINDOW_H):s - pd.Timedelta(hours=1)]
            if x.any():
                warned += 1
                leads.append((s - x[x].index[0]).total_seconds() / 3600)
        onsets = w & ~w.shift(1, fill_value=False)
        st = pd.Series(False, index=hours); st[starts] = True
        false = sum(1 for t in onsets[onsets].index if not st.loc[t:t + pd.Timedelta(hours=WINDOW_H)].any())
        return {"episodes_warned_before_start": round(warned / len(starts), 3),
                "median_lead_h": float(np.median(leads)) if leads else None,
                "lead_h_quartiles": [float(np.percentile(leads, 25)), float(np.percentile(leads, 75))] if leads else None,
                "warning_onsets": int(onsets.sum()), "false_warning_onsets": false,
                "false_warnings_per_week": round(false / weeks, 2), "share_of_hours_in_warning": round(float(w.mean()), 3)}

    ai = score(warn)
    # baselines with the SAME share of warning hours, on the same quiet hours
    quiet = prob6.notna()
    share = warn[quiet].mean()
    bn = b.reindex(hours)
    cut = bn[quiet].quantile(1 - share)
    base_now = (quiet & (bn >= cut)).astype(bool)
    rng = np.random.default_rng(0)
    rnd = []
    qi = np.where(quiet.values)[0]
    for _ in range(20):
        w = pd.Series(False, index=hours)
        w.iloc[rng.choice(qi, int(warn.sum()), replace=False)] = True
        rnd.append(score(w)["episodes_warned_before_start"])
    det = load_detector()
    ev = det.detect(d.loc["2025"])
    res = {"data": "REAL EPA 2025 (Deer Park), replayed hour by hour; model trained on 2024 only",
           "hours_replayed": len(hours), "hours_scored_quiet": int(prob6.notna().sum()),
           "episodes": len(starts), **ai,
           "baseline_benzene_now_same_warning_time": score(base_now),
           "baseline_random_same_warning_time": {"episodes_warned_before_start_mean_of_20": round(float(np.mean(rnd)), 3)},
           "anomaly_events_2025": pd.Series([e["type"] for e in ev]).value_counts().to_dict(),
           "note": "A warning counts only if it came BEFORE the rise. Episodes with missing data before them are still counted."}
    os.makedirs(RESULTS_DIR, exist_ok=True)
    json.dump(res, open(os.path.join(RESULTS_DIR, "replay_2025.json"), "w"), indent=2)
    print(json.dumps(res, indent=2))
    return res


if __name__ == "__main__":
    main()
