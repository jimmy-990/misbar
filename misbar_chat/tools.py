"""The chatbot's tools.

Every tool is a thin wrapper over an EXISTING MISBAR route (/api/ai/*, /api/reports/*, /api/cases,
/api/facilities). Tools run through the server's own `api()` dispatcher with the logged-in user, so
permissions are exactly the same as in the web interface (a facility account gets 403 for other
facilities, the warning notice stays ETMA/admin only, ...).

Each tool returns three things:
  full   the endpoint's JSON as-is (used for the cards and the PDFs, so numbers are never retyped)
  llm    a trimmed copy for the model (large arrays removed to save tokens)
  card   optional structured block the chat UI renders (report, notice, causes, ...)
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from . import knowledge

OPS = ("admin", "etma", "auditor")
SECTORS = ["N-NE", "NE-E", "E-SE", "SE-S", "S-SW", "SW-W", "W-NW", "NW-N"]
SRC_KNOWLEDGE = "knowledge"


class ToolError(Exception):
    pass


class NeedFacility(ToolError):
    """The question did not say which facility and there is more than one: the chat shows facility buttons."""
    def __init__(self, msg: str, facilities: list[dict]):
        super().__init__(msg)
        self.facilities = facilities


@dataclass
class Ctx:
    """What a tool needs to call MISBAR as the current user."""
    api: Callable            # server.api(h, method, path, qs, body, u)
    api_error: type          # server.ApiError
    h: Any                   # request handler (passed through, unused by GET routes)
    user: dict
    page_facility: int | None = None
    page_case: int | None = None
    station_at: str | None = None
    _active: list | None = field(default=None, repr=False)

    @property
    def ops(self) -> bool:
        return self.user["role"] in OPS

    def get(self, path: str, **params) -> Any:
        qs = {k: [str(v)] for k, v in params.items() if v is not None and v != ""}
        try:
            return self.api(self.h, "GET", path, qs, {}, self.user)
        except self.api_error as e:
            raise ToolError(e.msg)

    def active_facilities(self) -> list[dict]:
        if self._active is None:
            self._active = [f for f in self.get("/api/facilities") if f.get("status") == "active"]
        return self._active

    def facility(self, args: dict, required: bool = True) -> int | None:
        """Facility id from the question, else the open page, else the user's own, else the only active one."""
        v = args.get("facility")
        if v not in (None, "", 0):
            try:
                return int(v)
            except (TypeError, ValueError):
                f = self._match_facility(str(v))
                if f:
                    return f
                raise NeedFacility(f"ما لقيت منشأة باسم «{v}». اختر المنشأة:", self.active_facilities())
        if self.page_facility:
            return self.page_facility
        if self.user.get("facility_id"):
            return self.user["facility_id"]
        act = self.active_facilities()
        if len(act) == 1:
            return act[0]["id"]
        if required:
            if not act:
                raise ToolError("ما فيه منشآت مفعّلة حاليًا.")
            raise NeedFacility("عندك أكثر من منشأة مفعّلة. اختر المنشأة:", act)
        return None

    def _match_facility(self, text: str) -> int | None:
        """'F-0001', 'مستودع الوقود (أ)', 'المستودع' ... -> id. Word-overlap on normalised Arabic."""
        t = text.strip().lower()
        act = self.active_facilities()
        for f in act:
            if t and (t == (f.get("code") or "").lower() or t in (f.get("name") or "").lower()):
                return f["id"]
        q = set(knowledge.tokens(text))
        best, score = None, 0
        for f in act:
            n = len(q & set(knowledge.tokens((f.get("name") or "") + " " + (f.get("code") or ""))))
            if n > score:
                best, score = f["id"], n
        if best:
            return best
        return act[0]["id"] if len(act) == 1 else None


# ------------------------------------------------------------------ trimming helpers
def _r(x, n=4):
    return round(x, n) if isinstance(x, float) else x


def _yn(yn):
    if not yn:
        return None
    fit = yn.get("fit") or {}
    return {"status": yn.get("status"), "ratio_now": yn.get("ratio_now"), "hours_left": yn.get("hours_left"),
            "hours_since_change": yn.get("hours_since_change"), "r2": fit.get("r2")}


