"""
MISBAR carbon-saturation forecast (physics model, no training data needed)
==========================================================================

Yoon-Nelson breakthrough model, a standard model for gas adsorption on a
fixed bed of activated carbon:

        C_out / C_in = 1 / (1 + exp(k * (tau - t)))

    t    : time since the carbon was changed (h)
    tau  : time when the outlet reaches 50 % of the inlet (h)
    k    : steepness of the breakthrough front (1/h)

Taking logs gives a straight line, so it can be fitted on the readings the
sensor has collected so far, with no training data:

        ln( r / (1 - r) ) = k * t - k * tau        r = C_out / C_in

MISBAR fits the line on the benzene ratio B1/B0 as soon as a few hours sit
above the sensor noise, then predicts when benzene removal will drop below
the target (for example r = 0.10, i.e. 90 % removal) and when the outlet
will reach the inlet (r -> 1, where roll-up begins).

Validating it needs a REAL breakthrough curve (time, C_in, C_out), e.g.
digitised from a published fixed-bed experiment:
        python breakthrough.py my_curve.csv
The CSV needs the columns  t_h, c_in, c_out  (any concentration unit).
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass

import numpy as np


@dataclass
class Fit:
    k: float
    tau: float
    n_points: int
    r2: float

    def ratio_at(self, t: float) -> float:
        return 1.0 / (1.0 + math.exp(self.k * (self.tau - t)))

    def time_to(self, ratio: float) -> float:
        """time (h since carbon change) when C_out/C_in reaches `ratio`"""
        ratio = min(max(ratio, 1e-6), 1 - 1e-6)
        return self.tau + math.log(ratio / (1 - ratio)) / self.k


def fit_yoon_nelson(t_h, ratio, r_min=0.02, r_max=0.98, min_points=4) -> Fit | None:
    """Linearised least squares on the points inside (r_min, r_max)."""
    t = np.asarray(t_h, float)
    r = np.asarray(ratio, float)
    m = np.isfinite(t) & np.isfinite(r) & (r > r_min) & (r < r_max)
    if m.sum() < min_points:
        return None
    x, yv = t[m], np.log(r[m] / (1 - r[m]))
    A = np.vstack([x, np.ones_like(x)]).T
    (slope, icpt), *_ = np.linalg.lstsq(A, yv, rcond=None)
    if slope <= 0:
        return None
    pred = slope * x + icpt
    ss_res = float(((yv - pred) ** 2).sum())
    ss_tot = float(((yv - yv.mean()) ** 2).sum()) or 1e-12
    return Fit(k=float(slope), tau=float(-icpt / slope), n_points=int(m.sum()), r2=1 - ss_res / ss_tot)


def online_backtest(t_h, c_in, c_out, target_ratio=0.10, min_points=4):
    """Replay a real curve hour by hour, as MISBAR would see it, and record
    how the predicted time-to-target converges on the true time."""
    t = np.asarray(t_h, float)
    r = np.asarray(c_out, float) / np.asarray(c_in, float)
    true_cross = next((ti for ti, ri in zip(t, r) if ri >= target_ratio), None)
    out = []
    for i in range(len(t)):
        f = fit_yoon_nelson(t[: i + 1], r[: i + 1], min_points=min_points)
        if f is not None:
            out.append({"t_now": float(t[i]), "predicted_cross_h": f.time_to(target_ratio),
                        "true_cross_h": true_cross})
    return out, true_cross


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)
    import pandas as pd
    d = pd.read_csv(sys.argv[1])
    rows, truth = online_backtest(d["t_h"], d["c_in"], d["c_out"])
    print(f"true time to 10 % breakthrough: {truth} h")
    for r in rows:
        if truth is None or r["t_now"] < truth:
            err = None if truth is None else r["predicted_cross_h"] - truth
            print(f"at t = {r['t_now']:.1f} h, predicted {r['predicted_cross_h']:.1f} h, error {err}")
