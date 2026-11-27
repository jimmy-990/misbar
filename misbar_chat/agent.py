"""The chatbot loop.

answer(ctx, history, question, quick)
  - free text  : model picks tools (up to CHAT_MAX_ROUNDS rounds), then writes the reply
  - quick=...  : a suggestion chip; the tool runs directly (deterministic card), the model only writes
                 a short summary. If the model is unavailable the card still comes back with a fixed text.
"""
from __future__ import annotations

import json
import threading
import time
from collections import defaultdict, deque

from . import config, llm, tools

ROLE_AR = {"admin": "مدير النظام", "etma": "منسق ETMA", "manager": "مدير منشأة", "engineer": "مهندس بيئة", "auditor": "مدقق"}
DRAFT_NOTE = "هذي مسودة تحتاج مراجعة واعتماد ETMA قبل الإرسال، ومِسبار ليس جهة رقابية."

_persona_cache = {"mtime": None, "text": ""}
_rate = defaultdict(deque)
_rate_lock = threading.Lock()


def persona() -> str:
    import os
    p = config.PERSONA_PATH
    m = os.path.getmtime(p)
    if _persona_cache["mtime"] != m:
        with open(p, encoding="utf-8") as f:
            lines = [ln for ln in f.read().splitlines() if not ln.lstrip().startswith(">")]
        _persona_cache.update(mtime=m, text="\n".join(lines).strip())
    return _persona_cache["text"]


def rate_ok(user_id: int) -> bool:
    now = time.time()
    with _rate_lock:
        q = _rate[user_id]
        while q and now - q[0] > 600:
            q.popleft()
        if len(q) >= config.CHAT_RATE_PER_10MIN:
            return False
        q.append(now)
        return True


def _demo_now() -> str | None:
    try:
        from misbar_ai import api as ai   # read-only helper: latest reading time = demo clock
        return ai._now()
    except Exception:
        return None


def system_prompt(ctx: tools.Ctx) -> str:
    u = ctx.user
    lines = [f"- المستخدم: {u.get('name')} ({ROLE_AR.get(u['role'], u['role'])})"]
    if u.get("facility_id"):
        lines.append(f"- منشأة المستخدم: رقم {u['facility_id']} (حساب منشأة: يشوف منشأته بس)")
    else:
        lines.append("- حساب تشغيلي: يشوف كل المنشآت")
    if ctx.page_facility:
        lines.append(f"- الصفحة المفتوحة: منشأة رقم {ctx.page_facility}")
    if ctx.page_case:
        lines.append(f"- الصفحة المفتوحة: بلاغ رقم {ctx.page_case}")
    if ctx.station_at:
        lines.append(f"- شريط الوقت في محطة الرصد على: {ctx.station_at}")
    now = _demo_now()
    if now:
        lines.append(f"- ساعة العرض (آخر قراءة): {now[:16].replace('T', ' ')}")
    if u["role"] not in ("etma", "admin"):
        lines.append("- هذا المستخدم ما يقدر يطلب مسودة الإشعار التحذيري (خاصة بـ ETMA والمدير).")
    return persona() + "\n\n## السياق الحالي\n" + "\n".join(lines)


def _is_english(text: str) -> bool:
    import re
    latin = len(re.findall(r"[A-Za-z]", text or ""))
    arabic = len(re.findall(r"[؀-ۿ]", text or ""))
    return latin > 8 and latin > 2 * arabic


def reminder(question: str) -> dict:
    """Short rules repeated right after the question (models follow the most recent instruction best)."""
    lang = "Answer in English." if _is_english(question) else "جاوب بالعربي."
    return {"role": "system", "content": lang + " تذكير: أرقام وأحكام من الأدوات فقط، بدون مجاميع جديدة. "
            "«وش نسوي؟» و«الخطوة الجاية» = نصوص التوصيات (text_ar) كما هي، أو أزرار المنصة (تأكيد الاستلام، بدء تبديل الكربون) فقط؛ "
            "لا تقترح أي إجراء تشغيلي من عندك. البلاغ ينفتح تلقائيًا بالأحمر. لمحطة الرصد اعتمد summary_ar. "
            "لا تذكر PDF إلا إذا الأداة رجعت تقرير أو مسودة. لا تكتب أسماء الحقول الإنجليزية مثل no_data. مختصر."}


