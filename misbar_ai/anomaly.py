"""Anomaly detection for MISBAR (works on any hourly benzene/toluene stream).

Finds readings that are UNUSUAL even when they are below the alarm limit:
  spike       sudden jump far above what is normal for that hour of day (robust z)
  drift       slow rise over days (3-day median of the residual climbs)
  stuck       the same non-zero value repeated 3+ hours (frozen sensor / logger)
  zero_run    6+ hours of exact zeros (data-quality notice, low severity)
  ratio       benzene/toluene ratio outside the normal range (other source, or a
              toluene channel problem)
  missing     3+ hours with no data
  pattern     multivariate outlier (Isolation Forest on level, ratio and change)

Fitted on REAL EPA 2024 (Deer Park). Validated on 2025 by injecting known
anomalies into real data and checking which ones are caught (run
`python -m misbar_ai.anomaly`).
For a MISBAR device, the same detector is fitted on the device's own recent
history (fit_self), so it needs no outside training data.
"""
from __future__ import annotations

import json
import os

import joblib
import numpy as np
import pandas as pd

from . import MODEL_DIR, RESULTS_DIR

MODEL_PATH = os.path.join(MODEL_DIR, "anomaly_epa.joblib")
EPS = 0.05
TYPE_AR = {"spike": "قفزة مفاجئة", "drift": "ارتفاع تدريجي", "stuck": "قراءة متجمدة",
           "zero_run": "أصفار متتالية", "ratio": "نسبة بنزين/تولوين غير معتادة",
           "missing": "بيانات ناقصة", "pattern": "نمط غير معتاد"}
SEVERITY = {"spike": "medium", "drift": "high", "stuck": "high", "zero_run": "low",
            "ratio": "medium", "missing": "medium", "pattern": "low"}


def _mad(x):
    x = np.asarray(x, float); x = x[np.isfinite(x)]
    return float(np.median(np.abs(x - np.median(x))) * 1.4826) or 1e-6