def _anoms(a, n=4):
    return [{k: x.get(k) for k in ("type", "type_ar", "severity", "start", "end", "explain_ar")} for x in (a or [])[-n:]]


def _hour(h):
    if not h:
        return None
    return {k: _r(h.get(k)) for k in ("ts", "status", "hint", "b0", "b1", "t0", "t1", "rem_b", "rem_t", "z", "voc_mg")}


def _downsample(rows, n=180):
    if len(rows) <= n:
        return rows
    step = len(rows) / n
    return [rows[int(i * step)] for i in range(n)]


def _clean(obj, max_list=12):
    """Generic: round floats, cut long lists, drop chart arrays."""
    if isinstance(obj, dict):
        return {k: _clean(v, max_list) for k, v in obj.items() if k not in ("chart_hourly", "series", "data", "window")}
    if isinstance(obj, list):
        return [_clean(v, max_list) for v in obj[:max_list]]
    return _r(obj)


# ------------------------------------------------------------------ tool implementations
def t_facility_status(ctx, a):
    fid = ctx.facility(a)
    full = ctx.get("/api/ai/facility_snapshot", facility=fid)
    llm = {"facility": full["facility"], "open_cases": full["open_cases"], "sources": full.get("sources", ["device_simulated"]),
           "sensors": [{"sensor": s["sensor"], "status": s["status"], "status_ar": s["status_ar"], "reason_ar": s["reason_ar"],
                        "time": s["time"], "maintenance": s["maintenance"], "last_carbon_change": s["last_change"],
                        "last_hour": _hour(s["last_hour"]),
                        "last_reading": s["last_reading"], "breakthrough_yoon_nelson": _yn(s["yn"]),
                        "anomalies_last_24h": _anoms(s["anomalies"]), "inlet_vs_week_avg": s["inlet_vs_week"],
                        "permit_voc_mg_m3": s["permit_voc_mg_m3"]} for s in full["sensors"]]}
    llm["sources"] = ["device_simulated"]
    try:   # the fixed rule-table causes + recommendations, so "what should we do?" is always grounded
        rc = ctx.get("/api/ai/root_cause", facility=fid)
        llm["causes_and_recommendations"] = [
            {"sensor": s["sensor"], "causes": [{"title_ar": c["title_ar"], "confidence": c["confidence"],
                                                 "recommendations_text_ar": [r["text_ar"] for r in c["recommendations"]]}
                                                for c in s["causes"]]} for s in rc["sensors"]]
    except ToolError:
        pass
    return full, llm, None


def t_analytics_report(ctx, a):
    days = max(1, min(int(a.get("days") or 7), 30))
    all_fac = ctx.ops and a.get("facility") in (None, "", 0) and a.get("all_facilities")
    fid = None if all_fac else ctx.facility(a)
    full = ctx.get("/api/ai/report", facility=fid, days=days)
    llm = _clean({"days": days, "facilities": [
        {"facility": f["facility"], "open_cases": f["open_cases"], "cases_recent": f["cases_recent"][:5],
         "sensors": [{**{k: v for k, v in s.items() if k not in ("chart_hourly", "yn", "anomalies_now")},
                      "breakthrough_yoon_nelson": _yn(s["yn"]), "anomalies_now": _anoms(s["anomalies_now"], 3)}
                     for s in f["sensors"]]} for f in full["facilities"]], "sources": full["sources"]})
    card_data = {"days": days, "facilities": [
        {**f, "sensors": [{**s, "anomalies_now": _anoms(s["anomalies_now"], 3), "yn": _yn(s["yn"]),
                           "chart_hourly": _downsample(s["chart_hourly"])} for s in f["sensors"]]}
        for f in full["facilities"]], "sources": full["sources"]}
    pdf = {"kind": "report", "args": {"facility": fid, "days": days}}
    return full, llm, {"type": "report", "data": card_data, "pdf": pdf}