_FIELD_AR = {"no_data": "ما فيه قراءة", "spike_now": "البنزين مرتفع الحين", "recent_spike": "ارتفاع قريب", "quiet": "هادئ",
             "benzene_now_ppb": "البنزين الحين", "benzene_now": "البنزين الحين", "forecast_6h_ppb": "توقع 6 ساعات",
             "early_breakthrough": "بداية الاختراق", "breakthrough": "وصل حد التبديل", "inconclusive": "غير حاسم",
             "hours_left": "الساعات المتبقية", "ratio_now": "نسبة الاختراق", "status_ar": "الحالة", "reason_ar": "السبب",
             "missing": "بيانات ناقصة", "drift": "ارتفاع تدريجي", "spike": "قفزة مفاجئة", "stuck": "قراءة متجمدة"}


def _arabize_fields(reply: str) -> str:
    """Arabic replies must not show internal field names (no_data, benzene_now…)."""
    import re
    if _is_english(reply):
        return reply
    pat = re.compile(r"[«\"“'`]?\b(" + "|".join(sorted(map(re.escape, _FIELD_AR), key=len, reverse=True)) + r")\b[»\"”'`]?")
    return pat.sub(lambda m: _FIELD_AR[m.group(1)], reply)


def _drop_pdf_lines(reply: str) -> str:
    import re
    lines = [ln for ln in reply.splitlines() if not re.search(r"PDF|تحميل", ln)]
    return "\n".join(lines).strip()


def _history(history) -> list[dict]:
    out = []
    for m in (history or [])[-config.CHAT_MAX_HISTORY:]:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        c = str(m.get("content") or "").strip()[:2000]
        if c:
            out.append({"role": m["role"], "content": c})
    return out


# Safety net: if the model answers a clearly data-type question WITHOUT calling any tool, the server runs the
# matching tool itself and asks again, so answers about status / forecasts / reports are always grounded.
_INTENTS = [
    ("search_knowledge", r"خطير|خطر البنزين|صح[ةه]|health|سرطان|cancer|IARC|NIOSH|KAUST|كاوست|الحساس|sensor|Roll-?up|PCO|Method 25A|RCER|"
                         r"الفريق|فريق|team|تكلف|cost|مرجع|reference|ورق[ةه]|paper"),
    ("monthly_report", r"شهري|monthly"),
    ("incident_report", r"حادث|incident"),
    ("warning_notice_draft", r"إشعار|اشعار|notice"),
    ("analytics_report", r"تقرير|report"),
    ("station_forecast", r"محط|station|forecast|predict|يتوقع|توقع"),
    ("model_card", r"دق[ةه]|accura|ROC|اختبرت|tested"),
    ("risk_ranking", r"نفتش|أولوي|اولوي|أخطر|اخطر|درجة الخطر|priorit|riskiest"),
    ("anomalies", r"غريب|غير طبيعي|anomal|unusual"),
    ("list_cases", r"البلاغات|بلاغات|cases"),
    ("root_cause", r"ليش|لماذا|السبب|سبب|why|cause"),
    ("facility_status", r"حال[ةه]|الوضع|status|state"),
]


def _intent(question: str, role: str) -> str | None:
    import re
    for name, pat in _INTENTS:
        if re.search(pat, question, re.I) and tools.allowed(name, role):
            return name
    return None


def _choice(r: dict) -> bool:
    return not r["ok"] and bool(r.get("card")) and r["card"]["type"] == "choose"