class AnomalyDetector:
    def __init__(self, z_spike=4.5, drift_k=3.0, stuck_h=3, zero_h=6, missing_h=3,
                 ratio_q=(0.005, 0.995), use_iforest=True, min_abs=0.0):
        self.z_spike_min, self.z_spike, self.drift_k, self.stuck_h = z_spike, z_spike, drift_k, stuck_h
        self.zero_h, self.missing_h, self.ratio_q, self.use_iforest = zero_h, missing_h, ratio_q, use_iforest
        # a rise must also be bigger than this many ppb (e.g. the sensor's own noise) to count
        self.min_abs = min_abs

    # ------------------------------------------------------------ fit
    def _base(self, b, t):
        lb = np.log1p(b.clip(lower=0)); lt = np.log1p(t.clip(lower=0))
        lr = np.log((b.clip(lower=0) + EPS) / (t.clip(lower=0) + EPS))
        return lb, lt, lr

    def fit(self, df: pd.DataFrame, b="benzene_ppb", t="toluene_ppb"):
        self.b_col, self.t_col = b, t
        lb, lt, lr = self._base(df[b], df[t])
        hr = df.index.hour
        self.b_median = float(np.nanmedian(df[b]))
        self.hour_med = lb.groupby(hr).median().reindex(range(24)).ffill().bfill().values
        self.hour_mad = np.array([_mad(lb[hr == h]) for h in range(24)])
        z_tr = (lb - self.hour_med[hr]) / self.hour_mad[hr]
        # spike cutoff learned from the training data: at most ~1 % of training hours
        self.z_spike = max(self.z_spike_min, float(np.nanquantile(z_tr, 0.99)))
        resid = lb - self.hour_med[hr]
        d3 = resid.rolling(72, min_periods=36).median()
        self.drift_center = float(np.nanmedian(d3))
        self.drift_mad = _mad(d3.dropna().values[::24]) if d3.notna().sum() > 48 else _mad(resid)
        ok = df[b] > 0.2
        self.ratio_lo, self.ratio_hi = (float(np.nanquantile(lr[ok], q)) for q in self.ratio_q) if ok.sum() > 50 else (-9, 9)
        self.iforest = None
        if self.use_iforest:
            from sklearn.ensemble import IsolationForest
            X = self._X(lb, lt, lr).dropna()
            self.iforest = IsolationForest(n_estimators=200, contamination="auto", random_state=0).fit(X)
            self.if_thr = float(np.quantile(self.iforest.score_samples(X), 0.005))
        return self

    def _X(self, lb, lt, lr):
        return pd.DataFrame({"lb": lb, "lt": lt, "lr": lr, "dlb": lb.diff(), "dlt": lt.diff(),
                             "lb_vs24": lb - lb.rolling(24, min_periods=12).median()})

    # ------------------------------------------------------------ hourly flags
    def flags(self, df: pd.DataFrame) -> pd.DataFrame:
        b, t = df[self.b_col], df[self.t_col]
        lb, lt, lr = self._base(b, t)
        hr = df.index.hour
        F = pd.DataFrame(index=df.index)
        z = (lb - self.hour_med[hr]) / self.hour_mad[hr]
        F["z"] = z
        F["spike"] = z > self.z_spike
        if getattr(self, "min_abs", 0) > 0:
            F["spike"] &= (b - np.expm1(self.hour_med[hr])) > self.min_abs
        resid = lb - self.hour_med[hr]
        d3 = resid.rolling(72, min_periods=36).median()
        F["drift_score"] = (d3 - self.drift_center) / self.drift_mad
        F["drift"] = F["drift_score"] > self.drift_k
        if getattr(self, "min_abs", 0) > 0:
            F["drift"] &= (b.rolling(24, min_periods=12).median() - self.b_median) > self.min_abs
        # identical non-zero values repeated
        same = b.notna() & (b != 0) & (b == b.shift())
        run = same.groupby((~same).cumsum()).cumsum() + 1
        F["stuck"] = same & (run >= self.stuck_h)
        zero = b == 0
        zrun = zero.groupby((~zero).cumsum()).cumsum()
        F["zero_run"] = zero & (zrun >= self.zero_h)
        F["ratio"] = (b > 0.2) & ((lr < self.ratio_lo) | (lr > self.ratio_hi))
        na = b.isna()
        nrun = na.groupby((~na).cumsum()).cumsum()
        F["missing"] = na & (nrun >= self.missing_h)
        F["pattern"] = False
        if self.iforest is not None:
            X = self._X(lb, lt, lr)
            okx = X.notna().all(axis=1)
            if okx.any():
                s = pd.Series(self.iforest.score_samples(X[okx]), index=X.index[okx])
                F.loc[okx, "pattern"] = s < self.if_thr
        # back-fill run starts so the whole stuck / zero / missing run is marked
        for k, n in (("stuck", self.stuck_h), ("zero_run", self.zero_h), ("missing", self.missing_h)):
            m = F[k].copy()
            for i in range(1, n):
                m |= F[k].shift(-i, fill_value=False) & (
                    (same if k == "stuck" else zero if k == "zero_run" else na))
            F[k] = m
        return F

    # ------------------------------------------------------------ events
    def detect(self, df: pd.DataFrame, min_gap_h=2) -> list[dict]:
        F = self.flags(df)
        b = df[self.b_col]
        events = []
        for typ in TYPE_AR:
            m = F[typ].fillna(False).astype(bool)
            if not m.any():
                continue
            grp = (m != m.shift()).cumsum()
            for _, idx in m[m].groupby(grp[m]).groups.items():
                s, e = idx.min(), idx.max()
                if events and events[-1]["type"] == typ and (s - pd.Timestamp(events[-1]["end"])) <= pd.Timedelta(hours=min_gap_h):
                    events[-1]["end"] = e.isoformat(); events[-1]["hours"] += len(idx); continue
                seg = b.loc[s:e]
                ev = {"type": typ, "type_ar": TYPE_AR[typ], "severity": SEVERITY[typ],
                      "start": s.isoformat(), "end": e.isoformat(), "hours": int(len(idx)),
                      "benzene_max_ppb": None if seg.isna().all() else round(float(seg.max()), 3)}
                if typ == "spike":
                    ev["robust_z"] = round(float(F.loc[s:e, "z"].max()), 1)
                if typ == "drift":
                    ev["drift_score"] = round(float(F.loc[s:e, "drift_score"].max()), 1)
                ev["explain_ar"] = explain(ev)
                events.append(ev)
        events.sort(key=lambda x: x["start"])
        return events

    def save(self, path=MODEL_PATH):
        joblib.dump(self, path)