def t_warning_notice_draft(ctx, a):
    fid = ctx.facility(a)
    full = ctx.get("/api/ai/notice_draft", facility=fid)
    card = {"type": "notice", "data": full}
    if full.get("needed"):
        card["pdf"] = {"kind": "notice", "args": {"facility": fid}}
    return full, _clean(full), card


def t_root_cause(ctx, a):
    fid = ctx.facility(a)
    full = ctx.get("/api/ai/root_cause", facility=fid)
    return full, _clean(full), {"type": "causes", "data": full}


def t_explain_readings(ctx, a):
    fid = ctx.facility(a)
    full = ctx.get("/api/ai/interpret", facility=fid)
    return full, _clean(full), None


def t_risk_ranking(ctx, a):
    if ctx.ops and a.get("facility") in (None, "", 0) and not ctx.page_facility:
        full = ctx.get("/api/ai/prioritize")
        rows = full["order"]
    else:
        fid = ctx.facility(a)
        full = ctx.get("/api/ai/risk", facility=fid)
        rows = [{"rank": i + 1, **x} for i, x in enumerate(full["ranking"])]
    data = {"rows": rows, "method_ar": full.get("method_ar"), "sources": full.get("sources")}
    part_ar = {"status": "الحالة", "breakthrough": "اختراق الكربون", "anomalies": "الحالات غير الطبيعية",
               "repeat_cases_90d": "تكرار البلاغات 90 يوم", "slow_response": "بطء الاستجابة"}
    llm = {"method_ar": full.get("method_ar"), "sources": full.get("sources"),
           "note": "score_points = نقاط من درجة الخطر (من 100)، وليست أعدادًا. مثال: تكرار البلاغات 5 = خمس نقاط، مو خمس بلاغات.",
           "rows": [{"rank": x["rank"], "facility": x["facility"]["name"], "sensor": x["sensor"], "status": x["status"],
                     "risk_score": x["risk_score"], "score_points": {part_ar.get(k, k): v for k, v in (x.get("parts") or {}).items()},
                     "breakthrough_ratio": x.get("breakthrough_ratio"), "hours_left_to_10pct": x.get("hours_left_to_10pct"),
                     "reason_ar": x.get("reason_ar")} for x in rows[:15]]}
    return full, _clean(llm, 20), {"type": "ranking", "data": data}


def t_what_if(ctx, a):
    fid = ctx.facility(a)
    p = {k: a.get(k) for k in ("removal_drop_pct", "inlet_change_pct", "delay_h") if a.get(k) not in (None, "", 0)}
    if not p:
        raise ToolError("حدد تغيير واحد على الأقل: removal_drop_pct أو inlet_change_pct أو delay_h")
    full = ctx.get("/api/ai/what_if", facility=fid, **p)
    return full, _clean(full), {"type": "whatif", "data": {**full, "inputs": p}}


def t_station_forecast(ctx, a):
    at = a.get("at") or ctx.station_at
    full = ctx.get("/api/ai/station", at=at)
    llm = {k: full.get(k) for k in ("site", "station_time", "note_ar", "spike_threshold_ppb", "sources")}
    fc = dict(full.get("forecast") or {})
    if fc.get("risk"):   # readable percentages; alarm_threshold is a probability, not ppb
        fc["risk"] = {f"خلال {k[:-1]} ساعات": f"احتمال {round(v['probability'] * 100)}% (حد الإنذار {round(v['alarm_threshold'] * 100)}%)"
                                               + (" ← إنذار" if v.get("alarm") else "") for k, v in fc["risk"].items()}
    llm["model_forecast"] = fc
    llm["verification_what_really_happened"] = {
        "actual_max_benzene_next_6h_ppb": full.get("truth_next_6h_max_ppb"),
        "note_ar": "هذا اللي صار فعلًا بعد هذي الساعة في بيانات EPA الحقيقية (للتحقق من النموذج)، وليس توقعًا. لا تخلطه مع model_forecast."}
    llm["anomalies_7d"] = _anoms(full.get("anomalies_7d"), 5)
    llm["summary_ar"] = _station_summary(full.get("forecast") or {})
    llm = _clean(llm)
    card = {k: full.get(k) for k in ("site", "station_time", "forecast", "truth_next_6h_max_ppb", "spike_threshold_ppb", "sources")}
    card["series"] = [{"t": s["t"], "b": s["benzene"]} for s in full.get("series", [])]
    return full, llm, {"type": "forecast", "data": card}


