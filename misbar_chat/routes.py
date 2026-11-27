"""HTTP endpoints of the chatbot. server.py hands every /api/chat* request here.

  POST /api/chat         {message, history[], context{hash, station_at}, quick{tool,args}?}
  POST /api/chat/pdf     {kind: report|notice|monthly|incident, args{...}, summary?}  -> application/pdf
  GET  /api/chat/status  is the AI enabled, which model, how many reference files
"""
from __future__ import annotations

import re
import time
import traceback
from urllib.parse import quote

from . import agent, config, knowledge, llm, tools


def _ctx(h, u, api, api_error, context: dict | None) -> tools.Ctx:
    context = context or {}
    hsh = str(context.get("hash") or "")
    fac = re.match(r"#fac-(\d+)$", hsh)
    case = re.match(r"#(?:case|incident)-(\d+)$", hsh)
    at = context.get("station_at")
    at = at if isinstance(at, str) and re.fullmatch(r"2025-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?", at) else None
    return tools.Ctx(api=api, api_error=api_error, h=h, user=u,
                     page_facility=int(fac.group(1)) if fac else None,
                     page_case=int(case.group(1)) if case else None, station_at=at)


def _send_pdf(h, data: bytes, filename: str):
    ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", filename) or "misbar.pdf"
    h.send_response(200)
    h.send_header("Content-Type", "application/pdf")
    h.send_header("Content-Length", str(len(data)))
    h.send_header("Content-Disposition", f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}")
    h.send_header("Cache-Control", "no-store")
    h.end_headers()
    h.wfile.write(data)


def handle(h, method: str, path: str, qs: dict, body: dict, u, api, api_error) -> None:
    if not u:
        return h.send_json(401, {"error": "سجّل الدخول أولًا"})
    try:
        if path == "/api/chat/status" and method == "GET":
            idx = knowledge.index()
            out = {"enabled": config.llm_enabled(), "model": config.CHAT_MODEL, "fallback_model": config.CHAT_FALLBACK_MODEL or None,
                   "knowledge_files": idx.files, "role": u["role"]}
            if u["role"] == "admin":
                out["provider_limits"] = dict(llm.LIMITS)
            return h.send_json(200, out)

        if path == "/api/chat" and method == "POST":
            if not agent.rate_ok(u["id"]):
                return h.send_json(429, {"error": "أسئلة كثيرة في وقت قصير. انتظر دقايق وجرب مرة ثانية."})
            quick = body.get("quick")
            if quick is not None and (not isinstance(quick, dict) or quick.get("tool") not in tools.TOOLS):
                return h.send_json(400, {"error": "اختصار غير معروف"})
            msg = str(body.get("message") or "").strip()
            if not msg and not quick:
                return h.send_json(400, {"error": "اكتب سؤالك"})
            ctx = _ctx(h, u, api, api_error, body.get("context"))
            return h.send_json(200, agent.answer(ctx, body.get("history"), msg or quick.get("label", ""), quick))

        if path == "/api/chat/pdf" and method == "POST":
            from . import pdf
            kind = body.get("kind")
            if kind not in pdf.KINDS:
                return h.send_json(400, {"error": "نوع تقرير غير معروف"})
            ctx = _ctx(h, u, api, api_error, body.get("context"))
            try:
                data, filename = pdf.build(ctx, kind, body.get("args") or {}, str(body.get("summary") or "")[:1800])
            except tools.ToolError as e:
                return h.send_json(400, {"error": str(e)})
            try:
                from misbar_core import db
                db.audit(u["id"], "chat_pdf", f"{kind} {body.get('args')}")
            except Exception:
                pass
            return _send_pdf(h, data, filename)

        return h.send_json(404, {"error": "مسار غير معروف"})
    except api_error as e:
        return h.send_json(e.code, {"error": e.msg})
    except Exception:
        traceback.print_exc()
        return h.send_json(500, {"error": "خطأ داخلي في المساعد"})
