"""
MISBAR v4 - simulator (SIMULATED DATA, clearly labelled)
=========================================================

What is simulated
-----------------
An activated-carbon bed that treats BTEX-laden vent air (e.g. a fuel-terminal
tank vent / loading vent, or a paint-booth exhaust). One KAUST-type laser BTEX
sensor sits OUTSIDE the duct and alternates between two sample lines:

    P0 = before the carbon bed      P1 = after the carbon bed (to the stack)

Stack air is ppm-level, the sensor is ppb-level, so each line passes a
calibrated dilution module (standard in dilution-extractive CEMS). All values
below are "at the sensor" (after dilution), in ppb. Stack value = sensor x DF.

Physics kept on purpose (simplified, illustrative constants):
  * competitive adsorption: toluene binds more strongly than benzene
  * benzene front breaks through first
  * ROLL-UP: near saturation, incoming toluene displaces adsorbed benzene, so
    benzene AFTER the bed can exceed benzene BEFORE it
  * bed capacity varies from bed to bed and inlet load varies day to day, so a
    fixed replacement calendar is sometimes too late and sometimes too early

Sensor model (from Mhanna et al., Applied Optics 2024):
  10-s LOD benzene 11.4 ppb, toluene 9.7 ppb (LOD = 3 sigma);
  each line is measured 2 min per 5-min cycle (12 readings), so the cycle
  noise is sigma/sqrt(12); 3.76 % calibration uncertainty (common to both
  lines because it is ONE sensor, so it largely cancels in B1 - B0).

Faults injected (to test MISBAR's quality step):
  * line_offset : contamination in the P1 sample line adds a step offset
  * noise       : optical instability, readings 4x noisier
"""

from __future__ import annotations

import numpy as np
import pandas as pd

