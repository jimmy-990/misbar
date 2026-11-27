"""Root cause, recommendations and plain-language interpretation.

No free text is generated here: every cause comes from a fixed rule table and
every number comes from the engine (misbar_ai/engine_real.py) or the AI
(breakthrough + anomaly). The chatbot rephrases these, it does not invent them.
"""
from __future__ import annotations

# ------------------------------------------------------------------ recommendations (fixed list)
RECS = {
    "replace_carbon_now": "بدّلوا الكربون الحين أو حوّلوا على الفلتر الاحتياطي، لأن الكربون صار يطرد البنزين (Roll-up).",
    "schedule_carbon": "جدولوا تبديل الكربون خلال 24 ساعة قبل ما يصير Roll-up.",
    "review_schedule": "راجعوا جدول التبديل: خلوه مبني على قراءات الاختراق (Yoon–Nelson) بدل عدد أيام ثابت.",
    "check_bypass": "افحصوا صمامات التحويل (bypass) وأي تسريب حول الجهاز، وطبقوا خطة الطوارئ إذا الجهاز ما يعالج.",
    "check_load": "راجعوا عمليات التعبئة والتحميل وقت الارتفاع: الحمل الداخل للجهاز أعلى من المعتاد.",
    "zero_air_check": "مرروا هواء صفري على خط العينة بعد الجهاز ونظفوه، وتأكدوا من معايرة الحساس.",
    "check_gateway": "افحصوا اتصال البوابة الطرفية والحساس: فيه بيانات ناقصة أو متجمدة.",
    "lab_sample": "خذوا عينة مخبرية (GC) للتأكد من مصدر البنزين قبل أي قرار.",
    "inspect_optics": "افحصوا بصريات الحساس (ضجيج عالي) قبل الاعتماد على القراءات.",
    "monitor": "ما فيه إجراء مطلوب الحين. استمروا في المراقبة.",
}

CAUSES = {
    "rollup": ("Roll-up: الكربون متشبع والتولوين يطرد البنزين", ["replace_carbon_now", "review_schedule"]),
    "saturation": ("الكربون يقترب من التشبع (اختراق البنزين بدأ)", ["schedule_carbon", "review_schedule"]),
    "bypass": ("الجهاز ما يعالج: تحويل أو تسريب أو تجاوز للفلتر", ["check_bypass"]),
    "inlet_surge": ("حمل أعلى من المعتاد داخل للجهاز", ["check_load", "schedule_carbon"]),
    "sensor_line": ("مشكلة في القياس نفسه: خط العينة أو بصريات الحساس", ["zero_air_check", "inspect_optics"]),
    "data_gap": ("بيانات ناقصة أو قراءة متجمدة", ["check_gateway"]),
    "ratio_shift": ("بصمة البنزين/التولوين تغيرت: مصدر مختلف أو مشكلة في قناة التولوين", ["lab_sample"]),
    "healthy": ("الجهاز سليم", ["monitor"]),
}


def _cause(code, confidence, evidence):
    title, recs = CAUSES[code]
    return {"code": code, "title_ar": title, "confidence": confidence, "evidence": evidence,
            "recommendations": [{"code": r, "text_ar": RECS[r]} for r in recs]}


