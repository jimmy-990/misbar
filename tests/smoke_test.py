"""اختبار شامل سريع: يشغّل الخادم بقاعدة بيانات مؤقتة ويمر على المسارات الأساسية.

    python tests/smoke_test.py
"""
import http.cookiejar, json, os, subprocess, sys, tempfile, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import socket
_s = socket.socket(); _s.bind(("127.0.0.1", 0)); PORT = _s.getsockname()[1]; _s.close()
BASE = f"http://127.0.0.1:{PORT}"
ok = 0


def client():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(op, path, body=None, method=None, headers=None, expect=200):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json", **(headers or {})}
    r = urllib.request.Request(BASE + "/api/" + path, data=data, headers=h, method=method or ("POST" if data else "GET"))
    try:
        res = op.open(r, timeout=120); code = res.status; out = json.loads(res.read())
    except urllib.error.HTTPError as e:
        code = e.code; out = json.loads(e.read() or b"{}")
    assert code == expect, f"{path}: {code} {out}"
    return out


def check(name, cond):
    global ok
    assert cond, name
    ok += 1
    print("  ✓", name)


def main():
    tmp = tempfile.mkdtemp()
    env = {**os.environ, "MISBAR_DB": os.path.join(tmp, "t.db"), "MISBAR_PORT": str(PORT), "PYTHONUTF8": "1"}
    srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py")], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for _ in range(240):
            if srv.poll() is not None:
                print(srv.stdout.read().decode(errors="ignore")); sys.exit("الخادم ما اشتغل")
            try:
                urllib.request.urlopen(BASE + "/api/meta", timeout=2); break
            except Exception:
                time.sleep(0.5)
        print("الخادم جاهز")
        anon = client()
        check("الصفحة الرئيسية", b"app.js" in anon.open(BASE + "/").read())
        call(anon, "me", expect=401)
        call(anon, "login", {"email": "etma@misbar.sa", "password": "wrong"}, expect=401)
        # registration
        reg = {"name": "مصنع اختبار", "cr_number": "1234567890", "city": "الجبيل", "ftype": "مصفاة",
               "regulator": "الهيئة الملكية للجبيل وينبع", "mgr_name": "مدير", "mgr_email": "m@test.sa", "mgr_phone": "0551", "password": "Test@12345", "agree": True}
        call(anon, "register", {**reg, "agree": False}, expect=400)
        call(anon, "register", {**reg, "cr_number": "123"}, expect=400)
        fid = call(anon, "register", reg)["facility_id"]
        check("تسجيل منشأة جديدة", fid > 0)
        call(anon, "register", reg, expect=400)
        new = client(); call(new, "login", {"email": "m@test.sa", "password": "Test@12345"})
        check("المنشأة الجديدة قيد المراجعة", call(new, "me")["facility"]["status"] == "pending")
        # ETMA
        etma = client(); call(etma, "login", {"email": "etma@misbar.sa", "password": "Etma@2026"})
        ov = call(etma, "overview")
        check("نظرة ETMA فيها طلبات انتظار", ov["counts"]["pending"] >= 2)
        code = call(etma, f"facilities/{fid}/approve", {})["code"]
        check("القبول يعطي رقم منشأة", code.startswith("F-"))
        call(new, f"facilities/1", expect=403)
        unit = call(new, f"facilities/{fid}/units", {"name": "فلتر", "utype": "carbon", "carbon_lb": 5000})
        f = call(new, f"facilities/{fid}")
        sens = call(etma, f"facilities/{fid}/sensors", {"unit_id": f["units"][0]["id"], "dilution": 200})
        check("تسجيل جهاز وإصدار مفتاح", sens["api_key"].startswith("msb_"))
        call(anon, "ingest", {"ts": "2026-01-04T00:00:00", "b0": 1, "b1": 1, "t0": 1, "t1": 1}, headers={"X-Device-Key": "bad"}, expect=401)
        sys.path.insert(0, ROOT)
        from misbar_core.sim_live import LiveBed
        bed = LiveBed(seed=301)
        recs = [bed.step() for _ in range(288)]
        r = call(anon, "ingest", {"records": recs}, headers={"X-Device-Key": sens["api_key"]})
        check("استقبال قراءات من البوابة", r["ok"])
        sid = call(new, f"facilities/{fid}")["sensors"][0]["id"]
        ser = call(new, f"sensors/{sid}/series?hours=24")
        check("سلسلة القراءات بالساعة", len(ser["hourly"]) == 24)
        # demo facility: red case lifecycle
        eng = client(); call(eng, "login", {"email": "engineer@f1.sa", "password": "Engineer@2026"})
        call(etma, "demo/jump", {"hours": 120})
        cases = call(etma, "cases")
        red = [c for c in cases if c["level"] == "red"]
        check("البلاغ الأحمر انفتح تلقائيًا", len(red) >= 1)
        cid = red[-1]["id"]
        # ---------- AI ----------
        rc = call(eng, "ai/root_cause")
        check("الذكاء الاصطناعي: سبب الأحمر (Roll-up أو تشبع)", rc["sensors"][0]["causes"][0]["code"] in ("rollup", "saturation", "inlet_surge"))
        st = call(eng, "ai/station")
        check("الذكاء الاصطناعي: محطة EPA الحقيقية وتوقع", st["site"]["id"] == "48-201-1039" and "forecast" in st and len(st["series"]) > 24)
        pr = call(etma, "ai/prioritize")
        check("الذكاء الاصطناعي: أولويات التفتيش", pr["order"][0]["risk_score"] > 0)
        wf = call(eng, "ai/what_if?removal_drop_pct=20")
        check("الذكاء الاصطناعي: ماذا لو", "what_if" in wf["sensors"][0])
        call(new, "ai/root_cause?facility=1", expect=403)
        call(eng, "ai/notice_draft", expect=403)
        check("الذكاء الاصطناعي: مسودة إشعار لـ ETMA", call(etma, "ai/notice_draft?facility=1")["status"] == "draft_for_ETMA_review")
        ser1 = call(eng, "sensors/1/series?hours=24")
        check("الذكاء الاصطناعي على الجهاز: اختراق الكربون محسوب", (ser1["state"]["yn"] or {}).get("ratio_now") is not None)
        c = call(eng, f"cases/{cid}")
        check("تصعيد للمدير بعد تجاوز مهلة الساعة", c["esc_manager"] == 1)
        call(eng, f"cases/{cid}/ack", {})
        call(eng, f"cases/{cid}/action", {"note": "تبديل الكربون"})
        call(eng, "sensors/1/maintenance/start", {"note": "تحويل على الاحتياطي"})
        call(eng, "sensors/1/maintenance/end", {"carbon_lb": 5000})
        call(etma, f"cases/{cid}/close", {}, expect=400)
        call(etma, "demo/jump", {"hours": 25})
        c = call(eng, f"cases/{cid}")
        check("التحقق 24 ساعة اكتمل بعد التبديل", c["verified_ts"] is not None)
        call(etma, f"cases/{cid}/close", {"note": "تم التحقق"})
        check("إغلاق البلاغ من ETMA", call(eng, f"cases/{cid}")["status"] == "closed")
        call(eng, f"cases/{cid}/close", {}, expect=403)
        rep = call(eng, "reports/monthly?facility=1&month=2026-01")
        check("التقرير الشهري", rep["sensors"][0]["agg"]["n"] > 5000)
        check("تقرير الحادثة", call(eng, f"reports/incident/{cid}")["code"] == c["code"])
        check("الرسائل المحاكاة مسجلة", len(call(etma, "outbox")) > 0)
        call(eng, "outbox", expect=403)
        adm = client(); call(adm, "login", {"email": "admin@misbar.sa", "password": "Misbar@2026"})
        check("سجل التدقيق", len(call(adm, "audit")) > 5)
        call(adm, "demo/bypass", {"hours": 2}); call(adm, "demo/jump", {"hours": 2})
        check("مسار الطوارئ", any(c["level"] == "purple" for c in call(adm, "cases")))
        call(new, "logout", {}); call(new, "me", expect=401)
        check("تسجيل الخروج يلغي الجلسة", True)
        print(f"\nنجحت {ok} فحوصات")
    finally:
        srv.terminate()
        out = srv.communicate(timeout=10)[0].decode(errors="ignore")
        if "Traceback" in out:
            print(out); sys.exit(1)


if __name__ == "__main__":
    main()