CYCLE_MIN = 5
CYC_PER_H = 60 // CYCLE_MIN          # 12
CYC_PER_DAY = 24 * CYC_PER_H         # 288
LOD = {"benzene": 11.4, "toluene": 9.7}
N_READ = 12                          # 10-s readings per line per cycle
SIG = {k: v / 3 / np.sqrt(N_READ) for k, v in LOD.items()}
CAL_UNC = 0.0376
DILUTION = 200                       # stack ppb = sensor ppb x 200


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def inlet_profile(n, rng, base_t=600.0, ratio_bt=0.25):
    """Inlet (P0) toluene and benzene at the sensor, ppb."""
    t = np.arange(n)
    hour = (t // CYC_PER_H) % 24
    dow = (t // CYC_PER_DAY) % 7                     # 4 = Friday
    activity = np.where((hour >= 6) & (hour < 22), 1.0, 0.35)
    activity = activity * np.where(dow == 4, 0.55, 1.0)
    daily = np.repeat(rng.lognormal(0, 0.25, n // CYC_PER_DAY + 2), CYC_PER_DAY)[:n]
    ar = np.zeros(n)
    eps = rng.normal(0, 0.08, n)
    for i in range(1, n):
        ar[i] = 0.97 * ar[i - 1] + eps[i]
    tol = base_t * activity * daily * np.exp(ar)
    ratio = ratio_bt * np.exp(rng.normal(0, 0.05, n))
    ben = tol * ratio
    return tol, ben


class CarbonBed:
    """Lumped competitive-adsorption bed with benzene displacement."""

    def __init__(self, capacity, rng):
        self.C = capacity
        self.rng = rng
        self.reset()

    def reset(self):
        self.qT = 0.0
        self.qB = 0.0

    @property
    def fill(self):
        return (self.qT + self.qB) / self.C

    def step(self, t_in, b_in):
        f = self.fill
        eT = 0.995 * (1 - sigmoid((f - 0.95) / 0.025))
        eB = 0.990 * (1 - sigmoid((f - 0.82) / 0.035))   # benzene breaks first
        adsT = eT * t_in
        adsB = eB * b_in
        # roll-up: toluene displaces stored benzene once the bed is ~80 % full.
        # constant tuned so the daily benzene out/in peak is ~1.5-2.5x
        disp = 1.0e-4 * self.qB * sigmoid((f - 0.80) / 0.04)
        self.qT += adsT
        self.qB += adsB - disp
        return t_in - adsT, b_in - adsB + disp, f


def simulate_bed(bed_id, days, seed, policy="schedule", schedule_days=30,
                 decide=None, response_h=24, faults=True):
    """Simulate one carbon bed position for `days`.

    policy:
      'schedule' : replace every `schedule_days` (today's common practice)
      'random'   : replace at random times (training data: sees roll-up)
      'callback' : decide(hist_df, i) -> True requests a replacement, which
                   happens `response_h` hours later (MISBAR policies)
    """
    rng = np.random.default_rng(seed)
    n = days * CYC_PER_DAY
    tol_in, ben_in = inlet_profile(n, rng, base_t=rng.uniform(450, 800),
                                   ratio_bt=rng.uniform(0.18, 0.32))
    temp = 30 + 8 * np.sin(2 * np.pi * ((np.arange(n) / CYC_PER_DAY) - 0.3)) + rng.normal(0, 1, n)
    rh = np.clip(45 - 0.8 * (temp - 30) + rng.normal(0, 4, n), 10, 95)

    mean_load = (tol_in.mean() * 1.25) * CYC_PER_DAY      # per day
    cap_rng = np.random.default_rng(seed + 9999)      # same beds for every policy
    def new_capacity():
        return mean_load * cap_rng.uniform(10, 45)        # days to fill (wide: throughput, heat, humidity, carbon batch)

    bed = CarbonBed(new_capacity(), rng)
    rows = dict((k, np.zeros(n)) for k in
                ["tol_out_true", "ben_out_true", "fill"])
    replaced = np.zeros(n, bool)
    since = np.zeros(n)
    cum_t = np.zeros(n)                     # measured toluene load since change
    next_random = int(rng.uniform(20, 45) * CYC_PER_DAY)
    pending = None
    last_change = 0
    req_flag = np.zeros(n, bool)

    # measured arrays (filled as we go so callbacks can read them)
    m = {k: np.full(n, np.nan) for k in ["B0", "B1", "T0", "T1", "noise_ratio",
                                         "zero_P1"]}
    fault_kind = np.array(["none"] * n, dtype=object)
    frng = np.random.default_rng(seed + 7777)         # same faults for every policy
    if faults:
        fault_spans = []
        for _ in range(frng.poisson(days / 12)):
            s = int(frng.uniform(0, n - CYC_PER_DAY))
            fault_spans.append((s, s + int(frng.uniform(3, 18) * CYC_PER_H),
                                frng.choice(["line_offset", "noise"]),
                                frng.uniform(15, 45)))
    else:
        fault_spans = []
    cal = 1 + rng.normal(0, CAL_UNC, n // CYC_PER_DAY + 2)

    hist = None
    for i in range(n):
        do_change = False
        if policy == "schedule" and i - last_change >= schedule_days * CYC_PER_DAY:
            do_change = True
        elif policy == "random" and i >= next_random:
            do_change = True
            next_random = i + int(rng.uniform(15, 48) * CYC_PER_DAY)
        elif policy == "callback":
            if pending is not None and i >= pending:
                do_change, pending = True, None
            if i - last_change > 75 * CYC_PER_DAY:      # hard safety cap
                do_change = True
        if do_change:
            bed.C = new_capacity()
            bed.reset()
            replaced[i] = True
            last_change = i
        t_out, b_out, f = bed.step(tol_in[i], ben_in[i])
        rows["tol_out_true"][i], rows["ben_out_true"][i], rows["fill"][i] = t_out, b_out, f
        since[i] = (i - last_change) / CYC_PER_H

        # --- sensor (one instrument, alternating lines) ---
        c = cal[i // CYC_PER_DAY]
        nz = 1.0
        off = 0.0
        for (s, e, kind, mag) in fault_spans:
            if s <= i < e:
                fault_kind[i] = kind
                if kind == "noise":
                    nz = 4.0
                else:
                    off = mag
        m["B0"][i] = c * ben_in[i] + rng.normal(0, SIG["benzene"] * nz)
        m["B1"][i] = c * b_out + off + rng.normal(0, SIG["benzene"] * nz)
        m["T0"][i] = c * tol_in[i] + rng.normal(0, SIG["toluene"] * nz)
        m["T1"][i] = c * t_out + 0.6 * off + rng.normal(0, SIG["toluene"] * nz)
        m["noise_ratio"][i] = nz * rng.uniform(0.85, 1.15)
        # hourly zero-air check through the P1 line (blank should read ~0)
        if i % CYC_PER_H == 0:
            m["zero_P1"][i] = off + rng.normal(0, SIG["benzene"] * nz)
        cum_t[i] = (0 if do_change or i == 0 else cum_t[i - 1]) + max(m["T0"][i] - m["T1"][i], 0)

        if policy == "callback" and pending is None and i % CYC_PER_H == CYC_PER_H - 1:
            if decide(m, cum_t, since, i):
                pending = i + response_h * CYC_PER_H
                req_flag[i] = True

    ts = pd.date_range("2026-01-04", periods=n, freq=f"{CYCLE_MIN}min")
    df = pd.DataFrame({
        "timestamp": ts, "bed_id": bed_id,
        "B0_ppb": m["B0"].round(2), "B1_ppb": m["B1"].round(2),
        "T0_ppb": m["T0"].round(2), "T1_ppb": m["T1"].round(2),
        "noise_ratio": m["noise_ratio"].round(2), "zero_P1_ppb": m["zero_P1"].round(2),
        "temperature_C": temp.round(1), "rh_percent": rh.round(1),
        "hours_since_change": since.round(2), "cum_toluene_removed": cum_t.round(0),
        "carbon_change_event": replaced, "replacement_requested": req_flag,
        "dilution_factor": DILUTION, "source_type": "SIMULATED",
        # answer key (never shown to models or the app)
        "truth_B0": ben_in.round(2), "truth_B1": rows["ben_out_true"].round(2),
        "truth_T0": tol_in.round(2), "truth_T1": rows["tol_out_true"].round(2),
        "truth_fill": rows["fill"].round(4), "truth_fault": fault_kind,
    })
    df["truth_rollup"] = df["truth_B1"] > df["truth_B0"] + 8.3
    return df


if __name__ == "__main__":
    d = simulate_bed("DEMO", 60, 1, policy="schedule", schedule_days=30)
    print(d[["truth_fill", "truth_B0", "truth_B1"]].describe())
    print("roll-up cycles:", int(d.truth_rollup.sum()),
          "max B1/B0:", float((d.truth_B1 / d.truth_B0).max().round(2)))
