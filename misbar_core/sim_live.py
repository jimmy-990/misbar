"""Live device simulator: a carbon bed with roll-up + a KAUST-type sensor (SIMULATED DATA).

Used by the demo mode (inside the server) and by simulator.py (over HTTP, like a real gateway).
"""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np

from .simulate import CYC_PER_DAY, CYC_PER_H, SIG, CarbonBed, inlet_profile


class LiveBed:
    def __init__(self, seed=300, start="2026-01-04T00:00:00", days=120, life_days=24.0, fault_day=1.75):
        self.rng = np.random.default_rng(seed)
        n = days * CYC_PER_DAY
        self.tol_in, self.ben_in = inlet_profile(n, self.rng, base_t=600, ratio_bt=0.25)
        self.mean_load = self.tol_in.mean() * 1.25 * CYC_PER_DAY
        self.bed = CarbonBed(self.mean_load * life_days, self.rng)
        self.i = 0
        self.t0 = datetime.fromisoformat(start)
        self.fault = (int(fault_day * CYC_PER_DAY), int(fault_day * CYC_PER_DAY) + 8 * CYC_PER_H)
        self.bypass_until = -1

    def replace_carbon(self, life_days=None):
        self.bed.C = self.mean_load * (life_days or self.rng.uniform(18, 32))
        self.bed.reset()

    def trigger_bypass(self, hours=2):
        self.bypass_until = self.i + int(hours * CYC_PER_H)

    def step(self):
        i = self.i % len(self.tol_in)
        tin, bin_ = self.tol_in[i], self.ben_in[i]
        tout, bout, _ = self.bed.step(tin, bin_)
        if self.i < self.bypass_until:
            tout, bout = tin, bin_
        off = 30.0 if self.fault[0] <= self.i < self.fault[1] else 0.0
        r = self.rng
        rec = {
            "ts": (self.t0 + timedelta(minutes=5 * self.i)).isoformat(timespec="seconds"),
            "b0": round(bin_ + r.normal(0, SIG["benzene"]), 2),
            "b1": round(bout + off + r.normal(0, SIG["benzene"]), 2),
            "t0": round(tin + r.normal(0, SIG["toluene"]), 2),
            "t1": round(tout + 0.6 * off + r.normal(0, SIG["toluene"]), 2),
            "noise_ratio": round(r.uniform(0.85, 1.15), 2),
            "flow": round(r.normal(1.0, 0.02), 3),
            "temp": round(30 + 8 * np.sin(2 * np.pi * (self.i / CYC_PER_DAY - 0.3)), 1),
            "rh": 45.0,
        }
        if self.i % CYC_PER_H == 0:
            rec["zero_p1"] = round(off + r.normal(0, SIG["benzene"]), 2)
        self.i += 1
        return rec