def _station_summary(f: dict) -> str:
    """Deterministic one-paragraph reading of the forecast, so the model cannot invent probabilities."""
    st = f.get("state")
    reasons = "، ".join(r.get("text_ar", "") for r in (f.get("reasons") or [])[:3])
    tail = f" العوامل اللي ترفع الاحتمال مقارنة بالمعتاد: {reasons}." if reasons else ""
    if st == "no_data":
        return "ما فيه قراءة بنزين في هذي الساعة عند المحطة، فالنموذج ما يحسب احتمالات ولا توقع رقمي لهذي الساعة (لا تذكر أي احتمال)." + tail
    if st == "spike_now":
        return f"البنزين مرتفع الحين ({f.get('benzene_now_ppb')} ppb، حد الارتفاع {f.get('spike_threshold_ppb')} ppb)." + tail
    if st == "recent_spike":
        return "صار ارتفاع خلال آخر 6 ساعات، فالنموذج ما يصدر توقع نوبة جديدة الحين." + tail
    risk = f.get("risk") or {}
    parts = "، ".join(f"خلال {k[:-1]} ساعات {round(v['probability'] * 100)}%{' (إنذار)' if v.get('alarm') else ''}" for k, v in risk.items())
    head = "إنذار مبكر: النموذج يتوقع ارتفاع البنزين." if f.get("warning") else "هادئ: ما فيه ارتفاع متوقع."
    fc = f.get("forecast_6h_ppb") or {}
    six = f" البنزين المتوقع بعد 6 ساعات {fc.get('value')} ppb (مدى 80%: {fc.get('range_80pct')})." if fc else ""
    return f"{head} احتمال ارتفاع جديد: {parts}.{six}" + tail


def t_station_what_if(ctx, a):
    sector = a.get("sector")
    if sector and sector not in SECTORS:
        raise ToolError(f"الجهة لازم تكون وحدة من {SECTORS}")
    ws = a.get("wind_speed")
    if not sector and ws in (None, ""):
        raise ToolError("حدد جهة الرياح (sector) أو سرعتها (wind_speed)")
    full = ctx.get("/api/ai/station_what_if", at=a.get("at") or ctx.station_at, sector=sector, wind_speed=ws)
    return full, _clean(full), {"type": "station_whatif", "data": full}


def t_anomalies(ctx, a):
    if a.get("source") == "station":
        full = ctx.get("/api/ai/anomalies", source="station")
    else:
        full = ctx.get("/api/ai/anomalies", facility=ctx.facility(a))
    return full, _clean(full, 8), None


def t_facility_history(ctx, a):
    full = ctx.get("/api/ai/history", facility=ctx.facility(a))
    return full, _clean(full, 15), None


def t_inspector_brief(ctx, a):
    full = ctx.get("/api/ai/inspector_brief", facility=ctx.facility(a))
    return full, _clean(full), {"type": "brief", "data": full}


def t_model_card(ctx, a):
    full = ctx.get("/api/ai/model_card")
    fm, am, rp = full.get("forecast_metrics", {}), full.get("anomaly_metrics", {}), full.get("replay_2025", {})
    llm = _clean({"forecast_2025_test": {k: fm.get(k) for k in ("new_episode_warning", "forecast_6h_MAE_ppb", "spike_threshold_ppb_from_2024")},
                  "anomaly_test": {k: am.get(k) for k in ("per_type", "false_alarm_rate_on_real_2025_hours", "real_findings_without_injection", "baseline")},
                  "replay_2025": {k: rp.get(k) for k in ("episodes", "episodes_warned_before_start", "median_lead_h", "false_warnings_per_week",
                                                         "baseline_benzene_now_same_warning_time", "baseline_random_same_warning_time", "note")},
                  "data_note": "تدريب على بيانات EPA 2024 واختبار على 2025 كاملة (محطة Deer Park). البيانات هواء خارجي، فما تثبت الدقة داخل مصنع.",
                  "sources": ["epa_real", "model_epa_2024"]}, 10)
    return full, llm, None


