"""MISBAR server: JSON API + web interface (Python standard library + optional AI).

Run:  python server.py   then open http://127.0.0.1:8000
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import secrets
import sys
import threading
import time
from datetime import datetime, timedelta
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from misbar_core import core, db  # noqa: E402
from misbar_core.sim_live import LiveBed  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
PORT = int(os.environ.get("MISBAR_PORT") or os.environ.get("PORT") or "8000")   # PORT: set by hosting platforms (Render)
HOST = os.environ.get("MISBAR_HOST", "127.0.0.1")                                 # 0.0.0.0 when deployed
SESSION_H = 12

CITIES = ["الدمام", "الخبر", "الظهران", "القطيف", "الجبيل", "الأحساء", "رأس تنورة", "بقيق", "حفر الباطن", "أخرى"]
FTYPES = ["مستودع وقود", "محطة تعبئة صهاريج", "مصنع بتروكيماويات", "مصفاة", "مصنع دهانات", "مطبعة", "معالجة مياه صناعية", "أخرى"]
REGULATORS = ["المركز الوطني للرقابة على الالتزام البيئي", "الهيئة الملكية للجبيل وينبع", "الجهاز البيئي في أرامكو"]
UTYPES = {"carbon": "حاوية كربون نشط", "vru": "وحدة استرجاع أبخرة بالكربون", "pco": "جهاز PCO", "other": "أخرى"}


class ApiError(Exception):
    def __init__(self, code, msg):
        self.code, self.msg = code, msg


# ---------------- auth helpers ----------------
def user_from(handler):
    c = cookies.SimpleCookie(handler.headers.get("Cookie", ""))
    tok = c.get("msb") and c["msb"].value
    if not tok:
        return None
    s = db.q("SELECT * FROM sessions WHERE token_hash=?", (db.sha(tok),), one=True)
    if not s or s["expires"] < db.now_iso():
        return None
    u = db.q("SELECT id,email,name,phone,role,facility_id,active FROM users WHERE id=?", (s["user_id"],), one=True)
    return u if u and u["active"] else None


def need(u, *roles):
    if not u:
        raise ApiError(401, "سجّل الدخول أولًا")
    if roles and u["role"] not in roles:
        raise ApiError(403, "ما عندك صلاحية لهالعملية")


def can_see_facility(u, fid):
    need(u)
    if u["role"] in ("admin", "etma", "auditor"):
        return True
    if u["facility_id"] != int(fid):
        raise ApiError(403, "هذي المنشأة مو تابعة لحسابك")
    return True


def req(d, *keys):
    for k in keys:
        v = d.get(k)
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ApiError(400, f"الحقل مطلوب: {k}")


EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------- demo simulator ----------------
class Demo:
    lock = threading.Lock()
    bed = None
    thread = None
    running = False
    speed = 5.0
    sensor_code = "MSB-001"

    @classmethod
    def ensure_bed(cls):
        """Create the simulated bed; after a restart, replay it up to the last stored reading."""
        if cls.bed is None:
            bed = LiveBed()
            s = db.q("SELECT id FROM sensors WHERE code=?", (cls.sensor_code,), one=True)
            last = s and db.q("SELECT ts FROM readings WHERE sensor_id=? ORDER BY id DESC LIMIT 1", (s["id"],), one=True)
            if last:
                step = lambda ts: int((datetime.fromisoformat(ts) - bed.t0).total_seconds() // 300) + 1
                target = step(last["ts"])
                ends = sorted(step(m["end_ts"]) for m in db.q(
                    "SELECT end_ts FROM maintenance WHERE sensor_id=? AND end_ts IS NOT NULL", (s["id"],)))
                for k in range(target):
                    while ends and ends[0] <= k:
                        bed.replace_carbon(); ends.pop(0)
                    bed.step()
                while ends:
                    bed.replace_carbon(); ends.pop(0)
            cls.bed = bed
        return cls.bed

    @classmethod
    def step(cls):
        s = db.q("SELECT * FROM sensors WHERE code=?", (cls.sensor_code,), one=True)
        if not s:
            return
        rec = cls.ensure_bed().step()
        core.ingest(s, rec)

    @classmethod
    def loop(cls):
        while cls.running:
            t = time.time()
            with cls.lock:
                cls.step()
            time.sleep(max(0.0, 1.0 / cls.speed - (time.time() - t)))

    @classmethod
    def start(cls, speed):
        cls.speed = max(0.5, min(50.0, float(speed)))
        if not cls.running:
            cls.running = True
            cls.thread = threading.Thread(target=cls.loop, daemon=True)
            cls.thread.start()

    @classmethod
    def stop(cls):
        cls.running = False


# ---------------- seed ----------------
def seed():
    if db.q("SELECT id FROM users LIMIT 1", one=True):
        return
    print("أول تشغيل: تجهيز البيانات التجريبية ...")
    now = db.now_iso()

    def mkuser(email, name, role, pw, fid=None, phone=""):
        h, s = db.hash_pw(pw)
        return db.x("INSERT INTO users(email,name,phone,role,facility_id,pw_hash,salt,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (email, name, phone, role, fid, h, s, now))
    mkuser("admin@misbar.sa", "مدير نظام مِسبار", "admin", "Misbar@2026")
    mkuser("etma@misbar.sa", "منسق برنامج ETMA", "etma", "Etma@2026")
    mkuser("auditor@misbar.sa", "مدقق", "auditor", "Audit@2026")
    fid = db.x("INSERT INTO facilities(code,name,cr_number,env_license,city,ftype,regulator,address,lat,lon,status,agreement_at,created_at,approved_at) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("F-0001", "مستودع وقود (أ) — منشأة تجريبية", "2050000001", "ENV-DEMO-0001", "الدمام", "مستودع وقود",
                REGULATORS[0], "المنطقة الصناعية (عنوان تجريبي)", 26.39, 50.10, "active", now, now, now))
    mkuser("manager@f1.sa", "مدير المنشأة (أ)", "manager", "Manager@2026", fid, "0500000001")
    mkuser("engineer@f1.sa", "مهندسة البيئة (أ)", "engineer", "Engineer@2026", fid, "0500000002")
    db.x("INSERT INTO contacts(facility_id,name,role,phone,email,on_call) VALUES(?,?,?,?,?,?)",
         (fid, "مهندسة البيئة (أ)", "مهندس البيئة", "0500000002", "engineer@f1.sa", 0))
    db.x("INSERT INTO contacts(facility_id,name,role,phone,email,on_call) VALUES(?,?,?,?,?,?)",
         (fid, "مناوب الوردية", "مناوب", "0500000003", "oncall@f1.sa", 1))
    db.x("INSERT INTO contacts(facility_id,name,role,phone,email,on_call) VALUES(?,?,?,?,?,?)",
         (fid, "مسؤول السلامة", "السلامة", "0500000004", "hse@f1.sa", 1))
    uid = db.x("INSERT INTO units(facility_id,code,name,utype,carbon_lb,change_days,last_change) VALUES(?,?,?,?,?,?,?)",
               (fid, "U-1", "فلتر كربون فتحات الخزانات والتعبئة", "carbon", 5000, 30, "2026-01-04T00:00:00"))
    key = "msb_" + secrets.token_urlsafe(24)
    sid = db.x("INSERT INTO sensors(code,facility_id,unit_id,key_hash,key_last4,dilution,created_at) VALUES(?,?,?,?,?,?,?)",
               ("MSB-001", fid, uid, db.sha(key), key[-4:], 200, now))
    db.x("INSERT INTO sensor_state(sensor_id,last_change) VALUES(?,?)", (sid, "2026-01-04T00:00:00"))
    # a pending registration for the approval demo
    pid = db.x("INSERT INTO facilities(name,cr_number,env_license,city,ftype,regulator,address,status,agreement_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
               ("مصنع دهانات (د) — طلب تجريبي", "2050000002", "ENV-DEMO-0002", "الدمام", "مصنع دهانات", REGULATORS[0],
                "المدينة الصناعية الثانية (عنوان تجريبي)", "pending", now, now))
    mkuser("manager@f4.sa", "مدير مصنع الدهانات (د)", "manager", "Manager@2026", pid, "0500000010")
    ddir = os.path.dirname(os.path.abspath(db.DB_PATH))
    os.makedirs(ddir, exist_ok=True)
    with open(os.path.join(ddir, "demo_credentials.txt"), "w", encoding="utf-8") as f:
        f.write("حسابات تجريبية (غيّروها قبل أي استخدام حقيقي)\n"
                "admin@misbar.sa / Misbar@2026\netma@misbar.sa / Etma@2026\nauditor@misbar.sa / Audit@2026\n"
                "manager@f1.sa / Manager@2026\nengineer@f1.sa / Engineer@2026\nmanager@f4.sa / Manager@2026 (طلب قيد المراجعة)\n"
                f"\nمفتاح جهاز MSB-001 (للمحاكي الخارجي simulator.py):\n{key}\n")
    # preload ~18.5 days of history through the real ingest path
    s = db.q("SELECT * FROM sensors WHERE id=?", (sid,), one=True)
    bed = Demo.ensure_bed()
    n = int(18.5 * 288)
    for k in range(n):
        core.ingest(s, bed.step())
        if k % 576 == 0:
            print(f"  تجهيز السجل: يوم {k // 288} من 18")
    print("جاهز.")


# ---------------- API ----------------
def row_status(sensor_id):
    st = db.q("SELECT * FROM sensor_state WHERE sensor_id=?", (sensor_id,), one=True) or {}
    last = db.q("SELECT * FROM readings WHERE sensor_id=? ORDER BY id DESC LIMIT 1", (sensor_id,), one=True)
    return st, last


def facility_summary(f):
    sensors = db.q("SELECT * FROM sensors WHERE facility_id=?", (f["id"],))
    worst = "none"
    order = ["none", "green", "maintenance", "inconclusive", "yellow", "red", "purple"]
    out = []
    for s in sensors:
        st, last = row_status(s["id"])
        stt = st.get("last_status", "none") if st else "none"
        if order.index(stt) > order.index(worst):
            worst = stt
        out.append({"code": s["code"], "id": s["id"], "status": stt, "ai_p": st.get("ai_p"), "ai_rul": st.get("ai_rul"),
                    "benz_rem24": last and last["benz_rem24"], "last_seen": s["last_seen"]})
    opencases = db.q("SELECT COUNT(*) n FROM cases WHERE facility_id=? AND status!='closed'", (f["id"],), one=True)["n"]
    return {**f, "worst": worst, "sensors": out, "open_cases": opencases}


def api(h, method, path, qs, body, u):
    seg = [p for p in path.split("/") if p][1:]  # drop 'api'
    # ---------- public ----------
    if seg == ["meta"]:
        return {"cities": CITIES, "ftypes": FTYPES, "regulators": REGULATORS, "utypes": UTYPES,
                "levels": core.LEVEL_AR, "demo": True}
    if seg == ["login"] and method == "POST":
        req(body, "email", "password")
        usr = db.q("SELECT * FROM users WHERE email=?", (body["email"].strip().lower(),), one=True)
        if not usr or not db.check_pw(body["password"], usr["pw_hash"], usr["salt"]) or not usr["active"]:
            time.sleep(0.4)
            raise ApiError(401, "البريد أو كلمة المرور غير صحيحة")
        tok = secrets.token_urlsafe(32)
        exp = (datetime.now() + timedelta(hours=SESSION_H)).astimezone().isoformat(timespec="seconds")
        db.x("INSERT INTO sessions(token_hash,user_id,expires) VALUES(?,?,?)", (db.sha(tok), usr["id"], exp))
        db.audit(usr["id"], "login")
        h.set_cookie = f"msb={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_H * 3600}"
        return {"ok": True}
    if seg == ["logout"] and method == "POST":
        c = cookies.SimpleCookie(h.headers.get("Cookie", ""))
        if c.get("msb"):
            db.x("DELETE FROM sessions WHERE token_hash=?", (db.sha(c["msb"].value),))
        h.set_cookie = "msb=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
        return {"ok": True}
    if seg == ["register"] and method == "POST":
        req(body, "name", "cr_number", "city", "ftype", "regulator", "mgr_name", "mgr_email", "mgr_phone", "password")
        if not body.get("agree"):
            raise ApiError(400, "لازم توافق على اتفاق مشاركة البيانات وشروط البرنامج")
        if not re.fullmatch(r"\d{10}", body["cr_number"].strip()):
            raise ApiError(400, "رقم السجل التجاري لازم يكون 10 أرقام")
        if not EMAIL.match(body["mgr_email"].strip()):
            raise ApiError(400, "البريد غير صحيح")
        if len(body["password"]) < 8:
            raise ApiError(400, "كلمة المرور 8 خانات على الأقل")
        if db.q("SELECT id FROM users WHERE email=?", (body["mgr_email"].strip().lower(),), one=True):
            raise ApiError(400, "البريد مسجل من قبل")
        if db.q("SELECT id FROM facilities WHERE cr_number=?", (body["cr_number"].strip(),), one=True):
            raise ApiError(400, "منشأة بنفس السجل التجاري مسجلة من قبل")
        now = db.now_iso()
        fid = db.x("INSERT INTO facilities(name,cr_number,env_license,city,ftype,regulator,address,lat,lon,status,agreement_at,created_at) "
                   "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   (body["name"].strip(), body["cr_number"].strip(), body.get("env_license", "").strip(), body["city"], body["ftype"],
                    body["regulator"], body.get("address", "").strip(), body.get("lat") or None, body.get("lon") or None, "pending", now, now))
        hsh, salt = db.hash_pw(body["password"])
        uid = db.x("INSERT INTO users(email,name,phone,role,facility_id,pw_hash,salt,created_at) VALUES(?,?,?,?,?,?,?,?)",
                   (body["mgr_email"].strip().lower(), body["mgr_name"].strip(), body["mgr_phone"].strip(), "manager", fid, hsh, salt, now))
        db.x("INSERT INTO contacts(facility_id,name,role,phone,email,on_call) VALUES(?,?,?,?,?,?)",
             (fid, body["mgr_name"].strip(), "مدير المنشأة", body["mgr_phone"].strip(), body["mgr_email"].strip().lower(), 1))
        core.notify(fid, "etma", "info", f"طلب انضمام جديد: {body['name'].strip()} ({body['city']}). يحتاج مراجعة.")
        db.audit(uid, "register_facility", str(fid))
        return {"ok": True, "facility_id": fid}
    if seg == ["ingest"] and method == "POST":
        key = h.headers.get("X-Device-Key", "")
        s = db.q("SELECT * FROM sensors WHERE key_hash=?", (db.sha(key),), one=True) if key else None
        if not s or s["status"] != "active":
            raise ApiError(401, "مفتاح الجهاز غير صالح")
        f = db.q("SELECT status FROM facilities WHERE id=?", (s["facility_id"],), one=True)
        if f["status"] != "active":
            raise ApiError(403, "المنشأة غير مفعلة")
        recs = body.get("records") or [body]
        out = []
        for r in recs[:2000]:
            req(r, "ts", "b0", "b1", "t0", "t1")
            out.append(core.ingest(s, r))
        return {"ok": True, "results": out[-1:] if len(out) > 1 else out}

    need(u)
    # ---------- me / notifications ----------
    if seg == ["me"]:
        fac = db.q("SELECT id,code,name,status,reject_reason FROM facilities WHERE id=?", (u["facility_id"],), one=True) if u["facility_id"] else None
        return {"user": u, "facility": fac}
    if seg == ["notifications"]:
        if u["role"] in ("admin", "etma", "auditor"):
            rows = db.q("SELECT n.*, f.name fname FROM notifications n LEFT JOIN facilities f ON f.id=n.facility_id "
                        "WHERE audience IN ('etma') ORDER BY n.id DESC LIMIT 60")
        else:
            aud = ("facility", "manager") if u["role"] == "manager" else ("facility",)
            rows = db.q(f"SELECT * FROM notifications WHERE facility_id=? AND audience IN ({','.join('?' * len(aud))}) ORDER BY id DESC LIMIT 60",
                        (u["facility_id"], *aud))
        mark = f",{u['id']},"
        for r in rows:
            r["read"] = mark in ("," + (r["read_by"] or "") + ",")
        return rows
    if seg == ["notifications", "read"] and method == "POST":
        for nid in body.get("ids", [])[:200]:
            db.x("UPDATE notifications SET read_by=COALESCE(read_by,'')||? WHERE id=?", (f",{u['id']}", int(nid)))
        return {"ok": True}

    # ---------- facilities ----------
    if seg == ["facilities"] and method == "GET":
        if u["role"] in ("admin", "etma", "auditor"):
            fs = db.q("SELECT * FROM facilities ORDER BY status='pending' DESC, id")
        else:
            fs = db.q("SELECT * FROM facilities WHERE id=?", (u["facility_id"],))
        return [facility_summary(f) for f in fs]
    if len(seg) >= 2 and seg[0] == "facilities":
        fid = int(seg[1])
        can_see_facility(u, fid)
        f = db.q("SELECT * FROM facilities WHERE id=?", (fid,), one=True)
        if not f:
            raise ApiError(404, "المنشأة غير موجودة")
        if len(seg) == 2 and method == "GET":
            out = facility_summary(f)
            out["units"] = db.q("SELECT * FROM units WHERE facility_id=?", (fid,))
            out["sensor_rows"] = db.q("SELECT id,code,unit_id,key_last4,dilution,status,last_seen,created_at FROM sensors WHERE facility_id=?", (fid,))
            out["contacts"] = db.q("SELECT * FROM contacts WHERE facility_id=?", (fid,))
            out["users"] = db.q("SELECT id,email,name,phone,role,active FROM users WHERE facility_id=?", (fid,))
            return out
        if len(seg) == 2 and method == "PUT":
            need(u, "manager", "admin")
            allowed = ["name", "env_license", "city", "ftype", "regulator", "address", "lat", "lon"]
            for k in allowed:
                if k in body:
                    db.x(f"UPDATE facilities SET {k}=? WHERE id=?", (body[k], fid))
            db.audit(u["id"], "edit_facility", str(fid))
            return {"ok": True}
        if seg[2:] == ["approve"] and method == "POST":
            need(u, "etma", "admin")
            n = (db.q("SELECT COUNT(*) n FROM facilities WHERE code IS NOT NULL", one=True)["n"] or 0) + 1
            code = f"F-{n:04d}"
            db.x("UPDATE facilities SET status='active', code=?, approved_by=?, approved_at=? WHERE id=?", (code, u["id"], db.now_iso(), fid))
            core.notify(fid, "facility", "green", f"تم قبول المنشأة في برنامج مِسبار. رقم المنشأة: {code}. الخطوة الجاية: جدولة مسح الموقع والتركيب.")
            db.audit(u["id"], "approve_facility", code)
            return {"ok": True, "code": code}
        if seg[2:] == ["reject"] and method == "POST":
            need(u, "etma", "admin")
            db.x("UPDATE facilities SET status='rejected', reject_reason=? WHERE id=?", (body.get("reason", ""), fid))
            core.notify(fid, "facility", "info", f"تعذر قبول الطلب: {body.get('reason', '')}")
            db.audit(u["id"], "reject_facility", str(fid))
            return {"ok": True}
        if seg[2:] == ["contacts"] and method == "POST":
            need(u, "manager", "admin")
            req(body, "name", "phone")
            db.x("INSERT INTO contacts(facility_id,name,role,phone,email,on_call) VALUES(?,?,?,?,?,?)",
                 (fid, body["name"], body.get("role", ""), body["phone"], body.get("email", ""), 1 if body.get("on_call") else 0))
            return {"ok": True}
        if seg[2:] == ["units"] and method == "POST":
            need(u, "manager", "admin")
            req(body, "name", "utype")
            n = (db.q("SELECT COUNT(*) n FROM units WHERE facility_id=?", (fid,), one=True)["n"] or 0) + 1
            db.x("INSERT INTO units(facility_id,code,name,utype,carbon_lb,change_days,last_change) VALUES(?,?,?,?,?,?,?)",
                 (fid, f"U-{n}", body["name"], body["utype"], body.get("carbon_lb") or None, body.get("change_days") or None, body.get("last_change") or None))
            return {"ok": True}
        if seg[2:] == ["sensors"] and method == "POST":
            need(u, "admin", "etma")
            if f["status"] != "active":
                raise ApiError(400, "لازم المنشأة تكون مفعلة")
            n = (db.q("SELECT COUNT(*) n FROM sensors", one=True)["n"] or 0) + 1
            code = f"MSB-{n:03d}"
            key = "msb_" + secrets.token_urlsafe(24)
            sid = db.x("INSERT INTO sensors(code,facility_id,unit_id,key_hash,key_last4,dilution,created_at) VALUES(?,?,?,?,?,?,?)",
                       (code, fid, body.get("unit_id") or None, db.sha(key), key[-4:], float(body.get("dilution") or 200), db.now_iso()))
            db.x("INSERT INTO sensor_state(sensor_id,last_change) VALUES(?,?)", (sid, db.now_iso()))
            db.audit(u["id"], "add_sensor", code)
            return {"ok": True, "code": code, "api_key": key}
        if seg[2:] == ["users"] and method == "POST":
            need(u, "manager", "admin")
            req(body, "email", "name", "password")
            if body.get("role", "engineer") not in ("engineer", "manager"):
                raise ApiError(400, "الدور غير مسموح")
            if db.q("SELECT id FROM users WHERE email=?", (body["email"].strip().lower(),), one=True):
                raise ApiError(400, "البريد مسجل من قبل")
            hsh, salt = db.hash_pw(body["password"])
            db.x("INSERT INTO users(email,name,phone,role,facility_id,pw_hash,salt,created_at) VALUES(?,?,?,?,?,?,?,?)",
                 (body["email"].strip().lower(), body["name"], body.get("phone", ""), body.get("role", "engineer"), fid, hsh, salt, db.now_iso()))
            db.audit(u["id"], "add_user", body["email"])
            return {"ok": True}
    if len(seg) == 2 and seg[0] == "contacts" and method == "DELETE":
        c = db.q("SELECT * FROM contacts WHERE id=?", (int(seg[1]),), one=True)
        if c:
            can_see_facility(u, c["facility_id"]); need(u, "manager", "admin")
            db.x("DELETE FROM contacts WHERE id=?", (c["id"],))
        return {"ok": True}

    # ---------- sensors ----------
    if len(seg) >= 2 and seg[0] == "sensors":
        s = db.q("SELECT * FROM sensors WHERE id=?", (int(seg[1]),), one=True)
        if not s:
            raise ApiError(404, "الجهاز غير موجود")
        can_see_facility(u, s["facility_id"])
        if seg[2:] == ["series"]:
            hours = min(int(qs.get("hours", ["72"])[0]), 24 * 30)
            st, last = row_status(s["id"])
            rows = db.q("SELECT ts,b0,b1,t0,t1,status,qc_reason,dB,tol_removal,ci,benz_rem24,run,ai_p,ai_rul,zero_p1,z,voc_mg,over_permit FROM readings "
                        "WHERE sensor_id=? ORDER BY id DESC LIMIT ?", (s["id"], hours * 12))[::-1]
            order = {"inconclusive": 0, "maintenance": 0, "green": 1, "yellow": 2, "red": 3, "purple": 4}
            hourly = []
            for i in range(0, len(rows), 12):
                ch = rows[i:i + 12]
                ok = [r for r in ch if r["qc_reason"] == "ok"] or ch
                hourly.append({"t": ch[0]["ts"][:16], "b0": round(sum(r["b0"] for r in ok) / len(ok), 1),
                               "b1": round(sum(r["b1"] for r in ok) / len(ok), 1),
                               "status": max((r["status"] for r in ch), key=lambda z: order.get(z, 0))})
            unit = db.q("SELECT * FROM units WHERE id=?", (s["unit_id"],), one=True) if s["unit_id"] else None
            m = db.q("SELECT * FROM maintenance WHERE sensor_id=? ORDER BY id DESC LIMIT 5", (s["id"],))
            lh = db.q("SELECT * FROM hours WHERE sensor_id=? ORDER BY id DESC LIMIT 4", (s["id"],))
            for k in ("yn", "anomalies"):
                st[k] = json.loads(st[k]) if st.get(k) else None
            S = core.SETTINGS
            return {"sensor": {k: s[k] for k in ("id", "code", "dilution", "last_seen", "facility_id")}, "unit": unit,
                    "state": st, "last": last, "hourly": hourly, "maintenance": m, "last_hours": lh,
                    "flag_ar": core.FLAG_AR, "hint_ar": core.HINT_AR,
                    "thresholds": {"z": S.z_added, "removal_warn": S.re_benzene_warn, "permit_voc_mg_m3": S.permit_voc_mg_m3,
                                   "red_hours": S.red_hours_needed, "yellow_hours": S.yellow_hours_needed,
                                   "yn_yellow_h": core.YELLOW_YN_H, "yn_target": core.YN_TARGET}}
        if seg[2:] == ["maintenance", "start"] and method == "POST":
            need(u, "manager", "engineer", "admin")
            st, last = row_status(s["id"])
            ts = (last or {}).get("ts") or db.now_iso()
            core.start_maintenance(s["id"], s["unit_id"], u["id"], ts, body.get("note", ""))
            db.audit(u["id"], "maintenance_start", s["code"])
            return {"ok": True}
        if seg[2:] == ["maintenance", "end"] and method == "POST":
            need(u, "manager", "engineer", "admin")
            st, last = row_status(s["id"])
            ts = (last or {}).get("ts") or db.now_iso()
            core.end_maintenance(s["id"], u["id"], ts, body.get("carbon_lb"), body.get("note", ""))
            if s["code"] == Demo.sensor_code and Demo.bed is not None:
                Demo.bed.replace_carbon()
            db.audit(u["id"], "maintenance_end", s["code"])
            return {"ok": True}
        if seg[2:] == ["rotate-key"] and method == "POST":
            need(u, "admin", "etma")
            key = "msb_" + secrets.token_urlsafe(24)
            db.x("UPDATE sensors SET key_hash=?, key_last4=? WHERE id=?", (db.sha(key), key[-4:], s["id"]))
            db.audit(u["id"], "rotate_key", s["code"])
            return {"ok": True, "api_key": key}

    # ---------- cases ----------
    if seg == ["cases"]:
        base = ("SELECT c.*, f.name fname, f.code fcode, s.code scode FROM cases c JOIN facilities f ON f.id=c.facility_id "
                "JOIN sensors s ON s.id=c.sensor_id ")
        if u["role"] in ("admin", "etma", "auditor"):
            return db.q(base + "ORDER BY c.status='closed', c.id DESC LIMIT 200")
        return db.q(base + "WHERE c.facility_id=? ORDER BY c.status='closed', c.id DESC", (u["facility_id"],))
    if len(seg) >= 2 and seg[0] == "cases":
        c = db.q("SELECT c.*, f.name fname, f.code fcode, f.regulator, f.city, s.code scode, s.dilution FROM cases c JOIN facilities f ON f.id=c.facility_id "
                 "JOIN sensors s ON s.id=c.sensor_id WHERE c.id=?", (int(seg[1]),), one=True)
        if not c:
            raise ApiError(404, "البلاغ غير موجود")
        can_see_facility(u, c["facility_id"])
        st, last = row_status(c["sensor_id"])
        ts = (last or {}).get("ts") or db.now_iso()
        actor = f"{u['name']}"
        if len(seg) == 2:
            c["events"] = db.q("SELECT * FROM case_events WHERE case_id=? ORDER BY id", (c["id"],))
            c["window"] = db.q("SELECT ts,b0,b1,t0,t1,dB,status FROM readings WHERE sensor_id=? AND ts>=? ORDER BY id LIMIT 12",
                               (c["sensor_id"], c["opened_ts"]))
            return c
        if seg[2] == "ack" and method == "POST":
            need(u, "manager", "engineer", "admin")
            if c["status"] == "open":
                db.x("UPDATE cases SET status='acknowledged', ack_ts=?, ack_by=? WHERE id=?", (ts, u["id"], c["id"]))
                core.case_event(c["id"], ts, actor, "تأكيد الاستلام", body.get("note", ""))
            return {"ok": True}
        if seg[2] == "action" and method == "POST":
            need(u, "manager", "engineer", "admin")
            req(body, "note")
            db.x("UPDATE cases SET status='action', action_ts=?, action_note=? WHERE id=? AND status IN ('open','acknowledged')",
                 (ts, body["note"], c["id"]))
            core.case_event(c["id"], ts, actor, "تم الإجراء", body["note"])
            return {"ok": True}
        if seg[2] == "note" and method == "POST":
            req(body, "note")
            core.case_event(c["id"], ts, actor, "ملاحظة", body["note"])
            return {"ok": True}
        if seg[2] == "close" and method == "POST":
            need(u, "etma", "admin")
            if not c["verified_ts"] and not body.get("force"):
                raise ApiError(400, "التحقق 24 ساعة ما اكتمل. للإغلاق بدون تحقق اختاروا الإغلاق الاستثنائي مع السبب")
            db.x("UPDATE cases SET status='closed', closed_ts=?, closed_by=? WHERE id=?", (ts, u["id"], c["id"]))
            core.case_event(c["id"], ts, actor, "إغلاق البلاغ", body.get("note", ""))
            core.notify(c["facility_id"], "facility", "green", f"تم إغلاق البلاغ {c['code']}.", c["id"], ts)
            db.audit(u["id"], "close_case", c["code"])
            return {"ok": True}

    # ---------- AI (misbar_ai/api.py): one endpoint per chatbot / 3D-story scenario ----------
    if len(seg) == 2 and seg[0] == "ai":
        need(u)
        from misbar_ai import api as ai
        name = seg[1]
        g = lambda k, cast=str, d=None: cast(qs[k][0]) if k in qs and qs[k][0] != "" else d
        ops = u["role"] in ("admin", "etma", "auditor")
        fid = g("facility", int) or u["facility_id"]
        at = ai._now()
        if name in ("station", "model_card", "station_what_if"):
            sat = g("at") or at          # the time slider on the station page sends ?at=2025-..
            if name == "model_card":
                return ai.model_card()
            if name == "station":
                return ai.station(sat)
            return ai.station_what_if(sat, g("sector"), g("wind_speed", float))
        if name in ("risk", "prioritize") and ops and not g("facility", int):
            return ai.risk() if name == "risk" else ai.prioritize()
        if name == "compare":
            ids = [int(x) for x in (g("ids") or "").split(",") if x] or [fid]
            for i in ids:
                can_see_facility(u, i)
            return ai.compare(ids)
        if name == "report" and ops and not g("facility", int):
            return ai.report(None, g("days", int, 7))
        if name == "anomalies" and g("source") == "station":
            return ai.anomalies(None, at)
        if not fid:
            raise ApiError(400, "حدد المنشأة: ?facility=")
        can_see_facility(u, fid)
        if name == "report":
            return ai.report(fid, g("days", int, 7))
        if name == "what_if":
            return ai.what_if(fid, g("removal_drop_pct", float), g("inlet_change_pct", float), g("delay_h", float))
        if name in ("risk", "prioritize"):
            return ai.risk(fid)
        if name == "notice_draft":
            need(u, "admin", "etma")
            return ai.notice_draft(fid)
        if name in ("root_cause", "recommendations", "history", "inspector_brief", "anomalies", "interpret", "facility_snapshot"):
            return ai.SCENARIOS[name](fid)
        raise ApiError(404, "سيناريو غير معروف")

    # ---------- overview & reports ----------
    if seg == ["overview"]:
        need(u, "admin", "etma", "auditor")
        fs = [facility_summary(f) for f in db.q("SELECT * FROM facilities WHERE status='active'")]
        pend = db.q("SELECT * FROM facilities WHERE status='pending' ORDER BY id")
        cases = db.q("SELECT c.*, f.name fname FROM cases c JOIN facilities f ON f.id=c.facility_id WHERE c.status!='closed' ORDER BY c.id DESC")
        closed = db.q("SELECT opened_ts, closed_ts FROM cases WHERE status='closed'")
        mean_close = None
        if closed:
            hrs = [(core._t(c["closed_ts"]) - core._t(c["opened_ts"])).total_seconds() / 3600 for c in closed]
            mean_close = round(sum(hrs) / len(hrs), 1)
        return {"facilities": fs, "pending": pend, "open_cases": cases, "mean_close_h": mean_close,
                "counts": {"active": len(fs), "pending": len(pend), "open": len(cases),
                           "warn": sum(1 for f in fs if f["worst"] == "yellow")}}
    if seg == ["reports", "monthly"]:
        fid = int(qs.get("facility", [u["facility_id"] or 0])[0])
        can_see_facility(u, fid)
        f = db.q("SELECT * FROM facilities WHERE id=?", (fid,), one=True)
        month = qs.get("month", [""])[0]
        sensors = db.q("SELECT * FROM sensors WHERE facility_id=?", (fid,))
        rep = {"facility": f, "month": month, "sensors": []}
        for s in sensors:
            if not month:
                last = db.q("SELECT ts FROM readings WHERE sensor_id=? ORDER BY id DESC LIMIT 1", (s["id"],), one=True)
                month = last["ts"][:7] if last else db.now_iso()[:7]
                rep["month"] = month
            agg = db.q("SELECT COUNT(*) n, SUM(CASE WHEN status='green' THEN 1 ELSE 0 END) g, SUM(CASE WHEN status='yellow' THEN 1 ELSE 0 END) y, "
                       "SUM(CASE WHEN status IN ('red','purple') THEN 1 ELSE 0 END) r, SUM(CASE WHEN status='inconclusive' THEN 1 ELSE 0 END) i, "
                       "SUM(CASE WHEN status='maintenance' THEN 1 ELSE 0 END) m, AVG(CASE WHEN qc_reason='ok' THEN b0 END) b0, "
                       "AVG(CASE WHEN qc_reason='ok' THEN b1 END) b1, AVG(CASE WHEN qc_reason='ok' THEN t0 END) t0, "
                       "AVG(CASE WHEN qc_reason='ok' THEN t1 END) t1 FROM readings WHERE sensor_id=? AND substr(ts,1,7)=?",
                       (s["id"], month), one=True)
            cs = db.q("SELECT code,level,status,opened_ts,closed_ts FROM cases WHERE sensor_id=? AND substr(opened_ts,1,7)=?", (s["id"], month))
            mt = db.q("SELECT start_ts,end_ts,carbon_lb FROM maintenance WHERE sensor_id=? AND substr(start_ts,1,7)=?", (s["id"], month))
            rep["sensors"].append({"code": s["code"], "dilution": s["dilution"], "agg": agg, "cases": cs, "maintenance": mt})
        return rep
    if len(seg) == 3 and seg[:2] == ["reports", "incident"]:
        c = db.q("SELECT c.*, f.name fname, f.code fcode, f.cr_number, f.env_license, f.regulator, f.city, f.address, s.code scode, s.dilution "
                 "FROM cases c JOIN facilities f ON f.id=c.facility_id JOIN sensors s ON s.id=c.sensor_id WHERE c.id=?", (int(seg[2]),), one=True)
        if not c:
            raise ApiError(404, "غير موجود")
        can_see_facility(u, c["facility_id"])
        c["window"] = db.q("SELECT ts,b0,b1,t0,t1,dB,status FROM readings WHERE sensor_id=? AND ts>=? ORDER BY id LIMIT 72",
                           (c["sensor_id"], c["opened_ts"]))
        c["events"] = db.q("SELECT * FROM case_events WHERE case_id=? ORDER BY id", (c["id"],))
        return c

    # ---------- users ----------
    if seg == ["users"] and method == "GET":
        if u["role"] == "admin":
            return db.q("SELECT id,email,name,phone,role,facility_id,active,created_at FROM users ORDER BY id")
        need(u, "manager")
        return db.q("SELECT id,email,name,phone,role,active FROM users WHERE facility_id=?", (u["facility_id"],))
    if seg == ["password"] and method == "POST":
        req(body, "old", "new")
        full = db.q("SELECT * FROM users WHERE id=?", (u["id"],), one=True)
        if not db.check_pw(body["old"], full["pw_hash"], full["salt"]):
            raise ApiError(400, "كلمة المرور الحالية غير صحيحة")
        if len(body["new"]) < 8:
            raise ApiError(400, "كلمة المرور 8 خانات على الأقل")
        hsh, salt = db.hash_pw(body["new"])
        db.x("UPDATE users SET pw_hash=?, salt=? WHERE id=?", (hsh, salt, u["id"]))
        return {"ok": True}

    # ---------- admin ----------
    if seg == ["outbox"]:
        need(u, "admin", "etma")
        return db.q("SELECT * FROM outbox ORDER BY id DESC LIMIT 100")
    if seg == ["audit"]:
        need(u, "admin", "auditor")
        return db.q("SELECT a.*, u.email FROM audit a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 200")
    if seg == ["demo", "status"]:
        need(u)
        return {"running": Demo.running, "speed": Demo.speed}
    if seg == ["demo", "start"] and method == "POST":
        need(u, "admin", "etma")
        Demo.start(body.get("speed", 5))
        return {"running": True, "speed": Demo.speed}
    if seg == ["demo", "stop"] and method == "POST":
        need(u, "admin", "etma")
        Demo.stop()
        return {"running": False}
    if seg == ["demo", "bypass"] and method == "POST":
        need(u, "admin")
        Demo.ensure_bed().trigger_bypass(float(body.get("hours", 2)))
        return {"ok": True}
    if seg == ["demo", "jump"] and method == "POST":
        need(u, "admin", "etma")
        n = min(int(body.get("hours", 6)) * 12, 288 * 5)
        with Demo.lock:
            for _ in range(n):
                Demo.step()
        return {"ok": True}
    raise ApiError(404, "مسار غير معروف")


class H(BaseHTTPRequestHandler):
    server_version = "MISBAR/1.0"

    def log_message(self, fmt, *a):
        pass

    def send_json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        if getattr(self, "set_cookie", None):
            self.send_header("Set-Cookie", self.set_cookie)
        self.end_headers()
        self.wfile.write(b)

    def handle_any(self, method):
        p = urlparse(self.path)
        self.set_cookie = None
        if p.path.startswith("/api/"):
            body = {}
            if method in ("POST", "PUT"):
                n = int(self.headers.get("Content-Length") or 0)
                if n > 5_000_000:
                    return self.send_json(413, {"error": "حجم الطلب كبير"})
                if n:
                    if "application/json" not in (self.headers.get("Content-Type") or ""):
                        return self.send_json(415, {"error": "لازم JSON"})
                    try:
                        body = json.loads(self.rfile.read(n) or b"{}")
                    except Exception:
                        return self.send_json(400, {"error": "JSON غير صالح"})
            if p.path == "/api/chat" or p.path.startswith("/api/chat/"):   # مساعد مِسبار (misbar_chat/)
                from misbar_chat import routes as chat
                return chat.handle(self, method, p.path, parse_qs(p.query), body, user_from(self), api, ApiError)
            try:
                u = user_from(self)
                out = api(self, method, p.path, parse_qs(p.query), body, u)
                self.send_json(200, out)
            except ApiError as e:
                self.send_json(e.code, {"error": e.msg})
            except Exception as e:  # pragma: no cover
                import traceback; traceback.print_exc()
                self.send_json(500, {"error": "خطأ داخلي في الخادم"})
            return
        # static
        rel = p.path.lstrip("/") or "index.html"
        fp = os.path.normpath(os.path.join(STATIC, rel))
        if not fp.startswith(STATIC) or not os.path.isfile(fp):
            fp = os.path.join(STATIC, "index.html")
        with open(fp, "rb") as f:
            b = f.read()
        self.send_response(200)
        self.send_header("Content-Type", (mimetypes.guess_type(fp)[0] or "text/html") + ("; charset=utf-8" if fp.endswith((".html", ".js", ".css")) else ""))
        self.send_header("Content-Length", str(len(b)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self): self.handle_any("GET")
    def do_POST(self): self.handle_any("POST")
    def do_PUT(self): self.handle_any("PUT")
    def do_DELETE(self): self.handle_any("DELETE")


def main():
    import init_db
    init_db.ensure(seed_fn=seed)   # tables + demo data (fast bulk load on Neon); honours MISBAR_RESET_TOKEN
    srv = ThreadingHTTPServer((HOST, PORT), H)
    print(f"\nمِسبار يشتغل ({db.BACKEND}): http://{HOST}:{PORT}\nللإيقاف: Ctrl+C\n", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
