"""اختبارات مساعد مِسبار (بدون اتصال بالإنترنت وبدون مفتاح: نموذج وهمي بدل Groq).

    python tests/test_chat.py

يجهز قاعدة بيانات مؤقتة (حوالي دقيقة)، ثم يختبر: الصلاحيات، كل الأدوات، الاختصارات بدون ذكاء اصطناعي،
حلقة الأدوات بنموذج وهمي، مكتبة المراجع، ملفات PDF الأربعة، ومسارات HTTP.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["MISBAR_DB"] = os.path.join(tempfile.mkdtemp(), "chat_test.db")
os.environ["GROQ_API_KEY"] = ""          # never call the real provider from tests
os.environ["CHAT_LOG"] = "0"
os.chdir(ROOT)

import server  # noqa: E402
from misbar_core import db  # noqa: E402
from misbar_chat import agent, config, knowledge, llm, pdf, tools  # noqa: E402

config.GROQ_API_KEY = ""
ok = 0


def check(name, cond):
    global ok
    assert cond, name
    ok += 1
    print("  ✓", name)


def user(email):
    return db.q("SELECT id,email,name,phone,role,facility_id,active FROM users WHERE email=?", (email,), one=True)


def ctx(email, **kw):
    return tools.Ctx(api=server.api, api_error=server.ApiError, h=None, user=user(email), **kw)


def main():
    print("تجهيز قاعدة بيانات مؤقتة …")
    db.conn()
    server.seed()
    eng, etma, aud, mgr4 = ctx("engineer@f1.sa"), ctx("etma@misbar.sa"), ctx("auditor@misbar.sa"), ctx("manager@f4.sa")

    print("الصلاحيات")
    names = lambda role: {s["function"]["name"] for s in tools.schemas(role)}
    check("المهندس ما يشوف أداة الإشعار التحذيري", "warning_notice_draft" not in names("engineer"))
    check("المهندس ما يشوف مساعد المفتش", "inspector_brief" not in names("engineer"))
    check("ETMA تشوف الإشعار التحذيري", "warning_notice_draft" in names("etma"))
    check("المدقق ما يشوف الإشعار التحذيري", "warning_notice_draft" not in names("auditor"))
    r = tools.run(eng, "warning_notice_draft", {})
    check("تشغيل الإشعار من حساب المهندس مرفوض", not r["ok"])
    r = tools.run(eng, "facility_status", {"facility": 2})
    check("حساب المنشأة ما يشوف منشأة ثانية (403)", not r["ok"] and "تابعة" in r["llm"]["error"])
    check("ملف PDF للإشعار مرفوض للمهندس", _raises(lambda: pdf.build(eng, "notice", {"facility": 1})))

    print("الأدوات")
    for name, args in [("facility_status", {}), ("analytics_report", {}), ("root_cause", {}), ("explain_readings", {}),
                       ("risk_ranking", {}), ("what_if", {"removal_drop_pct": 20}), ("what_if", {"delay_h": 24}),
                       ("station_forecast", {}), ("station_forecast", {"at": "2025-03-01T03:00:00"}),
                       ("station_what_if", {"sector": "N-NE"}), ("anomalies", {}), ("anomalies", {"source": "station"}),
                       ("facility_history", {}), ("model_card", {}), ("list_cases", {}), ("monthly_report", {}),
                       ("search_knowledge", {"query": "Roll-up"}), ("list_facilities", {})]:
        r = tools.run(eng, name, args)
        check(f"{name} {args or ''}".strip(), r["ok"] and len(tools.to_json(r["llm"])) < 12000)
    for name, args in [("risk_ranking", {}), ("warning_notice_draft", {}), ("inspector_brief", {}),
                       ("analytics_report", {"all_facilities": True}), ("analytics_report", {"facility": "F-0001", "days": 3})]:
        check(f"ETMA {name} {args or ''}".strip(), tools.run(etma, name, args)["ok"])
    r = tools.run(eng, "analytics_report", {"days": 7})
    check("بطاقة التقرير فيها PDF وبيانات الرسم", r["card"]["type"] == "report" and r["card"]["pdf"]["kind"] == "report"
          and r["card"]["data"]["facilities"][0]["sensors"][0]["chart_hourly"])
    check("نسخة النموذج من التقرير بدون بيانات الرسم", "chart_hourly" not in tools.to_json(r["llm"]))
    check("مصدر التقرير: قراءات محاكاة", r["sources"] == ["device_simulated"])
    r = tools.run(eng, "station_forecast", {})
    check("مصدر المحطة: بيانات EPA حقيقية", "epa_real" in r["sources"])
    check("ماذا لو بدون تغيير = خطأ واضح", not tools.run(eng, "what_if", {})["ok"])
    check("جهة رياح غير صحيحة = خطأ واضح", not tools.run(eng, "station_what_if", {"sector": "XX"})["ok"])

    print("الاختصارات بدون ذكاء اصطناعي")
    out = agent.answer(eng, [], "تقرير أسبوعي", {"tool": "analytics_report", "args": {"days": 7}})
    check("اختصار التقرير يرجع بطاقة + نص ثابت", out["offline"] and out["cards"][0]["type"] == "report" and "PDF" in out["reply"])
    out = agent.answer(etma, [], "مسودة", {"tool": "warning_notice_draft", "args": {}})
    check("مسودة الإشعار تذكر اعتماد ETMA دائمًا", "ETMA" in out["reply"])
    out = agent.answer(eng, [], "وش حالة الجهاز؟")
    check("سؤال حر بدون مفتاح = رسالة واضحة", out["offline"] and out["error"] == "no_key")
    out = agent.answer(mgr4, [], "تقرير", {"tool": "analytics_report", "args": {}})
    check("منشأة طلبها قيد المراجعة: رد بدون انهيار", isinstance(out["reply"], str))

    print("حلقة الأدوات (نموذج وهمي)")
    real_chat, config.GROQ_API_KEY = llm.chat, "test"
    os.environ["GROQ_API_KEY"] = "test"
    seen = []

    def fake(messages, tools=None, max_tokens=0):
        seen.append(bool(tools))
        if tools and not any(m["role"] == "tool" for m in messages):
            return {"model": "fake", "usage": {"total_tokens": 10}, "message": {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "root_cause", "arguments": "{}"}}]}}
        return {"model": "fake", "usage": {"total_tokens": 10}, "message": {"role": "assistant", "content": "السبب الأرجح بداية اختراق الكربون."}}
    llm.chat = fake
    try:
        out = agent.answer(eng, [{"role": "user", "content": "مرحبا"}, {"role": "assistant", "content": "هلا"}], "ليش الحالة صفراء؟")
        check("النموذج ينادي أداة ثم يجاوب", out["tools"] == ["root_cause"] and out["cards"][0]["type"] == "causes" and not out["offline"])
        check("الجولة الثانية بدون تعريفات الأدوات (توفير tokens)", seen == [True, False])

        def lazy(messages, tools=None, max_tokens=0):   # answers without calling a tool
            if any(m["role"] == "tool" for m in messages):
                return {"model": "fake", "usage": {}, "message": {"role": "assistant", "content": "حسب التوقع الحقيقي…"}}
            return {"model": "fake", "usage": {}, "message": {"role": "assistant", "content": "احتمال عالي!"}}
        llm.chat = lazy
        out = agent.answer(eng, [], "What does the AI predict at the station?")
        check("جواب بدون أداة على سؤال بيانات: الخادم ينادي الأداة بنفسه", out["tools"] == ["station_forecast"] and out["cards"])

        def limited(messages, tools=None, max_tokens=0):
            raise llm.LLMError("rate_limit", "try again in 30s")
        llm.chat = limited
        out = agent.answer(eng, [], "تقرير", {"tool": "analytics_report", "args": {}})
        check("حد الاستخدام: البطاقة ترجع مع تنبيه", out["cards"] and out["error"] == "rate_limit")
    finally:
        llm.chat, config.GROQ_API_KEY = real_chat, ""
        os.environ["GROQ_API_KEY"] = ""
    check("مهلة الانتظار تنقرأ من رسالة Groq", abs(llm._cooldown_from("Please try again in 1m2.5s.") - 62.5) < 0.01)

    print("مكتبة المراجع")
    res = knowledge.search("ليش البنزين خطير")
    check("البحث بالعربي يلقى مرجع", res["results"] and res["results"][0]["file"].startswith("knowledge/"))
    check("البحث بالإنجليزي يلقى Roll-up", any("Roll-up" in h["text"] for h in knowledge.search("Roll-up toluene")["results"]))
    check("ملفات README ما تدخل البحث", not any("README" in f for f in knowledge.index().files))

    print("ملفات PDF")
    with server.Demo.lock:
        for _ in range(48 * 12):
            server.Demo.step()
    cid = db.q("SELECT id FROM cases ORDER BY id LIMIT 1", one=True)
    check("المحاكاة فتحت بلاغ بعد يومين", cid is not None)
    for kind, c, args in [("report", eng, {"days": 7}), ("report", etma, {"days": 3}), ("notice", etma, {"facility": 1}),
                          ("monthly", eng, {}), ("incident", eng, {"case": cid["id"]})]:
        data, fn = pdf.build(c, kind, args, "ملخص تجريبي فيه Roll-up و 63.8 mg/m³.\nتقدر تحمّله PDF من الزر.")
        check(f"PDF {kind} ({fn})", data[:5] == b"%PDF-" and len(data) > 10000 and fn.endswith(".pdf"))
    check("تشكيل العربي بدون رموز مفقودة", "?" not in pdf.shape("مِسبار: البنزين بعد الجهاز ≥ 20 mg/m³ (أ) لا إله"))

    print("مسارات HTTP")
    _http_checks()

    print("أكثر من منشأة مفعّلة")
    _multi_facility_checks()
    print(f"\nنجحت {ok} فحوصات")


def _multi_facility_checks():
    admin = user("admin@misbar.sa")
    pend = db.q("SELECT id FROM facilities WHERE status='pending' ORDER BY id LIMIT 1", one=True)
    server.api(None, "POST", f"/api/facilities/{pend['id']}/approve", {}, {}, admin)
    etma = ctx("etma@misbar.sa")
    out = agent.answer(etma, [], "تقرير", {"tool": "analytics_report", "args": {"days": 7}})
    card = out["cards"][0] if out["cards"] else {}
    opts = (card.get("data") or {}).get("options") or []
    check("بدون منشأة محددة: أزرار اختيار بدل رسالة داخلية", card.get("type") == "choose" and "list_facilities" not in out["reply"])
    check("الأزرار: كل منشأة + كل المنشآت في ملف واحد", len(opts) == 3 and opts[-1].get("all") and opts[-1]["args"] == {"days": 7, "all_facilities": True}
          and {o["args"].get("facility") for o in opts[:2]} == {1, pend["id"]} and all(o["args"]["days"] == 7 for o in opts))
    r = tools.run(etma, "analytics_report", opts[0]["args"])
    check("زر منشأة واحدة يطلع تقريرها", r["ok"] and len(r["card"]["data"]["facilities"]) == 1)
    out = agent.answer(etma, [], opts[-1]["say"], {"tool": opts[-1]["tool"], "args": opts[-1]["args"]})
    rc = out["cards"][0]
    check("زر كل المنشآت: تقرير واحد فيه المنشأتين وملف PDF واحد", rc["type"] == "report" and len(rc["data"]["facilities"]) == 2
          and rc["pdf"]["args"]["facility"] is None and "كل المنشآت" in out["reply"])
    data, fn = pdf.build(etma, "report", rc["pdf"]["args"], "")
    from pypdf import PdfReader
    import io
    check(f"PDF كل المنشآت ({fn}) بصفحة لكل منشأة", data[:5] == b"%PDF-" and fn.endswith("_all_7d.pdf") and len(PdfReader(io.BytesIO(data)).pages) >= 3)
    m = tools.run(ctx("auditor@misbar.sa"), "facility_status", {})
    check("أدوات أخرى بدون منشأة: أزرار بدون خيار «كل المنشآت»", m["card"]["type"] == "choose" and not any(o.get("all") for o in m["card"]["data"]["options"]))
    check("المهندس ما يتأثر (منشأته معروفة)", tools.run(ctx("engineer@f1.sa"), "analytics_report", {})["ok"])

    real_chat, config.GROQ_API_KEY = llm.chat, "test"
    os.environ["GROQ_API_KEY"] = "test"
    calls = []

    def fake(messages, tools=None, max_tokens=0):
        calls.append(1)
        return {"model": "fake", "usage": {}, "message": {"role": "assistant", "content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "analytics_report", "arguments": "{}"}}]}}
    llm.chat = fake
    try:
        out = agent.answer(etma, [], "سوّ لي تقرير أسبوعي")
        check("سؤال حر بدون منشأة: الأزرار تطلع بدون نداء ثاني للنموذج", len(calls) == 1 and [c["type"] for c in out["cards"]] == ["choose"])
    finally:
        llm.chat, config.GROQ_API_KEY = real_chat, ""
        os.environ["GROQ_API_KEY"] = ""


def _raises(fn):
    try:
        fn()
    except tools.ToolError:
        return True
    return False


class _H:
    """Minimal request-handler stand-in that records what routes.handle sends."""
    def __init__(self):
        self.code, self.json, self.headers, self.body = None, None, {}, b""
        import io
        self.wfile = io.BytesIO()

    def send_json(self, code, obj):
        self.code, self.json = code, obj

    def send_response(self, code):
        self.code = code

    def send_header(self, k, v):
        self.headers[k] = v

    def end_headers(self):
        pass


def _http_checks():
    from misbar_chat import routes
    call = lambda u, method, path, body=None: (lambda h: (routes.handle(h, method, path, {}, body or {}, u, server.api, server.ApiError), h)[1])(_H())
    h = call(None, "POST", "/api/chat", {"message": "هلا"})
    check("بدون تسجيل دخول = 401", h.code == 401)
    e = user("engineer@f1.sa")
    h = call(e, "GET", "/api/chat/status")
    check("حالة المساعد", h.code == 200 and h.json["enabled"] is False and h.json["knowledge_files"])
    h = call(e, "POST", "/api/chat", {"quick": {"tool": "nope"}})
    check("اختصار غير معروف = 400", h.code == 400)
    h = call(e, "POST", "/api/chat", {"message": "", "quick": {"tool": "root_cause", "args": {}, "label": "ليش؟"}})
    check("اختصار عبر HTTP", h.code == 200 and h.json["cards"])
    h = call(e, "POST", "/api/chat/pdf", {"kind": "report", "args": {"days": 7}})
    check("تحميل PDF عبر HTTP", h.code == 200 and h.headers["Content-Type"] == "application/pdf"
          and "attachment" in h.headers["Content-Disposition"] and h.wfile.getvalue()[:5] == b"%PDF-")
    h = call(e, "POST", "/api/chat/pdf", {"kind": "notice", "args": {"facility": 1}})
    check("PDF الإشعار للمهندس = 400", h.code == 400)
    h = call(e, "POST", "/api/chat/pdf", {"kind": "evil"})
    check("نوع PDF غير معروف = 400", h.code == 400)


if __name__ == "__main__":
    main()
