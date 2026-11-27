"""Benzene early warning + 6 h forecast on REAL EPA data.

Train on 2024 only, test on all of 2025 (never seen). Same tasks and model as
research/forward_test_2025.py, plus what that script did not have:
  * alarm thresholds chosen on 2024 only (quarter-held-out CV, 5 % false alarms)
  * a saved model file (models/forecast_epa.joblib)
  * predict(history) -> risk, alarm, 6 h forecast, data-backed reasons

Run:  python -m misbar_ai.forecast        (about 1 minute)
"""
from __future__ import annotations

import json
import os

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import average_precision_score, roc_auc_score

from . import MODEL_DIR, RESULTS_DIR
from .data import SITE, features, future_max, load, sector

HORIZONS = (3, 6, 12)
FAR = 0.05            # target false-alarm rate on quiet hours
SEED = 0
MODEL_PATH = os.path.join(MODEL_DIR, "forecast_epa.joblib")
TRAIN_END = pd.Timestamp("2024-12-30 23:00")   # target windows must end inside 2024


def _clf():
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=31,
                                          l2_regularization=1.0, random_state=SEED)


def _reg():
    return HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=SEED)


def _thr_at_far(neg_scores, far=FAR):
    neg = np.sort(np.asarray(neg_scores))
    return float(neg[int(np.ceil((1 - far) * len(neg))) - 1])


def _scores(y, s, thr=None):
    y = np.asarray(y).astype(int); s = np.asarray(s)
    out = {"ROC_AUC": round(roc_auc_score(y, s), 3), "PR_AUC": round(average_precision_score(y, s), 3)}
    t5 = _thr_at_far(s[y == 0])
    out["recall_at_5pct_false_alarms"] = round(float((s[y == 1] > t5).mean()), 3)
    if thr is not None:   # the threshold fixed in advance on 2024
        out["with_2024_threshold"] = {"recall": round(float((s[y == 1] >= thr).mean()), 3),
                                      "false_alarm_rate": round(float((s[y == 0] >= thr).mean()), 3)}
    return out


def _condition_lifts(d, f, thr):
    """How much each simple condition raises the chance of a spike within 6 h (2024 only).
    Used to explain a warning in plain words with a real number behind it."""
    b = d["benzene_ppb"]
    y = (future_max(b, 6, 3) > thr).astype(float).where(future_max(b, 6, 3).notna())
    m = (d.index.year == 2024) & y.notna()
    base = float(y[m].mean())
    sec = d["wind_dir_deg"].map(sector)
    sec_lift = {}
    for s in sec[m].dropna().unique():
        k = m & (sec == s)
        if k.sum() > 100:
            sec_lift[s] = round(float(y[k].mean()) / base, 2)
    conds = {
        "high_bt_ratio": f["bt_ratio_med6"] > 1.0,
        "benzene_rising": (f["benzene_change3"] > 0) & (f["benzene"] > b[d.index.year == 2024].quantile(0.75)),
        "recent_spike": f["benzene_max24"] > thr,
        "calm_wind": f["wind_speed_mean6"] < 1.5,
        "night": pd.Series((d.index.hour < 6), index=d.index),
    }
    lifts = {}
    for k, c in conds.items():
        kk = m & c.fillna(False)
        if kk.sum() > 50:
            lifts[k] = round(float(y[kk].mean()) / base, 2)
    return {"base_rate_6h": round(base, 3), "sector": sec_lift, "conditions": lifts}