def t_list_cases(ctx, a):
    rows = ctx.get("/api/cases")
    st = a.get("status") or "all"
    if st == "open":
        rows = [c for c in rows if c["status"] != "closed"]
    elif st == "closed":
        rows = [c for c in rows if c["status"] == "closed"]
    keep = ("id", "code", "fname", "fcode", "scode", "level", "status", "opened_ts", "ack_ts", "action_ts", "closed_ts", "summary")
    llm = {"count": len(rows), "cases": [{k: c.get(k) for k in keep} for c in rows[:15]], "sources": ["device_simulated"]}
    return rows, llm, None


def t_monthly_report(ctx, a):
    fid = ctx.facility(a)
    month = a.get("month") or ""
    if month and not re.fullmatch(r"\d{4}-\d{2}", month):
        raise ToolError("الشهر بصيغة YYYY-MM مثل 2026-01")
    full = ctx.get("/api/reports/monthly", facility=fid, month=month)
    if not full.get("facility"):
        raise ToolError("المنشأة غير موجودة")
    llm = _clean({"month": full["month"], "facility": {k: full["facility"].get(k) for k in ("id", "code", "name", "regulator")},
                  "sensors": full["sensors"], "sources": ["device_simulated"],
                  "note": "agg: n=دورات، g/y/r/i/m = عدد الدورات أخضر/أصفر/أحمر أو طوارئ/غير حاسم/صيانة، b0/b1 و t0/t1 متوسطات ppb قبل/بعد"})
    full["sources"] = ["device_simulated"]
    return full, llm, {"type": "monthly", "data": full, "pdf": {"kind": "monthly", "args": {"facility": fid, "month": full["month"]}}}


def _case_id(ctx, a) -> int:
    v = a.get("case") or ctx.page_case
    if v in (None, ""):
        raise ToolError("حدد رقم البلاغ (مثل C-0001). نادِ list_cases.")
    s = str(v).strip().upper()
    if s.isdigit():
        return int(s)
    for c in ctx.get("/api/cases"):
        if c["code"].upper() == s:
            return c["id"]
    raise ToolError(f"ما لقيت البلاغ {v}")


def t_incident_report(ctx, a):
    cid = _case_id(ctx, a)
    full = ctx.get(f"/api/reports/incident/{cid}")
    llm = _clean({k: v for k, v in full.items() if k not in ("window",)}, 20)
    llm["first_hours"] = [_clean(w) for w in full.get("window", [])[:6]]
    llm["sources"] = ["device_simulated"]
    data = {**full, "window": full.get("window", [])[:72], "sources": ["device_simulated"]}
    return full, llm, {"type": "incident", "data": data, "pdf": {"kind": "incident", "args": {"case": cid}},
                       "link": {"href": f"#incident-{cid}", "label": "فتح تقرير الحادثة في المنصة"}}


def t_search_knowledge(ctx, a):
    q = (a.get("query") or "").strip()
    if not q:
        raise ToolError("اكتب كلمات البحث")
    res = knowledge.search(q)
    res["sources"] = [SRC_KNOWLEDGE]
    card = {"type": "knowledge", "data": {"files": sorted({r["file"] for r in res["results"]})}} if res["results"] else None
    return res, res, card


def t_list_facilities(ctx, a):
    rows = ctx.get("/api/facilities")
    keep = ("id", "code", "name", "city", "ftype", "status", "worst", "open_cases")
    llm = {"facilities": [{k: f.get(k) for k in keep} for f in rows], "sources": ["device_simulated"]}
    return rows, llm, None


# ------------------------------------------------------------------ registry
_FAC = {"type": "string", "description": "رقم المنشأة أو رمزها F-0001. فاضي = الافتراضية"}

