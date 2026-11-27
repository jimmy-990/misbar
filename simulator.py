"""محاكي البوابة الطرفية: يرسل قراءات جهاز مِسبار إلى الخادم عبر HTTP، بنفس طريقة الجهاز الحقيقي.

الاستخدام:
    python simulator.py --key msb_xxx            (المفتاح في data/demo_credentials.txt)
    python simulator.py --key msb_xxx --speed 20 --server http://127.0.0.1:8000

ملاحظة: جهاز MSB-001 التجريبي تغذيه أيضًا المحاكاة الداخلية من لوحة ETMA. لا تشغلون الاثنين على نفس الجهاز،
سجّلوا جهاز جديد من صفحة المنشأة واستخدموا مفتاحه هنا.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request

from misbar_core.sim_live import LiveBed


def post(server, key, records):
    req = urllib.request.Request(server.rstrip("/") + "/api/ingest", data=json.dumps({"records": records}).encode(),
                                 headers={"Content-Type": "application/json", "X-Device-Key": key}, method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", required=True)
    ap.add_argument("--server", default="http://127.0.0.1:8000")
    ap.add_argument("--speed", type=float, default=5, help="دورات في الثانية (الدورة = 5 دقايق)")
    ap.add_argument("--seed", type=int, default=301)
    ap.add_argument("--start", default="2026-01-04T00:00:00")
    ap.add_argument("--batch", type=int, default=1, help="عدد الدورات في كل إرسال (store-and-forward)")
    a = ap.parse_args()
    bed = LiveBed(seed=a.seed, start=a.start)
    buf, sent = [], 0
    print("المحاكي يرسل إلى", a.server, "— Ctrl+C للإيقاف")
    while True:
        buf.append(bed.step())
        if len(buf) >= a.batch:
            try:
                res = post(a.server, a.key, buf)
                sent += len(buf)
                last = res["results"][-1] if res.get("results") else {}
                print(f"\r{buf[-1]['ts']}  دورات: {sent:6d}  الحالة: {last.get('status', '?'):13s}", end="", flush=True)
                buf = []
            except urllib.error.HTTPError as e:
                print("\nرفض الخادم:", e.code, e.read().decode(errors="ignore")); sys.exit(1)
            except Exception as e:  # network down: keep buffering like the real gateway
                print(f"\nالخادم غير متاح ({e}). نحتفظ بالقراءات ({len(buf)}) ونعيد المحاولة ...")
                time.sleep(3)
                continue
        time.sleep(1.0 / a.speed)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nتوقف.")
