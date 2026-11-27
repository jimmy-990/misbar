"""One JSON interface for the chatbot and the 3D story (all 12 scenarios).

Every function returns plain dicts built ONLY from: the engine (engine_real.py), the
AI models (forecast.py, anomaly.py, breakthrough.py) and the MISBAR database.
The chatbot should call these and rephrase the result; it should never invent numbers.

Each answer carries "sources" so the chatbot can say where a number came from:
  device_simulated  : the demo device MSB-001 (simulated readings, real rules)
  epa_real          : EPA AQS station 48-201-1039 Deer Park (real hourly data)
  model_epa_2024    : AI trained on EPA 2024, tested on 2025
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import pandas as pd

from . import advisor, whatif

SRC_DEVICE = "device_simulated"
SRC_EPA = "epa_real"


def _db():
    from misbar_core import db
    return db


def _core():
    from misbar_core import core
    return core


def _now(fid=None):
    db = _db()
    r = db.q("SELECT MAX(last_seen) t FROM sensors" + (" WHERE facility_id=?" if fid else ""), (fid,) if fid else (), one=True)
    return r["t"] or datetime.now().isoformat(timespec="seconds")


# ======================================================================== snapshots
def sensor_snapshot(sid: int) -> dict:
    db, core = _db(), _core()
    s = db.q("SELECT * FROM sensors WHERE id=?", (sid,), one=True)
    st = db.q("SELECT * FROM sensor_state WHERE sensor_id=?", (sid,), one=True) or {}
    last = db.q("SELECT * FROM readings WHERE sensor_id=? ORDER BY id DESC LIMIT 1", (sid,), one=True) or {}
    hours = db.q("SELECT * FROM hours WHERE sensor_id=? ORDER BY id DESC LIMIT 6", (sid,))
    lh = next((h for h in hours if h["hint"] != "inconclusive"), hours[0] if hours else None)
    wk = db.q("SELECT AVG(b0) b0 FROM hours WHERE sensor_id=? AND valid=1 AND ts>=?",
              (sid, (datetime.fromisoformat(st["last_ts"][:19]) - timedelta(days=7)).isoformat() if st.get("last_ts") else "0"), one=True)
    inlet_vs_week = (lh["b0"] / wk["b0"]) if lh and lh.get("b0") and wk and wk["b0"] else None
    unit = db.q("SELECT * FROM units WHERE id=?", (s["unit_id"],), one=True) if s and s["unit_id"] else None
    qc = last.get("qc_reason")
    return {"sensor": s["code"] if s else None, "sensor_id": sid, "facility_id": s and s["facility_id"],
            "status": st.get("last_status"), "status_ar": core.LEVEL_AR.get(st.get("last_status"), "—"),
            "reason_ar": st.get("ai_reason"), "time": st.get("last_ts"), "maintenance": bool(st.get("maintenance")),
            "last_change": st.get("last_change"), "unit": unit,
            "last_hour": lh, "last_hours": hours,
            "last_reading": {**{k: last.get(k) for k in ("ts", "b0", "b1", "t0", "t1", "z", "voc_mg", "qc_reason", "benz_rem24")},
                             "qc_ar": "صالحة" if qc == "ok" else "، ".join(core.FLAG_AR.get(f, f) for f in (qc or "").split(","))},
            "yn": json.loads(st["yn"]) if st.get("yn") else None,
            "anomalies": json.loads(st["anomalies"]) if st.get("anomalies") else [],
            "inlet_vs_week": round(inlet_vs_week, 2) if inlet_vs_week else None,
            "permit_voc_mg_m3": core.SETTINGS.permit_voc_mg_m3, "sources": [SRC_DEVICE]}


def facility_snapshot(fid: int) -> dict:
    db = _db()
    f = db.q("SELECT id,code,name,city,ftype,regulator,status FROM facilities WHERE id=?", (fid,), one=True)
    sensors = [sensor_snapshot(s["id"]) for s in db.q("SELECT id FROM sensors WHERE facility_id=?", (fid,))]
    open_cases = db.q("SELECT code,level,status,opened_ts,summary FROM cases WHERE facility_id=? AND status!='closed'", (fid,))
    return {"facility": f, "sensors": sensors, "open_cases": open_cases}


# ======================================================================== 1. reports
def report(fid: int | None = None, days: int = 7) -> dict:
    db = _db()
    fids = [fid] if fid else [r["id"] for r in db.q("SELECT id FROM facilities WHERE status='active'")]
    out = []
    for i in fids:
        snap = facility_snapshot(i)
        sens = []
        for s in snap["sensors"]:
            end = s["time"] or _now(i)
            start = (datetime.fromisoformat(end[:19]) - timedelta(days=days)).isoformat()
            H = db.q("SELECT ts,status,hint,b0,b1,t0,t1,rem_b,rem_t,voc_mg,z FROM hours WHERE sensor_id=? AND ts>=? ORDER BY ts",
                     (s["sensor_id"], start))
            cnt = pd.Series([h["status"] for h in H]).value_counts().to_dict() if H else {}
            v = [h for h in H if h["rem_b"] is not None]
            sens.append({"sensor": s["sensor"], "status_now": s["status"], "reason_ar": s["reason_ar"],
                         "hours_by_status": cnt, "hours_total": len(H),
                         "removal_benzene_mean": round(sum(h["rem_b"] for h in v) / len(v), 4) if v else None,
                         "removal_benzene_min": round(min(h["rem_b"] for h in v), 4) if v else None,
                         "stack_voc_max_mg_m3": round(max((h["voc_mg"] or 0) for h in v), 2) if v else None,
                         "anomalies_now": s["anomalies"], "yn": s["yn"],
                         "chart_hourly": [{"t": h["ts"], "b0": h["b0"], "b1": h["b1"], "status": h["status"]} for h in H]})
        cases = db.q("SELECT code,level,status,opened_ts,closed_ts FROM cases WHERE facility_id=? ORDER BY id DESC LIMIT 10", (i,))
        out.append({"facility": snap["facility"], "sensors": sens, "cases_recent": cases, "open_cases": snap["open_cases"]})
    return {"scenario": "report", "days": days, "facilities": out, "sources": [SRC_DEVICE]}


# ======================================================================== 2. warning notice (draft)
def notice_draft(fid: int) -> dict:
    core = _core()
    snap = facility_snapshot(fid)
    worst = max(snap["sensors"], key=lambda s: ["green", "maintenance", "inconclusive", "yellow", "red", "purple"].index(s["status"] or "green"), default=None)
    if not worst or worst["status"] not in ("yellow", "red", "purple"):
        return {"scenario": "notice_draft", "needed": False, "note_ar": "ما فيه مخالفة أو إنذار حاليًا يستدعي إشعار."}
    causes = advisor.root_cause(worst)
    sev = {"yellow": "إنذار مبكر", "red": "مخالفة: بلاغ أحمر", "purple": "طوارئ"}[worst["status"]]
    return {"scenario": "notice_draft", "needed": True, "status": "draft_for_ETMA_review",
            "status_ar": "مسودة. تحتاج مراجعة واعتماد ETMA قبل الإرسال، ومِسبار ليس جهة رقابية.",
            "facility": snap["facility"], "sensor": worst["sensor"], "severity": worst["status"], "severity_ar": sev,
            "violation_ar": worst["reason_ar"], "open_cases": snap["open_cases"],
            "evidence": [e for c in causes for e in c["evidence"]],
            "required_actions": advisor.recommendations(causes),
            "deadlines_ar": [f"تأكيد الاستلام خلال {core.ACK_H} ساعة وإلا يتصعّد للمدير",
                             "اتخاذ إجراء خلال 24 ساعة", "24 ساعة قراءات سليمة بعد الإجراء قبل الإغلاق",
                             f"إذا ما انقفل البلاغ خلال {core.CLOSE_H} ساعة يصير جاهز للرفع للجهة الرقابية"],
            "inspection_note_ar": "قد تجدول الجهة الرقابية المختصة زيارة تفتيشية وفق إجراءاتها المعتمدة إذا لم يُعالج البلاغ ضمن المهل.",
            "sources": [SRC_DEVICE]}


# ======================================================================== 3, 6, 12
def root_cause(fid: int) -> dict:
    snap = facility_snapshot(fid)
    return {"scenario": "root_cause", "facility": snap["facility"],
            "sensors": [{"sensor": s["sensor"], "status": s["status"], "causes": advisor.root_cause(s)} for s in snap["sensors"]],
            "sources": [SRC_DEVICE]}


def recommendations(fid: int) -> dict:
    snap = facility_snapshot(fid)
    return {"scenario": "recommendations", "facility": snap["facility"],
            "sensors": [{"sensor": s["sensor"], "status": s["status"],
                         "recommendations": advisor.recommendations(advisor.root_cause(s))} for s in snap["sensors"]],
            "sources": [SRC_DEVICE]}


def interpret(fid: int) -> dict:
    snap = facility_snapshot(fid)
    return {"scenario": "interpret", "facility": snap["facility"],
            "sensors": [{"sensor": s["sensor"], "status": s["status"], "status_ar": s["status_ar"], "reason_ar": s["reason_ar"],
                         "explanations": advisor.interpret(s)} for s in snap["sensors"]],
            "sources": [SRC_DEVICE]}


# ======================================================================== 4, 11. risk & priority
def _risk_score(s, hist):
    """0-100. Transparent sum of parts, so the chatbot can explain it."""
    parts = {}
    parts["status"] = {"purple": 50, "red": 40, "yellow": 20, "inconclusive": 10}.get(s["status"], 0)
    yn = s["yn"] or {}
    hl = yn.get("hours_left")
    parts["breakthrough"] = 20 if yn.get("status") == "breakthrough" else 15 if yn.get("status") == "early_breakthrough" else \
        (10 if hl is not None and hl < 72 else 0)
    parts["anomalies"] = min(10, 5 * sum(a["severity"] in ("high", "medium") for a in s["anomalies"]))
    parts["repeat_cases_90d"] = min(15, 5 * hist["cases_90d"])
    parts["slow_response"] = 5 if hist["mean_ack_h"] and hist["mean_ack_h"] > 1 else 0
    return min(100, sum(parts.values())), parts


def risk(fid: int | None = None) -> dict:
    db = _db()
    fids = [fid] if fid else [r["id"] for r in db.q("SELECT id FROM facilities WHERE status='active'")]
    rows = []
    for i in fids:
        snap = facility_snapshot(i)
        hist = history(i, brief=True)
        for s in snap["sensors"]:
            score, parts = _risk_score(s, hist)
            yn = s["yn"] or {}
            rows.append({"facility": snap["facility"], "sensor": s["sensor"], "status": s["status"], "risk_score": score,
                         "parts": parts, "hours_left_to_10pct": yn.get("hours_left"), "breakthrough_ratio": yn.get("ratio_now"),
                         "reason_ar": s["reason_ar"]})
    rows.sort(key=lambda r: -r["risk_score"])
    return {"scenario": "risk", "ranking": rows,
            "method_ar": "درجة من 100 = الحالة + اختراق الكربون (Yoon–Nelson) + الحالات غير الطبيعية + تكرار البلاغات + سرعة الاستجابة.",
            "sources": [SRC_DEVICE]}


def prioritize() -> dict:
    r = risk()
    return {"scenario": "inspection_priority",
            "order": [{"rank": k + 1, **x} for k, x in enumerate(r["ranking"])], "method_ar": r["method_ar"], "sources": r["sources"]}


# ======================================================================== 5. compare
def compare(fids: list[int]) -> dict:
    rep = report(None, 30)
    by = {f["facility"]["id"]: f for f in rep["facilities"]}
    rows = []
    for i in fids:
        f = by.get(i)
        if not f:
            continue
        h = history(i, brief=True)
        for s in f["sensors"]:
            rows.append({"facility": f["facility"]["name"], "code": f["facility"]["code"], "sensor": s["sensor"],
                         "status_now": s["status_now"], "removal_benzene_mean_30d": s["removal_benzene_mean"],
                         "removal_benzene_min_30d": s["removal_benzene_min"], "stack_voc_max_mg_m3_30d": s["stack_voc_max_mg_m3"],
                         "hours_red_30d": s["hours_by_status"].get("red", 0), "hours_yellow_30d": s["hours_by_status"].get("yellow", 0),
                         "cases_90d": h["cases_90d"], "mean_ack_h": h["mean_ack_h"]})
    return {"scenario": "compare", "rows": rows, "sources": [SRC_DEVICE]}


# ======================================================================== 7. history
def history(fid: int, brief=False) -> dict:
    db = _db()
    now = datetime.fromisoformat(_now(fid)[:19])
    cases = db.q("SELECT * FROM cases WHERE facility_id=? ORDER BY id", (fid,))
    d = lambda a, b: round((datetime.fromisoformat(b[:19]) - datetime.fromisoformat(a[:19])).total_seconds() / 3600, 1) if a and b else None
    rows = [{"code": c["code"], "level": c["level"], "status": c["status"], "opened": c["opened_ts"],
             "hours_to_ack": d(c["opened_ts"], c["ack_ts"]), "hours_to_action": d(c["opened_ts"], c["action_ts"]),
             "hours_to_close": d(c["opened_ts"], c["closed_ts"]), "escalated_manager": bool(c["esc_manager"]),
             "escalated_regulator": bool(c["esc_regulator"]), "summary": c["summary"]} for c in cases]
    acks = [r["hours_to_ack"] for r in rows if r["hours_to_ack"] is not None]
    out = {"cases_total": len(rows),
           "cases_90d": sum(1 for c in cases if c["opened_ts"] and datetime.fromisoformat(c["opened_ts"][:19]) >= now - timedelta(days=90)),
           "mean_ack_h": round(sum(acks) / len(acks), 1) if acks else None}
    if brief:
        return out
    maint = db.q("SELECT m.start_ts,m.end_ts,m.carbon_lb,s.code sensor FROM maintenance m JOIN sensors s ON s.id=m.sensor_id "
                 "WHERE s.facility_id=? ORDER BY m.id", (fid,))
    yellow = db.q("SELECT COUNT(*) n FROM notifications WHERE facility_id=? AND level='yellow' AND audience='facility'", (fid,), one=True)["n"]
    f = db.q("SELECT id,code,name FROM facilities WHERE id=?", (fid,), one=True)
    return {"scenario": "history", "facility": f, **out, "cases": rows, "carbon_changes": maint,
            "early_warnings_sent": yellow, "sources": [SRC_DEVICE]}


# ======================================================================== 8. inspector
def inspector_brief(fid: int) -> dict:
    snap = facility_snapshot(fid)
    h = history(fid)
    causes = {s["sensor"]: advisor.root_cause(s) for s in snap["sensors"]}
    checklist = ["تأكدوا أن جهاز مِسبار يقيس خطين: قبل الجهاز (P0) وبعده (P1)، وأن خط P1 نظيف بالهواء الصفري",
                 "اطلعوا على سجل تبديل الكربون وكمياته وقارنوه بتواريخ الإنذارات"]
    for sname, cs in causes.items():
        for c in cs:
            if c["code"] == "rollup":
                checklist.append(f"{sname}: افحصوا حالة الكربون فعليًا (عمره ووزنه) لأن القراءات تدل على Roll-up")
            if c["code"] == "bypass":
                checklist.append(f"{sname}: افحصوا صمامات التحويل وأي مسار يتجاوز الفلتر")
            if c["code"] == "inlet_surge":
                checklist.append(f"{sname}: راجعوا سجل التعبئة والتحميل وقت الارتفاع")
            if c["code"] in ("sensor_line", "data_gap"):
                checklist.append(f"{sname}: افحصوا الحساس وخط العينة والبوابة الطرفية")
    if any(c["escalated_manager"] for c in h["cases"]):
        checklist.append("فيه بلاغات تصعّدت لعدم التأكيد خلال ساعة: اسألوا عن آلية الاستجابة والمناوبات")
    return {"scenario": "inspector_brief", "facility": snap["facility"],
            "status_now": [{"sensor": s["sensor"], "status_ar": s["status_ar"], "reason_ar": s["reason_ar"]} for s in snap["sensors"]],
            "top_risks": {k: [c["title_ar"] for c in v if c["code"] != "healthy"] for k, v in causes.items()},
            "history": {k: h[k] for k in ("cases_total", "cases_90d", "mean_ack_h", "early_warnings_sent")},
            "open_cases": snap["open_cases"], "checklist_ar": checklist, "sources": [SRC_DEVICE]}


# ======================================================================== 9. what-if
def what_if(fid: int, removal_drop_pct=None, inlet_change_pct=None, delay_h=None) -> dict:
    core = _core()
    snap = facility_snapshot(fid)
    out = []
    for s in snap["sensors"]:
        h = s["last_hour"]
        if not h or not h.get("b0"):
            continue
        yn = s["yn"] or {}
        fit = yn.get("fit")
        yfit = {"k": fit["k"], "tau": fit["tau50_h"], "n_points": fit["n_points"], "r2": fit["r2"]} if fit else None
        r = whatif.device_what_if(h["b0"], h["b1"], h["t0"], h["t1"], dilution=200.0,
                                  removal_drop_pct=removal_drop_pct, inlet_change_pct=inlet_change_pct,
                                  yn_fit=yfit, hours_since_change=yn.get("hours_since_change"), delay_h=delay_h)
        if delay_h and not yfit:
            r["assumptions_ar"].append("ما فيه منحنى اختراق كافي بعد لتقدير أثر التأخير (الكربون لسا سليم)")
        out.append({"sensor": s["sensor"], **r})
    return {"scenario": "what_if", "facility": snap["facility"], "sensors": out, "sources": [SRC_DEVICE]}


# ======================================================================== 10. anomalies
def anomalies(fid: int | None = None, station_at: str | None = None) -> dict:
    if fid is None:
        st = station(station_at)
        return {"scenario": "anomalies", "station": st["site"], "events": st["anomalies_7d"], "sources": [SRC_EPA]}
    snap = facility_snapshot(fid)
    return {"scenario": "anomalies", "facility": snap["facility"],
            "sensors": [{"sensor": s["sensor"], "events": s["anomalies"]} for s in snap["sensors"]], "sources": [SRC_DEVICE]}


# ======================================================================== EPA station (real data, live replay)
_EPA = None


def _epa():
    global _EPA
    if _EPA is None:
        from .data import load
        _EPA = load()
    return _EPA


def station_time(at: str | None) -> pd.Timestamp:
    """Map the demo clock onto the same calendar hour of 2025 (the year the AI never saw)."""
    t = pd.Timestamp((at or _now())[:13] + ":00")
    try:
        return t.replace(year=2025)
    except ValueError:      # 29 Feb
        return t.replace(year=2025, day=28)


def station(at: str | None = None, hours: int = 72) -> dict:
    from .anomaly import load_detector
    from .data import SITE
    from .forecast import load_model, predict
    d = _epa()
    t = station_time(at)
    hist = d.loc[t - pd.Timedelta(hours=96):t]
    p = predict(hist)
    det = load_detector()
    ev = det.detect(d.loc[t - pd.Timedelta(days=7):t])
    win = d.loc[t - pd.Timedelta(hours=hours - 1):t]
    m = load_model()
    series = [{"t": i.isoformat(), "benzene": None if pd.isna(r.benzene_ppb) else round(float(r.benzene_ppb), 3),
               "toluene": None if pd.isna(r.toluene_ppb) else round(float(r.toluene_ppb), 3),
               "wind_dir": None if pd.isna(r.wind_dir_deg) else float(r.wind_dir_deg),
               "wind_speed": None if pd.isna(r.wind_speed_m_s) else float(r.wind_speed_m_s)} for i, r in win.iterrows()]
    nxt = d.loc[t + pd.Timedelta(hours=1):t + pd.Timedelta(hours=6), "benzene_ppb"]
    return {"scenario": "station", "site": SITE, "station_time": t.isoformat(), "demo_time": at,
            "note_ar": "بيانات حقيقية من محطة EPA (Deer Park, Texas) لسنة 2025، تُعاد ساعة بساعة مع ساعة العرض. "
                       "الذكاء الاصطناعي تدرب على 2024 فقط وما شاف 2025.",
            "forecast": p, "anomalies_7d": ev, "series": series,
            "truth_next_6h_max_ppb": None if nxt.isna().all() else round(float(nxt.max()), 3),
            "spike_threshold_ppb": round(m["spike_thr_ppb"], 3),
            "range": {"start": "2025-01-01T00:00:00", "end": "2025-12-31T23:00:00",
                      "demo_synced": station_time(None).isoformat()},
            "sources": [SRC_EPA, "model_epa_2024"]}


def station_what_if(at: str | None = None, sector: str | None = None, wind_speed: float | None = None) -> dict:
    d = _epa()
    t = station_time(at)
    r = whatif.station_what_if(d.loc[t - pd.Timedelta(hours=96):t], sector=sector, wind_speed=wind_speed)
    r["sources"] = [SRC_EPA, "model_epa_2024"]
    return r


def model_card() -> dict:
    import os
    from . import RESULTS_DIR
    out = {}
    for k in ("forecast_metrics", "anomaly_metrics", "replay_2025"):
        p = os.path.join(RESULTS_DIR, k + ".json")
        if os.path.exists(p):
            out[k] = json.load(open(p))
    return {"scenario": "model_card", **out}


# ======================================================================== one entry point for the chatbot
SCENARIOS = {
    "report": report, "notice_draft": notice_draft, "root_cause": root_cause, "risk": risk, "compare": compare,
    "recommendations": recommendations, "history": history, "inspector_brief": inspector_brief, "what_if": what_if,
    "anomalies": anomalies, "prioritize": prioritize, "interpret": interpret, "station": station,
    "station_what_if": station_what_if, "model_card": model_card, "facility_snapshot": facility_snapshot,
}