def explain(ev):
    t = ev["type"]
    if t == "spike":
        return f"البنزين قفز إلى {ev['benzene_max_ppb']} ppb، أعلى بكثير من المعتاد لنفس الساعة (z={ev.get('robust_z')})."
    if t == "drift":
        return f"البنزين يرتفع تدريجيًا عن مستواه الطبيعي لمدة {ev['hours']} ساعة، حتى لو ما وصل الحد. ممكن يكون بداية تشبع أو خلل."
    if t == "stuck":
        return f"نفس القراءة تكررت {ev['hours']} ساعات. غالبًا الحساس أو المسجّل متجمد ويحتاج فحص."
    if t == "zero_run":
        return f"القراءة صفر بالضبط لمدة {ev['hours']} ساعة. غالبًا قيم تحت حد الكشف أو تغيير في طريقة التسجيل."
    if t == "ratio":
        return "نسبة البنزين إلى التولوين خارج المدى الطبيعي: مصدر مختلف، أو مشكلة في قناة التولوين."
    if t == "missing":
        return f"ما وصلت بيانات لمدة {ev['hours']} ساعة. يحتاج فحص الاتصال أو الحساس."
    return "مجموعة القراءات (المستوى والنسبة والتغير) غير معتادة مقارنة بالسجل."


_DET = None


def load_detector():
    global _DET
    if _DET is None:
        _DET = joblib.load(MODEL_PATH)
    return _DET


def fit_self(history: pd.DataFrame, b="benzene_ppb", t="toluene_ppb", min_abs=0.0) -> AnomalyDetector:
    """Detector fitted on a stream's own history (used per MISBAR device).
    min_abs: smallest rise (ppb) worth flagging, e.g. 3x the sensor noise of an hourly mean."""
    return AnomalyDetector(use_iforest=False, min_abs=min_abs).fit(history, b=b, t=t)


# ======================================================================== validation
INJECT_TYPES = ["spike", "drift", "stuck", "ratio", "missing"]


def inject(df, rng, typ, n=40, b="benzene_ppb", t="toluene_ppb"):
    """Insert n known anomalies of one type into a copy of REAL data."""
    d = df.copy()
    L = {"spike": 2, "drift": 96, "stuck": 8, "ratio": 3, "missing": 6}[typ]
    taken = np.zeros(len(d), bool)
    valid = d[b].notna().values
    events, tries = [], 0
    while len(events) < n and tries < 50000:
        tries += 1
        i = int(rng.integers(200, len(d) - L - 30))
        lo, hi = i - 24, i + L + 24
        if taken[lo:hi].any() or valid[i:i + L].mean() < 0.9:
            continue
        sl = slice(i, i + L)
        bi, ti = d.columns.get_loc(b), d.columns.get_loc(t)
        if typ == "spike":       # 4x + 1 ppb for 2 h
            d.iloc[sl, bi] = d[b].iloc[sl].values * 4 + 1.0
        elif typ == "drift":     # +0 -> +0.8 ppb over 4 days (stays near/below the 1.19 ppb spike level)
            d.iloc[sl, bi] = d[b].iloc[sl].values + np.linspace(0, 0.8, L)
        elif typ == "stuck":     # frozen at the current value for 8 h
            d.iloc[sl, bi] = max(0.05, float(np.nan_to_num(d[b].iloc[i], nan=0.1)))
        elif typ == "ratio":     # toluene channel reads ~0 for 3 h
            d.iloc[sl, ti] = d[t].iloc[sl].values * 0.05
            d.iloc[sl, bi] = np.maximum(d[b].iloc[sl].values, 0.4)
        elif typ == "missing":   # 6 h outage
            d.iloc[sl, bi] = np.nan; d.iloc[sl, ti] = np.nan
        taken[lo:hi] = True
        events.append({"type": typ, "start": d.index[i], "end": d.index[i + L - 1]})
    return d, events


