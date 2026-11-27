"""MISBAR core (v5): the dashboard's live engine.

Decision rules = misbar_ai/engine_real.py (published KAUST sensor constants, RCER-2015 limits):
  every 5-min cycle : quality checks, removal, "did the device ADD benzene?" (z > 3 vs sensor noise),
                      stack VOC vs the permit limit
  every hour        : RED   = 3 of the last 4 hours the device added benzene or the stack is over the limit
                      YELLOW= 2 hours in a row benzene removal < 90 % (or the permit %), or the AI warns
                      INCONCLUSIVE = more than half the cycles of the hour failed quality checks
  extra safety      : PURPLE (emergency) = removal of benzene AND toluene < 10 % for 30 min (cycle level)
AI every hour (misbar_ai): Yoon-Nelson carbon breakthrough (time left) + anomaly detection on the
device's own outlet readings. Neither needs outside training data.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta

from . import db
from misbar_ai import engine_real as E
from misbar_ai.breakthrough import fit_yoon_nelson

CYC_PER_H = 12
BYPASS_CYCLES = 6        # 30 min with <10 % removal of both = emergency
YELLOW_YN_H = 36         # Yoon-Nelson: <36 h left to 10 % breakthrough -> early warning
YN_TARGET = 0.10        # time left = until benzene out reaches 10 % of benzene in
YN_EARLY = 0.05         # early breakthrough: clearly above sensor noise (~1-2 %)
# 1-sigma noise of an hourly mean of B1: LOD/3 / sqrt(12 readings x 12 cycles)  [KAUST LOD 11.4 ppb]
NOISE_HOUR_PPB = E.LOD_PPB["benzene"] / 3 / math.sqrt(144)
YN_WINDOW_H = 96        # fit the recent rising part of the curve
ACK_H = 1
CLOSE_H = 72
VERIFY_CYCLES = 288      # 24 h of clean cycles
SETTINGS = E.Settings()

LEVEL_AR = {"green": "أخضر", "yellow": "أصفر", "red": "أحمر", "purple": "طوارئ",
            "inconclusive": "غير حاسم", "maintenance": "صيانة"}
FLAG_AR = {"noisy_optics": "ضجيج الحساس عالي", "P1_line_contaminated": "خط العينة بعد الجهاز غير نظيف (الهواء الصفري)",
           "B0_missing": "قراءة ناقصة", "B1_missing": "قراءة ناقصة", "T0_missing": "قراءة ناقصة", "T1_missing": "قراءة ناقصة",
           "B0_negative": "قراءة سالبة", "B1_negative": "قراءة سالبة", "T0_negative": "قراءة سالبة", "T1_negative": "قراءة سالبة"}
HINT_AR = {"added": "الجهاز أضاف بنزين (أعلى من تشويش الحساس)", "over_limit": "المدخنة فوق حد التصريح",
           "weak": "إزالة البنزين أقل من الحد", "ok": "سليم"}


def _t(s):
    return datetime.fromisoformat(s[:19])


def settings_for(sensor):
    s = E.Settings()
    s.dilution = float(sensor.get("dilution") or 200)
    return s


# ---------------- AI on the device (hourly) ----------------
def device_ai(sid, st, now_ts):
    """Yoon-Nelson time-left + anomaly detection on the outlet, from hours since the last carbon change."""
    since = st.get("last_change") or "1900-01-01"
    H = db.q("SELECT ts,b0,b1,t0,t1,valid FROM hours WHERE sensor_id=? AND ts>=? ORDER BY ts", (sid, since[:13]))
    H = [h for h in H if h["valid"] and h["b0"]]
    yn = {"status": "need_data", "points": len(H)}
    if len(H) >= 6:
        t0 = _t(since)
        t = [(_t(h["ts"]) - t0).total_seconds() / 3600 for h in H]
        r = [max(0.0, h["b1"]) / h["b0"] for h in H]
        # 6 h moving average: one hour of B1 is ~0.3 ppb of sensor noise, so single hours are too noisy
        rs = [sum(r[max(0, i - 5):i + 1]) / len(r[max(0, i - 5):i + 1]) for i in range(len(r))]
        r_now = rs[-1]
        t_now = (_t(now_ts) - t0).total_seconds() / 3600
        yn.update({"ratio_now": round(r_now, 4), "hours_since_change": round(t_now, 1)})
        fit = fit_yoon_nelson(t[-YN_WINDOW_H:], rs[-YN_WINDOW_H:])
        if fit and fit.r2 >= 0.5:
            yn.update({"fit": {"r2": round(fit.r2, 3), "tau50_h": round(fit.tau, 1), "k": round(fit.k, 4), "n_points": fit.n_points},
                       "hours_left": round(max(0.0, fit.time_to(YN_TARGET) - t_now), 1)})
        if r_now >= YN_TARGET:
            yn.update({"status": "breakthrough", "hours_left": 0.0})
        elif r_now >= YN_EARLY:
            yn["status"] = "early_breakthrough"
        elif "hours_left" in yn:
            yn["status"] = "fitted"
        else:
            yn["status"] = "healthy"
    anomalies = []
    if len(H) >= 72:
        try:
            import pandas as pd
            from misbar_ai.anomaly import fit_self
            d = pd.DataFrame({"b": [h["b1"] for h in H], "t": [h["t1"] for h in H]},
                             index=pd.to_datetime([h["ts"][:13] + ":00" for h in H]))
            d = d[~d.index.duplicated()].asfreq("h")
            hist = d.iloc[:-24]
            if hist["b"].notna().sum() >= 48:
                det = fit_self(hist, b="b", t="t", min_abs=NOISE_HOUR_PPB * 3)
                ev = det.detect(d.iloc[-48:])
                cut = d.index[-24]
                anomalies = [e for e in ev if pd.Timestamp(e["end"]) >= cut and e["type"] in ("drift", "stuck", "spike", "ratio", "missing")]
        except Exception as e:  # pragma: no cover
            print("anomaly error:", e)
    return yn, anomalies


# ---------------- hourly evaluation ----------------
def close_hour(sensor, st, hour_key, now_ts):
    sid = sensor["id"]
    rows = db.q("SELECT * FROM readings WHERE sensor_id=? AND substr(ts,1,13)=? ORDER BY id", (sid, hour_key))
    if not rows:
        return st.get("hour_status") or "green", None
    s = settings_for(sensor)
    res = [E.evaluate_cycle(E.Cycle(_t(r["ts"]), r["b0"], r["b1"], r["t0"], r["t1"], r["noise_ratio"] or 1.0,
                                    r["zero_p1"]), s) for r in rows]
    for r, x in zip(rows, res):     # keep the quality verdict made at ingest (it used the last zero-air blank)
        if r["qc_reason"] != "ok":
            x["valid"] = False
    hr = E.evaluate_hour(res, s)
    ok = [r for r, x in zip(rows, res) if x["valid"]]
    mean = lambda k: (sum(r[k] for r in ok) / len(ok)) if ok else None
    rem_t = [x["removal_toluene"] for x in res if x["valid"] and x["removal_toluene"] is not None]
    hint = hr.get("status_hint") if "status_hint" in hr else None
    hid = db.x("INSERT INTO hours(sensor_id,ts,hint,z,rem_b,rem_t,voc_mg,valid,n,b0,b1,t0,t1,totals_pass) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (sid, hour_key + ":00", hint or "inconclusive", hr.get("z_hour"), hr.get("removal_benzene"),
          sum(rem_t) / len(rem_t) if rem_t else None, hr.get("stack_voc_out_mg_m3_min"), 1 if hint else 0, len(rows),
          mean("b0"), mean("b1"), mean("t0"), mean("t1"), 1 if hr.get("totals_test_says_pass") else 0))
    yn, anomalies = device_ai(sid, st, now_ts)
    # only hours since the last carbon change count: a fresh bed must not inherit the old bed's red hours
    since = (st.get("last_change") or "1900-01-01")[:13]
    last = db.q("SELECT hint FROM hours WHERE sensor_id=? AND ts>=? ORDER BY id DESC LIMIT 4", (sid, since))
    hints = [h["hint"] for h in last]
    reasons = []
    if not hint:
        status = "inconclusive"
    elif sum(h in ("added", "over_limit") for h in hints) >= s.red_hours_needed:
        status = "red"
        reasons.append(HINT_AR["added" if "added" in hints else "over_limit"])
    else:
        status = "green"
        if len(hints) >= 2 and all(h in ("weak", "added", "over_limit") for h in hints[:2]):
            status = "yellow"; reasons.append(HINT_AR[hints[0]] + " لساعتين متتاليتين")
        if yn["status"] in ("breakthrough", "early_breakthrough"):
            status = "yellow"
            reasons.append(f"بدأ اختراق البنزين للكربون: الخارج {yn['ratio_now'] * 100:.1f}% من الداخل (متوسط 6 ساعات)")
        elif yn.get("hours_left") is not None and yn["hours_left"] < YELLOW_YN_H:
            status = "yellow"
            reasons.append(f"Yoon–Nelson: باقي تقريبًا {yn['hours_left']:.0f} ساعة قبل ما يوصل البنزين الخارج 10% من الداخل")
        if any(a["type"] in ("drift", "stuck") for a in anomalies):
            status = "yellow"
            a = next(a for a in anomalies if a["type"] in ("drift", "stuck"))
            reasons.append("اكتشاف حالة غير طبيعية: " + a["explain_ar"])
    db.x("UPDATE hours SET status=?, yn_left=?, anomaly=?, reason=? WHERE id=?",
         (status, yn.get("hours_left"), json.dumps(anomalies, ensure_ascii=False) if anomalies else None,
          " · ".join(reasons), hid))
    db.x("UPDATE sensor_state SET hour_status=?, yn=?, anomalies=?, ai_reason=?, ai_rul=?, ai_p=? WHERE sensor_id=?",
         (status, json.dumps(yn), json.dumps(anomalies, ensure_ascii=False), " · ".join(reasons),
          yn.get("hours_left"), yn.get("ratio_now"), sid))
    return status, hr


# ---------------- ingest one cycle ----------------
def ingest(sensor, rec):
    """sensor: dict row; rec: dict with ts,b0,b1,t0,t1 (+optional zero_p1,noise_ratio,flow,temp,rh)."""
    sid = sensor["id"]
    st = db.q("SELECT * FROM sensor_state WHERE sensor_id=?", (sid,), one=True)
    if not st:
        db.x("INSERT INTO sensor_state(sensor_id,last_change) VALUES(?,?)", (sid, rec["ts"]))
        st = db.q("SELECT * FROM sensor_state WHERE sensor_id=?", (sid,), one=True)
    b0, b1, t0, t1 = (float(rec[k]) for k in ("b0", "b1", "t0", "t1"))
    noise = float(rec.get("noise_ratio") or 1.0)
    zero = rec.get("zero_p1")
    last_zero = float(zero) if zero not in (None, "") else st["last_zero"]

    # hour boundary: evaluate the finished hour first
    hk = rec["ts"][:13]
    hour_status = st.get("hour_status") or "green"
    if st.get("last_hour") and st["last_hour"] != hk and not st["maintenance"]:
        hour_status, _ = close_hour(sensor, st, st["last_hour"], rec["ts"])
        st = db.q("SELECT * FROM sensor_state WHERE sensor_id=?", (sid,), one=True)

    s = settings_for(sensor)
    r = E.evaluate_cycle(E.Cycle(_t(rec["ts"]), b0, b1, t0, t1, noise, last_zero), s)
    valid = r["valid"]
    qc = "ok" if valid else ",".join(r["flags"])
    dB = b1 - b0
    tol_rem, benz_rem = r["removal_toluene"], r["removal_benzene"]
    ci = dB / (t0 - t1) if (t0 - t1) > 30 else None
    bypass = st["bypass_run"]
    if valid and tol_rem is not None and benz_rem is not None:
        bypass = bypass + 1 if (tol_rem < 0.10 and benz_rem < 0.10) else 0
    invalid_run = 0 if valid else st["invalid_run"] + 1
    run = st["run"] + 1 if r["benzene_added"] else (st["run"] if not valid else 0)
    cum_t = st["cum_t"] + max(t0 - t1, 0)

    w = db.q("SELECT b0,b1 FROM readings WHERE sensor_id=? AND qc_reason='ok' ORDER BY id DESC LIMIT 287", (sid,))
    if valid:
        w = w + [{"b0": b0, "b1": b1}]
    rem24 = None
    if len(w) >= CYC_PER_H:
        s0 = sum(x["b0"] for x in w); s1 = sum(x["b1"] for x in w)
        rem24 = 1 - s1 / s0 if s0 else None

    if st["maintenance"]:
        status = "maintenance"
    elif bypass >= BYPASS_CYCLES:
        status = "purple"
    else:
        status = hour_status

    db.x("INSERT INTO readings(sensor_id,ts,b0,b1,t0,t1,zero_p1,noise_ratio,flow,temp,rh,status,qc_reason,dB,"
         "tol_removal,ci,benz_rem24,run,ai_p,ai_rul,z,over_permit,voc_mg) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (sid, rec["ts"], b0, b1, t0, t1, zero, noise, rec.get("flow"), rec.get("temp"), rec.get("rh"),
          status, qc, round(dB, 2), tol_rem, ci, rem24, run, st["ai_p"], st["ai_rul"],
          round(r["z"], 2), 1 if r["over_permit_limit"] else 0, round(r["stack_voc_out_mg_m3_min"], 2)))
    db.x("UPDATE sensor_state SET run=?,bypass_run=?,invalid_run=?,last_zero=?,last_status=?,cum_t=?,last_ts=?,last_hour=? "
         "WHERE sensor_id=?", (run, bypass, invalid_run, last_zero, status, cum_t, rec["ts"], hk, sid))
    db.x("UPDATE sensors SET last_seen=? WHERE id=?", (rec["ts"], sid))
    st2 = dict(st); st2["last_status"] = st["last_status"]
    react(sensor, st2, status, rec, dB, invalid_run, rem24, None)
    return {"status": status, "qc": qc, "dB": round(dB, 2), "z": round(r["z"], 2)}


# ---------------- alerts, cases, escalation ----------------
def notify(fid, audience, level, text, case_id=None, ts=None):
    db.x("INSERT INTO notifications(facility_id,audience,ts,level,text,case_id) VALUES(?,?,?,?,?,?)",
         (fid, audience, ts or db.now_iso(), level, text, case_id))


def outbox(channel, recipient, text, ts=None):
    db.x("INSERT INTO outbox(ts,channel,recipient,text) VALUES(?,?,?,?)", (ts or db.now_iso(), channel, recipient, text))


def _contacts(fid, on_call_only=False):
    sql = "SELECT * FROM contacts WHERE facility_id=?" + (" AND on_call=1" if on_call_only else "")
    return db.q(sql, (fid,))


def case_event(cid, ts, actor, event, note=""):
    db.x("INSERT INTO case_events(case_id,ts,actor,event,note) VALUES(?,?,?,?,?)", (cid, ts, actor, event, note))


def case_summary(sid, level, dB):
    if level == "purple":
        return "الجهاز لا يعالج الهواء: إزالة البنزين والتولوين أقل من 10% لمدة 30 دقيقة"
    h = db.q("SELECT hint,z,voc_mg,b0,b1 FROM hours WHERE sensor_id=? AND hint IN ('added','over_limit') "
             "ORDER BY id DESC LIMIT 1", (sid,), one=True)
    if h and h["hint"] == "added":
        return (f"الجهاز أضاف بنزين في 3 من آخر 4 ساعات: البنزين بعد الجهاز {h['b1']:.1f} ppb وقبله {h['b0']:.1f} ppb "
                f"عند الحساس (z = {h['z']:.1f}، أعلى من تشويش الحساس)")
    if h:
        return (f"المدخنة فوق حد التصريح في 3 من آخر 4 ساعات: البنزين والتولوين وحدهم ≥ {h['voc_mg']:.1f} mg/m³ "
                f"والحد {SETTINGS.permit_voc_mg_m3:g} mg/m³")
    return "الجهاز أضاف بنزين أو المدخنة فوق الحد في 3 من آخر 4 ساعات"


def open_case(sensor, level, rec, dB):
    fid = sensor["facility_id"]
    c = db.q("SELECT * FROM cases WHERE sensor_id=? AND status!='closed' ORDER BY id DESC", (sensor["id"],), one=True)
    fac = db.q("SELECT * FROM facilities WHERE id=?", (fid,), one=True)
    if c:
        if level == "purple" and c["level"] != "purple":
            db.x("UPDATE cases SET level='purple' WHERE id=?", (c["id"],))
            case_event(c["id"], rec["ts"], "مِسبار", "ترقية إلى طوارئ")
        db.x("UPDATE cases SET peak_dB=CASE WHEN peak_dB IS NULL OR peak_dB<? THEN ? ELSE peak_dB END, green_run=0 WHERE id=?",
             (dB, dB, c["id"]))
        return c["id"], False
    n = (db.q("SELECT COUNT(*) n FROM cases", one=True)["n"] or 0) + 1
    code = f"C-{n:04d}"
    cid = db.x("INSERT INTO cases(code,facility_id,sensor_id,level,status,opened_ts,peak_dB,summary) VALUES(?,?,?,?,?,?,?,?)",
               (code, fid, sensor["id"], level, "open", rec["ts"], dB,
                case_summary(sensor["id"], level, dB)))
    case_event(cid, rec["ts"], "مِسبار", "فتح البلاغ", f"المستوى: {LEVEL_AR[level]}")
    return cid, True


def react(sensor, st, status, rec, dB, invalid_run, rem24, ai_rul):
    fid = sensor["facility_id"]
    fac = db.q("SELECT name,code FROM facilities WHERE id=?", (fid,), one=True)
    tag = f"مِسبار — {fac['name']} ({fac['code']}) · {sensor['code']}"
    ts = rec["ts"]
    prev = st["last_status"]
    if status == "maintenance":
        return
    # yellow: one message per episode, to the facility engineer only
    if status == "yellow" and not st["yellow_open"]:
        why = (db.q("SELECT ai_reason FROM sensor_state WHERE sensor_id=?", (sensor["id"],), one=True) or {}).get("ai_reason") \
            or "إنذار مبكر"
        notify(fid, "facility", "yellow", f"{tag}: إنذار مبكر. {why}. التوصية: جدولوا تبديل الكربون خلال 24 ساعة.", ts=ts)
        for c in _contacts(fid):
            if c["role"] in ("مهندس البيئة", "engineer"):
                outbox("email", c["email"] or c["phone"], f"{tag}: إنذار مبكر. {why}.", ts)
        db.x("UPDATE sensor_state SET yellow_open=1 WHERE sensor_id=?", (sensor["id"],))
    if status == "green" and st["yellow_open"]:
        recent = db.q("SELECT status FROM readings WHERE sensor_id=? ORDER BY id DESC LIMIT 72", (sensor["id"],))
        if len(recent) == 72 and all(r["status"] == "green" for r in recent):   # 6 h of green closes the episode
            db.x("UPDATE sensor_state SET yellow_open=0 WHERE sensor_id=?", (sensor["id"],))
    # red / purple: case to facility + ETMA at the same moment
    if status in ("red", "purple"):
        cid, new = open_case(sensor, status, rec, dB)
        if new or (status == "purple" and prev != "purple"):
            if status == "red":
                txt = f"{tag}: بلاغ أحمر. {case_summary(sensor['id'], 'red', dB)}. المطلوب: تأكيد خلال ساعة وإجراء خلال 24 ساعة."
            else:
                txt = f"{tag}: طوارئ. الجهاز لا يعالج الهواء منذ 30 دقيقة (إزالة أقل من 10%). طبقوا خطة الطوارئ وبلّغوا المركز الوطني فورًا. تقرير الحادثة جاهز."
            notify(fid, "facility", status, txt, cid, ts)
            notify(fid, "etma", status, txt, cid, ts)
            for c in _contacts(fid, on_call_only=(status == "purple")) or _contacts(fid):
                outbox("sms", c["phone"], txt, ts)
                if status == "purple":
                    outbox("voice", c["phone"], "اتصال آلي: طوارئ في جهاز المعالجة. راجعوا مِسبار فورًا.", ts)
            if status == "purple":
                outbox("beacon", sensor["code"], "تشغيل الإشارة الضوئية عند منصة التعبئة", ts)
    # data gap: 6 h inconclusive -> ETMA sees it
    if invalid_run >= 6 * CYC_PER_H and not st["gap_notified"]:
        notify(fid, "etma", "inconclusive", f"{tag}: فجوة بيانات (قراءات غير حاسمة لمدة 6 ساعات). يحتاج فحص الحساس أو خط العينة.", ts=ts)
        db.x("UPDATE sensor_state SET gap_notified=1 WHERE sensor_id=?", (sensor["id"],))
    if invalid_run == 0 and st["gap_notified"]:
        db.x("UPDATE sensor_state SET gap_notified=0 WHERE sensor_id=?", (sensor["id"],))
    tick_cases(sensor, status, ts)


def tick_cases(sensor, status, ts):
    """Escalation and verification, driven by the sensor's own clock (works for live and simulated time)."""
    c = db.q("SELECT * FROM cases WHERE sensor_id=? AND status!='closed' ORDER BY id DESC", (sensor["id"],), one=True)
    if not c:
        return
    now = _t(ts)
    fid = c["facility_id"]
    if c["status"] == "open" and not c["esc_manager"] and now - _t(c["opened_ts"]) > timedelta(hours=ACK_H):
        db.x("UPDATE cases SET esc_manager=1 WHERE id=?", (c["id"],))
        case_event(c["id"], ts, "مِسبار", "تصعيد للمدير", "ما تم التأكيد خلال ساعة")
        notify(fid, "manager", "red", f"تصعيد: البلاغ {c['code']} ما تأكد خلال ساعة.", c["id"], ts)
    if not c["esc_regulator"] and now - _t(c["opened_ts"]) > timedelta(hours=CLOSE_H):
        db.x("UPDATE cases SET esc_regulator=1 WHERE id=?", (c["id"],))
        case_event(c["id"], ts, "مِسبار", "جاهز للرفع للجهة الرقابية", "ما انقفل خلال 72 ساعة")
        notify(fid, "etma", "red", f"البلاغ {c['code']} ما انقفل خلال 72 ساعة: جاهز لرفعه للجهة الرقابية حسب اتفاق البرنامج.", c["id"], ts)
    if c["status"] in ("action", "verifying"):
        # clean cycle = valid reading with benzene after <= before (yellow from the old 24 h window still counts);
        # invalid/maintenance cycles pause the count, red/purple reset it
        gr = 0 if status in ("red", "purple") else c["green_run"] + (1 if status in ("green", "yellow") else 0)
        db.x("UPDATE cases SET green_run=? WHERE id=?", (gr, c["id"]))
        if c["status"] == "action" and status in ("green", "yellow"):
            db.x("UPDATE cases SET status='verifying' WHERE id=?", (c["id"],))
            case_event(c["id"], ts, "مِسبار", "بدأ التحقق", "24 ساعة من القراءات السليمة")
        if gr >= VERIFY_CYCLES and not c["verified_ts"]:
            db.x("UPDATE cases SET verified_ts=? WHERE id=?", (ts, c["id"]))
            case_event(c["id"], ts, "مِسبار", "اكتمل التحقق", "24 ساعة سليمة. جاهز للإغلاق من ETMA")
            notify(fid, "etma", "green", f"البلاغ {c['code']}: اكتمل التحقق 24 ساعة. جاهز للإغلاق.", c["id"], ts)