def root_cause(snap: dict) -> list[dict]:
    """snap: one sensor snapshot from api.sensor_snapshot(). Returns ranked causes."""
    out = []
    h = snap.get("last_hour") or {}
    hours = snap.get("last_hours") or []
    yn = snap.get("yn") or {}
    an = snap.get("anomalies") or []
    q = snap.get("last_reading") or {}
    hints = [x.get("hint") for x in hours]
    if q.get("qc_reason") and q["qc_reason"] != "ok" or "inconclusive" in hints[:2]:
        out.append(_cause("sensor_line", "high", [f"فحص الجودة: {q.get('qc_ar') or q.get('qc_reason')}",
                                                  "القرار موقوف لين ترجع القراءات صالحة"]))
    if "added" in hints:
        rt = h.get("rem_t")
        ev = [f"البنزين بعد الجهاز {h.get('b1', 0):.1f} ppb أعلى من قبله {h.get('b0', 0):.1f} ppb (z = {h.get('z', 0):.1f} > 3)"]
        if rt is not None and rt >= 0.8:
            ev.append(f"الجهاز لسا يشيل التولوين {rt * 100:.0f}%: التولوين ينحبس ويطرد البنزين، وهذا تعريف Roll-up")
            if h.get("totals_pass"):
                ev.append("اختبار المجموع (FID) كان بيعتبر الجهاز ناجح لأن مجموع الكربون نزل")
            out.append(_cause("rollup", "high", ev))
        else:
            ev.append(f"إزالة التولوين ضعيفة ({'—' if rt is None else f'{rt * 100:.0f}%'}): الجهاز نفسه ما يعالج")
            out.append(_cause("bypass", "medium", ev))
    if snap.get("status") == "purple":
        out.append(_cause("bypass", "high", ["إزالة البنزين والتولوين أقل من 10% لمدة 30 دقيقة"]))
    if "over_limit" in hints:
        ev = [f"البنزين والتولوين وحدهم في المدخنة ≥ {h.get('voc_mg', 0):.1f} mg/m³ (الحد {snap.get('permit_voc_mg_m3')})"]
        b0_ratio = snap.get("inlet_vs_week")
        if b0_ratio and b0_ratio > 1.5:
            ev.append(f"البنزين الداخل أعلى من متوسط الأسبوع بـ {b0_ratio:.1f}×")
            out.append(_cause("inlet_surge", "medium", ev))
        else:
            out.append(_cause("saturation", "high", ev + ["الحمل الداخل طبيعي، فالسبب ضعف الإزالة"]))
    if yn.get("status") in ("early_breakthrough", "breakthrough") and not any(c["code"] in ("rollup", "saturation") for c in out):
        ev = [f"البنزين الخارج {yn['ratio_now'] * 100:.1f}% من الداخل (متوسط 6 ساعات)"]
        if yn.get("hours_left") is not None and yn.get("fit"):
            ev.append(f"Yoon–Nelson (R² {yn['fit']['r2']}): باقي تقريبًا {yn['hours_left']:.0f} ساعة لين يوصل 10%")
        out.append(_cause("saturation", "high" if yn["status"] == "breakthrough" else "medium", ev))
    if "weak" in hints[:2] and not any(c["code"] in ("rollup", "saturation", "bypass") for c in out):
        out.append(_cause("saturation", "medium", [f"إزالة البنزين {h.get('rem_b', 0) * 100:.0f}% أقل من حد 90%"]))
    for a in an:
        if a["type"] == "drift" and not any(c["code"] in ("rollup", "saturation") for c in out):
            out.append(_cause("saturation", "low", [a["explain_ar"]]))
        if a["type"] in ("stuck", "missing") and not any(c["code"] == "data_gap" for c in out):
            out.append(_cause("data_gap", "medium", [a["explain_ar"]]))
        if a["type"] == "ratio" and not any(c["code"] == "ratio_shift" for c in out):
            out.append(_cause("ratio_shift", "low", [a["explain_ar"]]))
    if not out:
        out.append(_cause("healthy", "high", [f"إزالة البنزين {((h.get('rem_b') or 0) * 100):.1f}%، ما فيه زيادة أعلى من تشويش الحساس"]))
    rank = {"high": 0, "medium": 1, "low": 2}
    out.sort(key=lambda c: rank[c["confidence"]])
    return out


def recommendations(causes: list[dict]) -> list[dict]:
    seen, out = set(), []
    for c in causes:
        for r in c["recommendations"]:
            if r["code"] not in seen:
                seen.add(r["code"]); out.append({**r, "because": c["title_ar"]})
    return out


def interpret(snap: dict) -> list[dict]:
    """Plain explanation of every number on the device card."""
    h = snap.get("last_hour") or {}
    yn = snap.get("yn") or {}
    out = []
    if h.get("rem_b") is not None:
        out.append({"metric": "removal_benzene", "value": round(h["rem_b"], 4),
                    "meaning_ar": f"الجهاز يشيل {h['rem_b'] * 100:.1f}% من البنزين الداخل. أقل من 90% لساعتين = أصفر."})
    if h.get("rem_t") is not None:
        out.append({"metric": "removal_toluene", "value": round(h["rem_t"], 4),
                    "meaning_ar": f"يشيل {h['rem_t'] * 100:.1f}% من التولوين. اختبار المجموع يشوف هذا الرقم تقريبًا، فممكن يكون عالي والبنزين يزيد."})
    if h.get("z") is not None:
        out.append({"metric": "z", "value": round(h["z"], 2),
                    "meaning_ar": f"z = {h['z']:.1f}: كم مرة الفرق (بعد − قبل) أكبر من تشويش الحساس. فوق 3 = الجهاز أضاف بنزين فعلًا مو تشويش."})
    if h.get("voc_mg") is not None:
        out.append({"metric": "stack_voc_mg_m3", "value": round(h["voc_mg"], 2),
                    "meaning_ar": f"أقل تقدير للمركبات العضوية في المدخنة {h['voc_mg']:.1f} mg/m³ مقابل حد التصريح {snap.get('permit_voc_mg_m3')} mg/m³."})
    if yn.get("ratio_now") is not None:
        out.append({"metric": "breakthrough_ratio", "value": yn["ratio_now"],
                    "meaning_ar": f"البنزين الخارج {yn['ratio_now'] * 100:.1f}% من الداخل. فوق 5% = بدأ الاختراق، و10% = حد التبديل."})
    if yn.get("hours_left") is not None:
        out.append({"metric": "hours_left", "value": yn["hours_left"],
                    "meaning_ar": f"معادلة Yoon–Nelson على قراءات المصنع نفسه تتوقع {yn['hours_left']:.0f} ساعة لين يوصل الاختراق 10%."})
    return out