KINDS = ["spike", "drift", "stuck", "ratio", "missing", "pattern"]   # zero_run reported apart


def validate():
    from .data import load
    d = load()
    train, test = d.loc["2024"], d.loc["2025"]
    det = AnomalyDetector().fit(train)
    thr99 = float(np.nanpercentile(train["benzene_ppb"], 99))
    res = {"data": "REAL EPA 2025 (Deer Park); known anomalies injected one type at a time (40 each); "
                   "detector fitted on 2024 only",
           "baseline": f"fixed limit: benzene > 2024 p99 = {thr99:.2f} ppb", "per_type": {}}
    rng = np.random.default_rng(7)
    for typ in INJECT_TYPES:
        dj, E = inject(test, rng, typ)
        F = det.flags(dj)
        anyflag = F[KINDS].any(axis=1)
        base = dj["benzene_ppb"] > thr99
        hit = right = bhit = 0; delay = []
        for e in E:
            w = slice(e["start"], e["end"] + pd.Timedelta(hours=2 if typ != "drift" else 24))
            fl = anyflag.loc[w]
            hit += bool(fl.any()); right += bool(F.loc[w, typ].any()); bhit += bool(base.loc[w].any())
            if fl.any():
                delay.append((fl.idxmax() - e["start"]).total_seconds() / 3600)
        res["per_type"][typ] = {"injected": len(E), "caught_MISBAR": round(hit / len(E), 3),
                                "caught_with_right_label": round(right / len(E), 3),
                                "caught_fixed_limit": round(bhit / len(E), 3),
                                "median_hours_to_catch": None if not delay else round(float(np.median(delay)), 1)}
    F0 = det.flags(test)
    clean = test["benzene_ppb"].notna()
    res["false_alarm_rate_on_real_2025_hours"] = {
        "MISBAR_all_types_except_zero_run": round(float(F0.loc[clean, KINDS].any(axis=1).mean()), 4),
        "per_type": {k: round(float(F0.loc[clean, k].mean()), 4) for k in KINDS},
        "fixed_limit": round(float((test["benzene_ppb"] > thr99)[clean].mean()), 4),
        "note": "On real 2025 there are no labels: some of these flags are real unusual events, so this is an upper bound."}
    cnt = lambda ev: pd.Series([e["type"] for e in ev]).value_counts().to_dict()
    res["real_findings_without_injection"] = {
        "events_2024": cnt(det.detect(train)), "events_2025": cnt(det.detect(test)),
        "share_exact_zero": {"2024": round(float((train["benzene_ppb"] == 0).mean()), 3),
                             "2025": round(float((test["benzene_ppb"] == 0).mean()), 3)},
        "note": "zero_run events jump in 2025: the station reports exact zeros far more often. "
                "The detector surfaces this data-recording change by itself."}
    det.save()
    os.makedirs(RESULTS_DIR, exist_ok=True)
    json.dump(res, open(os.path.join(RESULTS_DIR, "anomaly_metrics.json"), "w"), indent=2, ensure_ascii=False, default=str)
    print(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    return res


if __name__ == "__main__":
    # import through the package so the saved model loads from any script
    from misbar_ai.anomaly import validate as _v
    _v()