def start_maintenance(sensor_id, unit_id, user_id, ts, note=""):
    db.x("UPDATE sensor_state SET maintenance=1 WHERE sensor_id=?", (sensor_id,))
    return db.x("INSERT INTO maintenance(sensor_id,unit_id,start_ts,note,user_id) VALUES(?,?,?,?,?)",
                (sensor_id, unit_id, ts, note, user_id))


def end_maintenance(sensor_id, user_id, ts, carbon_lb=None, note=""):
    m = db.q("SELECT * FROM maintenance WHERE sensor_id=? AND end_ts IS NULL ORDER BY id DESC", (sensor_id,), one=True)
    if m:
        db.x("UPDATE maintenance SET end_ts=?, carbon_lb=?, note=COALESCE(note,'')||? WHERE id=?",
             (ts, carbon_lb, (" · " + note) if note else "", m["id"]))
    db.x("UPDATE sensor_state SET maintenance=0, run=0, bypass_run=0, cum_t=0, last_change=?, yellow_open=0, "
         "ai_p=NULL, ai_rul=NULL, cycles_since_ai=0, hour_status='green', yn=NULL, anomalies=NULL, ai_reason=NULL, "
         "last_hour=NULL WHERE sensor_id=?", (ts, sensor_id))
    s = db.q("SELECT unit_id FROM sensors WHERE id=?", (sensor_id,), one=True)
    if s and s["unit_id"]:
        db.x("UPDATE units SET last_change=? WHERE id=?", (ts, s["unit_id"]))
    c = db.q("SELECT * FROM cases WHERE sensor_id=? AND status IN ('open','acknowledged') ORDER BY id DESC", (sensor_id,), one=True)
    if c:
        db.x("UPDATE cases SET status='action', action_ts=?, action_note=? WHERE id=?", (ts, "تبديل الكربون", c["id"]))
        case_event(c["id"], ts, "المنشأة", "تم الإجراء", "تبديل الكربون")