SPECS = [
    ("facility_status", t_facility_status, None,
     "حالة أجهزة المنشأة الحين: الحكم والسبب، آخر ساعة، اختراق الكربون وYoon–Nelson، الحالات غير الطبيعية، البلاغات المفتوحة.",
     {"facility": _FAC}, []),
    ("analytics_report", t_analytics_report, None,
     "تقرير تحليلي لفترة (افتراضي 7 أيام) مع بطاقة قابلة للتحميل PDF.",
     {"facility": _FAC, "days": {"type": "integer", "minimum": 1, "maximum": 30},
      "all_facilities": {"type": "boolean", "description": "ETMA: كل المنشآت"}}, []),
    ("warning_notice_draft", t_warning_notice_draft, ("etma", "admin"),
     "مسودة إشعار تحذيري للمنشأة (لمراجعة ETMA، ما تنرسل)، قابلة للتحميل PDF.",
     {"facility": _FAC}, []),
    ("root_cause", t_root_cause, None,
     "السبب المحتمل لحالة الجهاز بدرجة ثقة وأدلة، مع التوصيات.",
     {"facility": _FAC}, []),
    ("explain_readings", t_explain_readings, None,
     "معنى أرقام بطاقة الجهاز (الإزالة، z، المدخنة، الاختراق، Yoon–Nelson) بقيمها الحالية.",
     {"facility": _FAC}, []),
    ("risk_ranking", t_risk_ranking, None,
     "درجة الخطر من 100 وأجزاؤها. لـ ETMA بدون منشأة: أولويات التفتيش لكل المنشآت.",
     {"facility": _FAC}, []),
    ("what_if", t_what_if, None,
     "ماذا لو على الجهاز (تقدير): نزول الكفاءة %، تغير الحمل %، أو تأخير تبديل الكربون بالساعات.",
     {"facility": _FAC, "removal_drop_pct": {"type": "number", "description": "20 = تنزل 20%"},
      "inlet_change_pct": {"type": "number", "description": "50 = يزيد 50%"},
      "delay_h": {"type": "number", "description": "ساعات"}}, []),
    ("station_forecast", t_station_forecast, None,
     "توقع الذكاء الاصطناعي على بيانات EPA الحقيقية (2025): احتمال ارتفاع البنزين خلال 3/6/12 ساعة واللي صار فعلًا.",
     {"at": {"type": "string", "description": "مثل 2025-03-01T03:00:00"}}, []),
    ("station_what_if", t_station_what_if, None,
     "ماذا لو تغيرت الرياح عند محطة الرصد.",
     {"sector": {"type": "string", "enum": SECTORS}, "wind_speed": {"type": "number", "description": "m/s"},
      "at": {"type": "string"}}, []),
    ("anomalies", t_anomalies, None,
     "الحالات غير الطبيعية على جهاز المنشأة أو محطة الرصد.",
     {"facility": _FAC, "source": {"type": "string", "enum": ["device", "station"]}}, []),
    ("facility_history", t_facility_history, None,
     "سجل المنشأة: البلاغات وأوقات الاستجابة، تبديلات الكربون، الإنذارات المبكرة.",
     {"facility": _FAC}, []),
    ("inspector_brief", t_inspector_brief, OPS,
     "تحضير زيارة تفتيشية: الحالة، المخاطر، السجل، قائمة فحص.",
     {"facility": _FAC}, []),
    ("model_card", t_model_card, None,
     "أرقام اختبار الذكاء الاصطناعي (دقة النموذج وكيف اختُبر).",
     {}, []),
    ("list_cases", t_list_cases, None,
     "قائمة البلاغات ورموزها وحالاتها.",
     {"status": {"type": "string", "enum": ["open", "closed", "all"]}}, []),
    ("monthly_report", t_monthly_report, None,
     "التقرير الشهري للمنشأة، قابل للتحميل PDF.",
     {"facility": _FAC, "month": {"type": "string", "description": "YYYY-MM"}}, []),
    ("incident_report", t_incident_report, None,
     "تقرير حادثة لبلاغ، قابل للتحميل PDF.",
     {"case": {"type": "string", "description": "C-0001 أو رقمه"}}, []),
    ("search_knowledge", t_search_knowledge, None,
     "بحث في مكتبة المراجع: أسئلة علمية وصحية وتنظيمية، وعن المشروع والفريق والتكلفة.",
     {"query": {"type": "string", "description": "كلمات البحث"}}, ["query"]),
    ("list_facilities", t_list_facilities, None,
     "قائمة المنشآت (الرقم، الرمز، الاسم، الحالة).",
     {}, []),
]

