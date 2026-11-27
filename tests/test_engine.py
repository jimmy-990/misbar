"""
Unit tests for misbar_core. These are hand-written test vectors that check
the arithmetic and the decision rules; they are not a dataset and nothing
is learned from them.   Run:  python test_core.py
"""
from datetime import datetime, timedelta
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from misbar_ai.engine_real import Cycle, evaluate_cycle, evaluate_hour, MisbarMonitor, Settings

T = datetime(2026, 1, 1)


def ppb(stack_ppm, dilution=200):
    """stack ppm -> ppb at the sensor after dilution"""
    return stack_ppm * 1000 / dilution


def test_slide3_example():
    # stack: toluene 120 -> 7 ppm, benzene 10 -> 22 ppm
    c = Cycle(T, B0=ppb(10), B1=ppb(22), T0=ppb(120), T1=ppb(7))
    r = evaluate_cycle(c)
    assert r["benzene_added"], r
    assert r["z"] > 10
    assert abs(r["totals_in_ppmC"] - 900) < 1e-6 and abs(r["totals_out_ppmC"] - 181) < 1e-6
    assert r["totals_test_says_pass"]            # the blind spot
    assert round(r["totals_reduction"], 3) == 0.799
    print("slide-3 example: z = %.1f, totals reduction = %.1f %% -> totals test PASSES, MISBAR flags benzene added"
          % (r["z"], 100 * r["totals_reduction"]))


def test_healthy_device():
    r = evaluate_cycle(Cycle(T, B0=50, B1=2, T0=600, T1=5))
    assert not r["benzene_added"] and r["removal_benzene"] > 0.9


def test_difference_within_noise_is_not_an_alarm():
    r = evaluate_cycle(Cycle(T, B0=50, B1=52, T0=600, T1=5))
    assert not r["benzene_added"], r["z"]


def test_quality_flags():
    r = evaluate_cycle(Cycle(T, B0=50, B1=80, T0=600, T1=5, noise_ratio=4))
    assert not r["valid"] and "noisy_optics" in r["flags"] and not r["benzene_added"]
    r = evaluate_cycle(Cycle(T, B0=50, B1=80, T0=600, T1=5, zero_P1=30))
    assert "P1_line_contaminated" in r["flags"]


def hour_of(B0, B1, T0=600, T1=5, **kw):
    return evaluate_hour([evaluate_cycle(Cycle(T, B0, B1, T0, T1, **kw)) for _ in range(12)])


def test_monitor_red_action_verify_close():
    m = MisbarMonitor()
    t = T
    for _ in range(3):
        st = m.push_hour(t, hour_of(50, 110)); t += timedelta(hours=1)
    assert st == "RED" and m.case is not None
    m.log_action(t, "carbon replaced")
    # RED needs 3 of the last 4 hours, so it clears 2 h after the fix;
    # the case closes after 24 further green hours.
    for _ in range(26):
        st = m.push_hour(t, hour_of(50, 2)); t += timedelta(hours=1)
    assert st == "GREEN" and m.case is None and len(m.closed_cases) == 1


def test_escalation_after_72h():
    m = MisbarMonitor()
    t = T
    for _ in range(80):
        m.push_hour(t, hour_of(50, 110)); t += timedelta(hours=1)
    assert m.case.escalated is not None


def test_inconclusive():
    h = hour_of(50, 110, noise_ratio=5)
    assert h["status"] == "INCONCLUSIVE"


def test_yoon_nelson_fitter_recovers_parameters():
    # math check: points taken from the model's own equation must give back k and tau
    import numpy as np
    from misbar_ai.breakthrough import fit_yoon_nelson
    t = np.arange(0, 48, 1.0)
    f = fit_yoon_nelson(t, 1 / (1 + np.exp(0.3 * (30 - t))))
    assert abs(f.k - 0.3) < 1e-6 and abs(f.tau - 30) < 1e-6



def test_unit_conversion_matches_niosh():
    from misbar_ai.engine_real import ppb_to_mg_m3
    assert abs(ppb_to_mg_m3(1000, "benzene") - 3.19) < 0.01   # NIOSH: 1 ppm = 3.19 mg/m3


def test_over_permit_limit_goes_red():
    # device still removes benzene (30 -> 8 ppm) so nothing is "added",
    # but 8 ppm benzene = 25.6 mg/m3 > 20 mg/m3 permit -> must go RED
    c = Cycle(T, B0=ppb(30), B1=ppb(8), T0=ppb(1), T1=ppb(0.05))
    r = evaluate_cycle(c)
    assert not r["benzene_added"] and r["over_permit_limit"]
    h = evaluate_hour([r] * 12)
    assert h["status_hint"] == "over_limit"
    m = MisbarMonitor()
    for i in range(3):
        st = m.push_hour(T + timedelta(hours=i), h)
    assert st == "RED" and "permit" in m.case.cause
    # same plant without a permit limit set: no limit check
    r2 = evaluate_cycle(c, Settings(permit_voc_mg_m3=None))
    assert not r2["over_permit_limit"]


def test_permit_removal_overrides_default_warning():
    # 95 % removal is fine by the default 90 % rule, but not if the permit says 98 %
    r = evaluate_cycle(Cycle(T, B0=ppb(10), B1=ppb(0.5), T0=ppb(10), T1=ppb(0.1)))
    assert evaluate_hour([r] * 12)["status_hint"] == "ok"
    s98 = Settings(permit_removal_min=0.98)
    assert evaluate_hour([evaluate_cycle(Cycle(T, B0=ppb(10), B1=ppb(0.5), T0=ppb(10), T1=ppb(0.1)), s98)] * 12, s98)["status_hint"] == "weak"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