def _offline_text(cards: list[dict]) -> str:
    if not cards:
        return "هذي النتيجة من بيانات مِسبار."
    c = cards[-1]
    t, d = c["type"], c.get("data") or {}
    if t == "report":
        facs = d.get("facilities", [])
        names = "، ".join(f["facility"]["name"] for f in facs)
        if len(facs) > 1:
            return (f"هذا التقرير التحليلي لآخر {d.get('days')} أيام لكل المنشآت المفعّلة ({len(facs)}): {names}. "
                    "تقدر تحمّله ملف PDF واحد من الزر تحت البطاقة.")
        return f"هذا التقرير التحليلي لآخر {d.get('days')} أيام ({names}). تقدر تحمّله PDF من الزر تحت البطاقة."
    if t == "notice":
        if not d.get("needed"):
            return d.get("note_ar") or "ما فيه مخالفة أو إنذار حاليًا يستدعي إشعار."
        return f"جهزت مسودة إشعار تحذيري لـ{d['facility']['name']} ({d.get('severity_ar')}). {DRAFT_NOTE} تقدر تحمّلها PDF."
    if t == "monthly":
        return f"هذا التقرير الشهري لـ{d['facility']['name']} لشهر {d.get('month')}. تقدر تحمّله PDF."
    if t == "incident":
        return f"هذا تقرير الحادثة للبلاغ {d.get('code')}. تقدر تحمّله PDF أو تفتحه في المنصة."
    if t == "causes":
        s = (d.get("sensors") or [{}])[0]
        c0 = (s.get("causes") or [{}])[0]
        return f"السبب الأرجح لـ{s.get('sensor', 'الجهاز')}: {c0.get('title_ar', '—')}. التفاصيل والأدلة والتوصيات في البطاقة."
    if t == "ranking":
        return "هذا ترتيب درجة الخطر. " + (d.get("method_ar") or "")
    if t == "forecast":
        return "هذا توقع الذكاء الاصطناعي على بيانات EPA الحقيقية لساعة المحطة المحددة."
    if t == "whatif":
        return "هذا تقدير «ماذا لو» بنفس معادلات المحرك (تقدير، مو قياس). الافتراضات في البطاقة."
    return "هذي النتيجة من بيانات مِسبار."


def _finish(reply: str, cards: list[dict], sources: list, model, offline: bool, used: list, error=None) -> dict:
    if not offline and not any(c.get("pdf") for c in cards):
        reply = _drop_pdf_lines(reply) or reply      # never point at a PDF button that is not there
    reply = _arabize_fields(reply)
    if any(c["type"] == "notice" and (c.get("data") or {}).get("needed") for c in cards) and "ETMA" not in reply:
        reply = (reply + "\n\n" + DRAFT_NOTE).strip()
    seen, uniq = set(), []
    for c in reversed(cards):                       # keep the latest card of each kind
        key = (c["type"], json.dumps(c.get("pdf"), sort_keys=True, default=str))
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    return {"reply": reply, "cards": list(reversed(uniq)), "sources": sorted(set(sources)), "model": model,
            "offline": offline, "tools": used, "error": error}