TOOLS = {name: {"fn": fn, "roles": roles, "desc": desc, "props": props, "req": req}
         for name, fn, roles, desc, props, req in SPECS}


def allowed(name: str, role: str) -> bool:
    t = TOOLS.get(name)
    return bool(t) and (t["roles"] is None or role in t["roles"])


def schemas(role: str) -> list[dict]:
    out = []
    for name, t in TOOLS.items():
        if not allowed(name, role):
            continue
        out.append({"type": "function", "function": {
            "name": name, "description": t["desc"],
            "parameters": {"type": "object", "properties": t["props"], "required": t["req"]}}})
    return out


TITLE_AR = {"analytics_report": "تقرير تحليلي", "warning_notice_draft": "مسودة إشعار تحذيري", "monthly_report": "التقرير الشهري",
            "facility_status": "حالة المنشأة", "root_cause": "سبب الحالة", "explain_readings": "شرح القراءات",
            "risk_ranking": "درجة الخطر", "what_if": "ماذا لو", "anomalies": "الحالات غير الطبيعية",
            "facility_history": "سجل المنشأة", "inspector_brief": "تحضير زيارة تفتيشية"}


def choice_card(ctx: Ctx, name: str, args: dict, facilities: list[dict]) -> dict:
    """Buttons that re-run the same tool for one facility (and, for the analytics report, for all of them in one file)."""
    base = {k: v for k, v in (args or {}).items() if k not in ("facility", "all_facilities")}
    title = TITLE_AR.get(name, "")
    if name == "analytics_report":
        title += f" · آخر {max(1, min(int(base.get('days') or 7), 30))} أيام"
    opts = [{"label": f.get("name") or f.get("code") or f"#{f['id']}", "code": f.get("code"), "status": f.get("worst"),
             "say": f"{title} — {f.get('name')}" if title else f.get("name"),
             "tool": name, "args": {**base, "facility": f["id"]}} for f in facilities[:8]]
    if name == "analytics_report" and ctx.ops and len(facilities) > 1:
        opts.append({"label": f"كل المنشآت ({len(facilities)}) في ملف واحد", "all": True,
                     "say": f"{title} — كل المنشآت في ملف PDF واحد", "tool": name, "args": {**base, "all_facilities": True}})
    return {"type": "choose", "data": {"title": title, "options": opts}}


def run(ctx: Ctx, name: str, args: dict) -> dict:
    """-> {"ok": bool, "llm": <json for the model>, "card": {...}|None, "sources": [...]}"""
    if not allowed(name, ctx.user["role"]):
        return {"ok": False, "llm": {"error": "هذي الأداة غير متاحة لدور المستخدم."}, "card": None, "sources": []}
    try:
        full, llm, card = TOOLS[name]["fn"](ctx, args or {})
    except NeedFacility as e:
        ids = [{"id": f["id"], "code": f.get("code"), "name": f.get("name")} for f in e.facilities]
        return {"ok": False, "llm": {"error": str(e), "facilities": ids}, "card": choice_card(ctx, name, args, e.facilities),
                "sources": []}
    except ToolError as e:
        return {"ok": False, "llm": {"error": str(e)}, "card": None, "sources": []}
    except (ValueError, TypeError, KeyError) as e:
        return {"ok": False, "llm": {"error": f"مدخلات غير صحيحة: {e}"}, "card": None, "sources": []}
    src = (llm or {}).get("sources") or (full.get("sources") if isinstance(full, dict) else None) or []
    if card is not None:
        card["sources"] = src
    return {"ok": True, "llm": llm, "card": card, "sources": src}


def to_json(obj) -> str:
    s = json.dumps(obj, ensure_ascii=False, default=str, separators=(",", ":"))
    return s if len(s) < 12000 else s[:12000] + "…(مقطوع)"