def train(verbose=True):
    d = load()
    f = features(d)
    b = d["benzene_ppb"]
    yr = d.index.year
    thr = float(np.nanpercentile(b[yr == 2024], 95))
    quiet = (f["benzene_max6"] < thr) & (f["benzene"] < thr)
    tr = (yr == 2024) & (d.index <= TRAIN_END)
    te = yr == 2025
    model = {"version": "v5-epa-2024", "site": SITE, "features": list(f.columns), "spike_thr_ppb": thr,
             "far_target": FAR, "classifiers": {}, "alarm_thr": {}, "trained_on": "2024-01-01..2024-12-30"}
    metrics = {"data": "REAL - EPA AirData hourly, site 48-201-1039; train 2024, test 2025 (unseen)",
               "spike_threshold_ppb_from_2024": round(thr, 3), "new_episode_warning": {}}

    for H in HORIZONS:
        fm = future_max(b, H, max(1, H // 2))
        y = (fm > thr).astype(float).where(fm.notna())
        m_tr, m_te = tr & quiet & y.notna(), te & quiet & y.notna()
        # alarm threshold from 2024 only: quarter-held-out CV with a 24 h gap
        oof = pd.Series(np.nan, index=d.index)
        for q in (1, 2, 3, 4):
            tq = d.index.quarter == q
            start, end = d.index[tq & m_tr].min(), d.index[tq & m_tr].max()
            gap = pd.Timedelta(hours=24)
            fit_m = m_tr & ~tq & ((d.index < start - gap) | (d.index > end + gap))
            c = _clf().fit(f[fit_m], y[fit_m])
            oof[m_tr & tq] = c.predict_proba(f[m_tr & tq])[:, 1]
        ok = oof.notna()
        alarm_thr = _thr_at_far(oof[ok & (y == 0)])
        c = _clf().fit(f[m_tr], y[m_tr])
        p = c.predict_proba(f[m_te])[:, 1]
        yv = y[m_te].values
        model["classifiers"][H] = c
        model["alarm_thr"][H] = alarm_thr
        metrics["new_episode_warning"][f"{H}h"] = {
            "quiet_hours_scored_2025": int(m_te.sum()), "new_episode_rate": round(float(yv.mean()), 3),
            "AI": _scores(yv, p, alarm_thr),
            "baseline: benzene now": _scores(yv, f.loc[m_te, "benzene"].values),
            "alarm_threshold_from_2024_cv": round(alarm_thr, 4)}

    fut6 = b.shift(-6)
    r_tr, r_te = tr & fut6.notna() & f["benzene"].notna(), te & fut6.notna() & f["benzene"].notna()
    reg = _reg().fit(f[r_tr], np.log1p(fut6[r_tr]))
    R = pd.DataFrame({"truth": fut6[r_te], "ai": np.expm1(reg.predict(f[r_te])),
                      "persistence": f.loc[r_te, "benzene"], "same_hour_yesterday": b.shift(18)[r_te]}).dropna()
    mae = lambda col: round(float((R[col] - R["truth"]).abs().mean()), 4)
    metrics["forecast_6h_MAE_ppb"] = {"AI": mae("ai"), "persistence": mae("persistence"),
                                      "same_hour_yesterday": mae("same_hour_yesterday")}
    # error spread of the forecast, for an honest +/- band
    res = (np.log1p(R["truth"]) - np.log1p(R["ai"]))
    model["reg"] = reg
    model["reg_log_resid_q"] = [float(res.quantile(0.1)), float(res.quantile(0.9))]

    # global importance (permutation on 2025 6 h warning)
    from sklearn.inspection import permutation_importance
    H = 6
    fm = future_max(b, H, 3)
    y = (fm > thr).astype(float).where(fm.notna())
    m_te = te & quiet & y.notna()
    pi = permutation_importance(model["classifiers"][H], f[m_te], y[m_te], scoring="roc_auc",
                                n_repeats=3, random_state=SEED)
    imp = sorted(zip(f.columns, pi.importances_mean), key=lambda x: -x[1])[:8]
    metrics["top_drivers_6h_warning"] = {k: round(float(v), 4) for k, v in imp}
    model["lifts"] = _condition_lifts(d, f, thr)
    metrics["explanation_lifts_2024"] = model["lifts"]

    os.makedirs(MODEL_DIR, exist_ok=True); os.makedirs(RESULTS_DIR, exist_ok=True)
    joblib.dump(model, MODEL_PATH)
    json.dump(metrics, open(os.path.join(RESULTS_DIR, "forecast_metrics.json"), "w"), indent=2, ensure_ascii=False)
    if verbose:
        print(json.dumps(metrics, indent=2, ensure_ascii=False))
    return model, metrics


# ---------------------------------------------------------------- inference
_MODEL = None


def load_model():
    global _MODEL
    if _MODEL is None:
        _MODEL = joblib.load(MODEL_PATH)
    return _MODEL


REASON_AR = {
    "sector": "الرياح جاية من جهة {s} (جهة المنشآت الصناعية). احتمال الارتفاع من هالجهة {x}× المعتاد",
    "high_bt_ratio": "نسبة البنزين إلى التولوين عالية (بصمة صناعية). الاحتمال {x}× المعتاد",
    "benzene_rising": "البنزين يرتفع آخر 3 ساعات. الاحتمال {x}× المعتاد",
    "recent_spike": "صار ارتفاع خلال آخر 24 ساعة. الاحتمال {x}× المعتاد",
    "calm_wind": "رياح هادئة تساعد على تراكم البنزين. الاحتمال {x}× المعتاد",
    "night": "ساعات الليل (طبقة هواء منخفضة). الاحتمال {x}× المعتاد",
}


def _reasons(row, m):
    L = m["lifts"]; out = []
    s = sector(row.get("wind_dir"))
    if s and L["sector"].get(s, 0) >= 1.5:
        out.append(("sector", L["sector"][s], REASON_AR["sector"].format(s=s, x=L["sector"][s])))
    checks = {"high_bt_ratio": row["bt_ratio_med6"] > 1.0,
              "benzene_rising": row["benzene_change3"] > 0 and row["benzene"] > 0.3,
              "recent_spike": row["benzene_max24"] > m["spike_thr_ppb"],
              "calm_wind": row["wind_speed_mean6"] < 1.5,
              "night": row["hour"] < 6}
    for k, ok in checks.items():
        if ok and L["conditions"].get(k, 0) >= 1.2:
            out.append((k, L["conditions"][k], REASON_AR[k].format(x=L["conditions"][k])))
    out.sort(key=lambda r: -r[1])
    return [{"code": c, "lift": x, "text_ar": t} for c, x, t in out[:3]]


def predict(history: pd.DataFrame) -> dict:
    """history: hourly rows (time index) with benzene_ppb, toluene_ppb, wind_speed_m_s, wind_dir_deg,
    temperature_C, rh_percent; at least ~25 h. Scores the LAST row."""
    m = load_model()
    h = history.copy()
    if not isinstance(h.index, pd.DatetimeIndex):
        h.index = pd.to_datetime(h.index)
    h = h.asfreq("h")
    f = features(h).iloc[[-1]][m["features"]]
    row = f.iloc[0].to_dict()
    row["hour"] = h.index[-1].hour
    row["wind_dir"] = h["wind_dir_deg"].iloc[-1]
    thr = m["spike_thr_ppb"]
    now_b = row["benzene"]
    out = {"time": h.index[-1].isoformat(), "site": m["site"]["name"], "benzene_now_ppb": None if pd.isna(now_b) else round(float(now_b), 3),
           "spike_threshold_ppb": round(thr, 3), "model": m["version"]}
    reg_ok = not pd.isna(now_b)
    if reg_ok:
        lv = float(np.expm1(m["reg"].predict(f)[0]))
        lo, hi = m["reg_log_resid_q"]
        out["forecast_6h_ppb"] = {"value": round(lv, 3),
                                  "range_80pct": [round(max(0.0, float(np.expm1(np.log1p(lv) + lo))), 3),
                                                  round(float(np.expm1(np.log1p(lv) + hi)), 3)]}
    quiet = (not pd.isna(now_b)) and now_b < thr and (pd.isna(row["benzene_max6"]) or row["benzene_max6"] < thr)
    if pd.isna(now_b):
        out["state"] = "no_data"
    elif not quiet:
        out["state"] = "spike_now" if now_b >= thr else "recent_spike"
    else:
        out["state"] = "quiet"
        risks = {}
        for H, c in m["classifiers"].items():
            p = float(c.predict_proba(f)[:, 1][0])
            risks[f"{H}h"] = {"probability": round(p, 3), "alarm": p >= m["alarm_thr"][H],
                              "alarm_threshold": round(m["alarm_thr"][H], 3)}
        out["risk"] = risks
        out["warning"] = any(v["alarm"] for v in risks.values())
        out["warning_horizon_h"] = min((int(k[:-1]) for k, v in risks.items() if v["alarm"]), default=None)
    out["reasons"] = _reasons(row, m)
    return out


if __name__ == "__main__":
    train()