def answer(ctx: tools.Ctx, history, question: str, quick: dict | None = None) -> dict:
    t0 = time.time()
    question = (question or "").strip()[:2000]
    cards, sources, used = [], [], []
    msgs = [{"role": "system", "content": system_prompt(ctx)}] + _history(history) + [
        {"role": "user", "content": question}, reminder(question)]

    def exec_tool(name, args):
        used.append(name)
        r = tools.run(ctx, name, args)
        if r["card"]:
            cards.append(r["card"])
        sources.extend(r["sources"])
        return r

    model, usage_total = None, 0
    try:
        if quick:
            name, args = quick.get("tool"), quick.get("args") or {}
            r = exec_tool(name, args)
            if not r["ok"]:
                return _finish(r["llm"]["error"], cards, sources, None, False, used)
            if not config.llm_enabled():
                return _finish(_offline_text(cards), cards, sources, None, True, used)
            call_id = "quick_1"
            msgs.append({"role": "assistant", "content": None, "tool_calls": [
                {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]})
            msgs.append({"role": "tool", "tool_call_id": call_id, "content": tools.to_json(r["llm"])})
            out = llm.chat(msgs, tools=None, max_tokens=700)
            model, usage_total = out["model"], out["usage"].get("total_tokens", 0)
            reply = (out["message"].get("content") or "").strip() or _offline_text(cards)
            return _finish(reply, cards, sources, model, False, used)

        if not config.llm_enabled():
            return _finish(llm.LLMError("no_key").message_ar + " تقدر تستخدم الاختصارات تحت.", [], [], None, True, used, "no_key")

        schemas = tools.schemas(ctx.user["role"])
        # Token budget: tool definitions are sent only while the model still needs to pick a tool.
        # Round 0 always; a further round only after a pure lookup (list_facilities / list_cases / search),
        # so a typical question costs 2 calls and the second one carries no tool definitions.
        allow_tools = True
        for rnd in range(config.CHAT_MAX_ROUNDS + 1):
            last_round = rnd == config.CHAT_MAX_ROUNDS
            out = llm.chat(msgs, tools=schemas if (allow_tools and not last_round) else None)
            model = out["model"]
            usage_total += out["usage"].get("total_tokens", 0)
            m = out["message"]
            calls = m.get("tool_calls") or []
            if not calls and not used:
                forced = _intent(question, ctx.user["role"])
                if forced:
                    fargs = {"query": question} if forced == "search_knowledge" else {}
                    r = exec_tool(forced, fargs)
                    if _choice(r):
                        return _finish(r["llm"]["error"], cards, sources, model, False, used)
                    if r["ok"]:
                        cid = "auto_1"
                        msgs.append({"role": "assistant", "content": None, "tool_calls": [
                            {"id": cid, "type": "function", "function": {"name": forced, "arguments": json.dumps(fargs, ensure_ascii=False)}}]})
                        msgs.append({"role": "tool", "tool_call_id": cid, "content": tools.to_json(r["llm"])})
                        allow_tools = False
                        continue
            if not calls:
                reply = (m.get("content") or "").strip()
                if not reply:
                    reply = _offline_text(cards) if cards else "ما قدرت أكوّن جواب. جرّب تعيد صياغة السؤال."
                return _finish(reply, cards, sources, model, False, used)
            msgs.append({"role": "assistant", "content": m.get("content"), "tool_calls": calls[:4]})
            allow_tools = all(c.get("function", {}).get("name") in ("list_facilities", "list_cases") for c in calls[:4])
            pick = None
            for c in calls[:4]:
                fn = c.get("function", {})
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                r = exec_tool(fn.get("name"), args if isinstance(args, dict) else {})
                msgs.append({"role": "tool", "tool_call_id": c.get("id"), "content": tools.to_json(r["llm"])})
                if _choice(r):
                    pick = r["llm"]["error"]
            if pick:      # the user has to pick a facility: show the buttons now, no further model call
                return _finish(pick, [c for c in cards if c["type"] == "choose"][-1:], sources, model, False, used)
        return _finish(_offline_text(cards), cards, sources, model, False, used)
    except llm.LLMError as e:
        if config.CHAT_LOG:
            print(f"[chat] provider error {e.kind}: {e.detail[:300]}", flush=True)
        text = e.message_ar
        if cards:
            text = _offline_text(cards) + "\n\n(" + e.message_ar + ")"
        return _finish(text, cards, sources, model, True, used, e.kind)
    finally:
        if config.CHAT_LOG:
            print(f"[chat] {ctx.user['role']} | {question[:60]!r} | tools={used} | model={model} | tokens={usage_total} | "
                  f"{(time.time() - t0) * 1000:.0f}ms", flush=True)
