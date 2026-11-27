"""What-if scenarios (scenario 9). Same equations as the engine, no new model.

device_what_if: change removal efficiency, inlet load, or the carbon-change delay,
and see the outlet benzene, the stack VOC vs the permit, and the MISBAR status.
station_what_if: change the wind sector at the EPA station and re-run the forecast.
"""
from __future__ import annotations

from datetime import datetime

from . import engine_real as E
from .breakthrough import Fit


def _status_from_hint(hint, hours_needed_red=3, hours_needed_yellow=2):
    return {"added": f"أحمر إذا استمر {hours_needed_red} من 4 ساعات", "over_limit": f"أحمر إذا استمر {hours_needed_red} من 4 ساعات",
            "weak": f"أصفر إذا استمر {hours_needed_yellow} ساعات متتالية", "ok": "أخضر"}[hint]


def device_what_if(b0, b1, t0, t1, dilution=200.0, removal_drop_pct=None, inlet_change_pct=None,
                   yn_fit=None, hours_since_change=None, delay_h=None, settings=None):
    """All concentrations: ppb at the sensor (hourly means). Percentages are relative (20 = -20 %)."""
    s = settings or E.Settings()
    s.dilution = dilution
    rem_b = 1 - b1 / b0 if b0 > 0 else 0.0
    rem_t = 1 - t1 / t0 if t0 > 0 else 0.0
    nb0, nt0, nrb, nrt = b0, t0, rem_b, rem_t
    notes = []
    if inlet_change_pct:
        k = 1 + inlet_change_pct / 100
        nb0, nt0 = b0 * k, t0 * k
        notes.append(f"الحمل الداخل {'+' if inlet_change_pct > 0 else ''}{inlet_change_pct:g}% والإزالة نفسها")
    if removal_drop_pct and rem_b <= 0:
        notes.append(f"إزالة البنزين الحين {rem_b * 100:.1f}%: الجهاز أصلًا يضيف بنزين (Roll-up)، فسيناريو نزول الكفاءة ما ينطبق. "
                     "الحل تبديل الكربون.")
        removal_drop_pct = None
    if removal_drop_pct:
        nrb, nrt = rem_b * (1 - removal_drop_pct / 100), rem_t * (1 - removal_drop_pct / 100)
        notes.append(f"كفاءة الإزالة تنزل {removal_drop_pct:g}% (مثلًا من {rem_b * 100:.1f}% إلى {nrb * 100:.1f}%)")
    if delay_h and yn_fit and hours_since_change is not None:
        f = Fit(**yn_fit) if isinstance(yn_fit, dict) else yn_fit
        r_then = f.ratio_at(hours_since_change + delay_h)
        nrb = 1 - r_then
        notes.append(f"تأخير التبديل {delay_h:g} ساعة: Yoon–Nelson يتوقع الخارج {r_then * 100:.1f}% من الداخل. "
                     "تنبيه: المعادلة ما تمثل Roll-up (لما الخارج يصير أكثر من الداخل)، فالحقيقة ممكن تكون أسوأ")
    nb1, nt1 = nb0 * (1 - nrb), nt0 * (1 - nrt)

    def run(B0, B1, T0, T1):
        r = E.evaluate_cycle(E.Cycle(datetime(2026, 1, 1), B0, B1, T0, T1), s)
        hr = E.evaluate_hour([r] * 12, s)
        return {"benzene_in_ppb": round(B0, 2), "benzene_out_ppb": round(B1, 2),
                "removal_benzene": round(1 - B1 / B0, 4) if B0 else None,
                "stack_benzene_out_mg_m3": round(r["stack_benzene_out_mg_m3"], 2),
                "stack_voc_out_mg_m3_min": round(r["stack_voc_out_mg_m3_min"], 2),
                "permit_voc_mg_m3": s.permit_voc_mg_m3, "over_permit": bool(hr["over_permit_limit"]),
                "z": round(r["z"], 2), "hint": hr["status_hint"], "status_ar": _status_from_hint(hr["status_hint"]),
                "totals_test_says_pass": bool(r["totals_test_says_pass"])}
    return {"scenario": "what_if", "assumptions_ar": notes, "now": run(b0, b1, t0, t1), "what_if": run(nb0, nb1, nt0, nt1)}


SECTOR_DEG = {"N-NE": 22.5, "NE-E": 67.5, "E-SE": 112.5, "SE-S": 157.5, "S-SW": 202.5, "SW-W": 247.5, "W-NW": 292.5, "NW-N": 337.5}


def station_what_if(history, sector=None, wind_speed=None, hours=6):
    """Re-run the EPA forecast with the last `hours` of wind replaced."""
    from .forecast import predict
    base = predict(history)
    h = history.copy()
    if sector:
        h.iloc[-hours:, h.columns.get_loc("wind_dir_deg")] = SECTOR_DEG[sector]
    if wind_speed is not None:
        h.iloc[-hours:, h.columns.get_loc("wind_speed_m_s")] = wind_speed
    alt = predict(h)
    return {"scenario": "station_what_if", "change": {"sector": sector, "wind_speed_m_s": wind_speed, "hours": hours},
            "now": {k: base.get(k) for k in ("state", "risk", "forecast_6h_ppb", "warning")},
            "what_if": {k: alt.get(k) for k in ("state", "risk", "forecast_6h_ppb", "warning", "reasons")},
            "note_ar": "يعيد تشغيل نموذج الذكاء الاصطناعي نفسه بعد تغيير الرياح فقط. هذا تقدير، مو قياس."}
