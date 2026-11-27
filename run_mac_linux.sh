#!/usr/bin/env bash
# تشغيل مِسبار على ماك أو لينكس
cd "$(dirname "$0")"
PY=$(command -v python3 || command -v python)
[ -z "$PY" ] && { echo "Python 3.11+ مطلوب"; exit 1; }
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt || echo "تعذر تثبيت بعض المكتبات، النظام يشتغل بالقواعد بدون AI"
( sleep 4; (command -v open >/dev/null && open http://127.0.0.1:8000) || (command -v xdg-open >/dev/null && xdg-open http://127.0.0.1:8000) ) >/dev/null 2>&1 &
exec .venv/bin/python server.py
