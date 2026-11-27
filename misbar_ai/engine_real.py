"""
MISBAR core engine (no training, no simulated data)
====================================================

One KAUST-type laser BTEX sensor alternates between two sample lines:
    P0 = before the air-treatment device      P1 = after it (to the stack)
Each line goes through a dilution module so ppm-level stack air reaches the
sensor at ppb level. All readings handed to this module are AT THE SENSOR,
in ppb. Stack concentration = sensor reading x dilution factor.

Every constant below comes from a published source or is a plain unit fact:
  * Detection limits at 10 s integration (LOD = 3 sigma):
        benzene 11.4 ppb, toluene 9.7 ppb
        Mhanna et al., Applied Optics 63 (2024) 2892-2899
  * Combined calibration uncertainty 3.76 % (authors' reply, EGUsphere-2023-514)
  * Carbon atoms per molecule: benzene C6H6 -> 6, toluene C7H8 -> 7
    (a flame-ionisation "total VOC" analyser responds roughly per carbon
    atom, which is why it cannot tell benzene from toluene: EPA Method 25A)

What the engine does for every 5-minute cycle and every hour:
  1. quality checks          -> is this reading trustworthy?
  2. removal efficiency      -> how much toluene / benzene the device removes
  3. benzene added?          -> is benzene AFTER > benzene BEFORE by more than
                                the sensor noise can explain (z-test)?
  4. totals-test emulation   -> what a totals (FID) test would conclude
  5. official limit         -> stack VOC (mg/m3) vs the plant's permit limit
  6. hourly status           -> GREEN / YELLOW / RED / INCONCLUSIVE
  7. case management         -> open, act, verify 24 h, close, escalate 72 h
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

# --------------------------------------------------------------------------
# Published sensor constants
# --------------------------------------------------------------------------
LOD_PPB = {"benzene": 11.4, "toluene": 9.7}      # 10-s LOD, 3 sigma  [KAUST]
REL_UNC = 0.0376                                  # calibration       [KAUST]
CARBON_ATOMS = {"benzene": 6, "toluene": 7}       # for the totals test
MOLAR_MASS = {"benzene": 78.11, "toluene": 92.14} # g/mol
MOLAR_VOLUME_25C = 24.45                          # L/mol at 25 C, 1 atm
# check: benzene 78.11/24.45 = 3.19 mg/m3 per ppm, same as NIOSH NPG

# --------------------------------------------------------------------------
# Official limits (from the regulations, not from MISBAR)
# --------------------------------------------------------------------------
# A) Stack / point-source limits. These are the ones MISBAR checks, because
#    MISBAR measures the gas leaving the device. The plant's own permit wins:
#    put its values in Settings. Defaults below are RCER-2015 (Jubail/Yanbu).
#    RCER-2025 may have tightened them: check the current text before use.
STACK_LIMITS = {
    "voc_total_mg_m3": {
        "value": 20.0,
        "applies_to": "sources emitting >100 g/h organic HAP (built after 1 Sep 2005)",
        "source": "Royal Commission Environmental Regulations RCER-2015 Vol I, Table 2B (General)",
        "url": "https://www.wkcgroup.com/wp-content/uploads/2020/08/RCER-2015-Volume-I-FINAL-July-2-2015.pdf",
    },
    "control_efficiency_min": {
        "value": 0.98,
        "applies_to": "combustion control devices for HAP during loading (clause 2.10.3b)",
        "source": "RCER-2015 Vol I",
        "url": "https://www.wkcgroup.com/wp-content/uploads/2020/08/RCER-2015-Volume-I-FINAL-July-2-2015.pdf",
    },
}
# B) Breathing-air limits. Reference ONLY: they apply to air people breathe,
#    not to stack gas, so MISBAR never compares stack readings with them.
WORKPLACE_LIMITS_PPM = {
    "OSHA_PEL_8h": 1.0, "OSHA_STEL_15min": 5.0,      # legally enforceable (US)
    "NIOSH_REL_10h": 0.1, "NIOSH_STEL_15min": 1.0,   # recommended
    "ACGIH_TLV_8h_2023": 0.02,                       # recommended, STEL removed
}
AMBIENT_LIMITS_UG_M3 = {"RCER_benzene_1h": 30.0, "RCER_benzene_annual": 3.0}


def ppb_to_mg_m3(ppb: float, compound: str) -> float:
    """Gas concentration ppb -> mg/m3 at 25 C, 1 atm."""
    return ppb / 1000.0 * MOLAR_MASS[compound] / MOLAR_VOLUME_25C

# --------------------------------------------------------------------------
# Operating settings (design choices, all editable, none are measurements)
# --------------------------------------------------------------------------
@dataclass
class Settings:
    dilution: float = 200.0          # stack ppm range -> sensor ppb range
    readings_per_line: int = 12      # 10-s readings per line per 5-min cycle
    z_added: float = 3.0             # benzene added if (B1-B0) > 3 sigma
    re_benzene_warn: float = 0.90    # yellow if benzene removal < 90 %
    totals_pass: float = 0.75        # totals test "passes" at >= 75 % removal
    noise_ratio_max: float = 2.0     # optical noise > 2x normal -> invalid
    zero_z_max: float = 3.0          # zero-air blank must read ~0
    red_hours_needed: int = 3        # red after 3 of the last 4 hours
    yellow_hours_needed: int = 2     # yellow after 2 consecutive hours
    verify_hours: int = 24           # green this long after action -> close
    escalate_hours: int = 72         # red unresolved this long -> regulator
    # official limits: copy from the plant's permit; None = not checked
    permit_voc_mg_m3: Optional[float] = STACK_LIMITS["voc_total_mg_m3"]["value"]
    permit_removal_min: Optional[float] = None   # e.g. 0.98 if the permit sets it


# --------------------------------------------------------------------------
# Uncertainty
# --------------------------------------------------------------------------
def sigma_reading(conc_ppb: float, compound: str, n: int) -> float:
    """1-sigma of the mean of n 10-s readings of one line."""
    noise = LOD_PPB[compound] / 3.0 / math.sqrt(n)
    return math.sqrt(noise ** 2 + (REL_UNC * conc_ppb) ** 2)


def sigma_difference(c_in: float, c_out: float, compound: str, n: int) -> float:
    """1-sigma of (out - in). Random noise adds from both lines; the
    calibration error is common to both lines (ONE sensor), so it only
    scales the difference itself."""
    noise = LOD_PPB[compound] / 3.0 / math.sqrt(n)
    return math.sqrt(2 * noise ** 2 + (REL_UNC * abs(c_out - c_in)) ** 2)


# --------------------------------------------------------------------------
# One cycle
# --------------------------------------------------------------------------
@dataclass
class Cycle:
    time: datetime
    B0: float            # benzene before the device, ppb at sensor
    B1: float            # benzene after the device
    T0: float            # toluene before
    T1: float            # toluene after
    noise_ratio: float = 1.0          # optical noise vs normal (from sensor)
    zero_P1: Optional[float] = None   # zero-air blank through P1, if run


def removal(c_in: float, c_out: float) -> Optional[float]:
    if c_in <= 0:
        return None
    return 1.0 - c_out / c_in


def totals_ppmC(benzene_ppb: float, toluene_ppb: float, dilution: float) -> float:
    """Total carbon a FID 'total VOC' analyser would see at the stack, ppmC."""
    stack_b = benzene_ppb * dilution / 1000.0
    stack_t = toluene_ppb * dilution / 1000.0
    return CARBON_ATOMS["benzene"] * stack_b + CARBON_ATOMS["toluene"] * stack_t


def evaluate_cycle(c: Cycle, s: Settings = Settings()) -> dict:
    n = s.readings_per_line
    flags = []
    # 1. quality
    if c.noise_ratio > s.noise_ratio_max:
        flags.append("noisy_optics")
    if c.zero_P1 is not None:
        sz = sigma_reading(0.0, "benzene", n)
        if abs(c.zero_P1) > s.zero_z_max * sz:
            flags.append("P1_line_contaminated")
    for name, v in (("B0", c.B0), ("B1", c.B1), ("T0", c.T0), ("T1", c.T1)):
        if v is None or math.isnan(v):
            flags.append(f"{name}_missing")
        elif v < -3 * sigma_reading(0.0, "benzene" if name[0] == "B" else "toluene", n):
            flags.append(f"{name}_negative")
    valid = not flags

    # 2. removal efficiencies
    re_t = removal(c.T0, c.T1)
    re_b = removal(c.B0, c.B1)

    # 3. benzene added by the device?
    sd = sigma_difference(c.B0, c.B1, "benzene", n)
    z = (c.B1 - c.B0) / sd

    # 4. what a totals test would say
    tin = totals_ppmC(c.B0, c.T0, s.dilution)
    tout = totals_ppmC(c.B1, c.T1, s.dilution)
    totals_red = removal(tin, tout)

    # 5. official stack limit. Benzene + toluene is only PART of total VOC,
    #    so this is a lower bound: above it means the permit is surely exceeded.
    b_out_mg = ppb_to_mg_m3(c.B1 * s.dilution, "benzene")
    voc_out_mg = b_out_mg + ppb_to_mg_m3(c.T1 * s.dilution, "toluene")
    over_permit = (valid and s.permit_voc_mg_m3 is not None
                   and voc_out_mg > s.permit_voc_mg_m3)

    return {
        "time": c.time, "valid": valid, "flags": flags,
        "removal_toluene": re_t, "removal_benzene": re_b,
        "benzene_out_over_in": (c.B1 / c.B0) if c.B0 > 0 else None,
        "benzene_delta_ppb": c.B1 - c.B0, "benzene_delta_sigma": sd, "z": z,
        "benzene_added": valid and z > s.z_added,
        "stack_benzene_in_ppm": c.B0 * s.dilution / 1000,
        "stack_benzene_out_ppm": c.B1 * s.dilution / 1000,
        "totals_in_ppmC": tin, "totals_out_ppmC": tout,
        "totals_reduction": totals_red,
        "totals_test_says_pass": totals_red is not None and totals_red >= s.totals_pass,
        "stack_benzene_out_mg_m3": b_out_mg,
        "stack_voc_out_mg_m3_min": voc_out_mg,
        "over_permit_limit": over_permit,
    }


# --------------------------------------------------------------------------
# One hour (12 cycles) -> status
# --------------------------------------------------------------------------
def evaluate_hour(results: list[dict], s: Settings = Settings()) -> dict:
    ok = [r for r in results if r["valid"]]
    if len(ok) < max(1, len(results) // 2):
        return {"status": "INCONCLUSIVE", "reason": "more than half the cycles failed quality checks",
                "valid_cycles": len(ok)}
    k = len(ok)
    # hourly mean difference: noise shrinks with sqrt(k)
    d = sum(r["benzene_delta_ppb"] for r in ok) / k
    sd = math.sqrt(sum(r["benzene_delta_sigma"] ** 2 for r in ok)) / k
    z = d / sd
    re_b = [r["removal_benzene"] for r in ok if r["removal_benzene"] is not None]
    re_b = sum(re_b) / len(re_b) if re_b else None
    added = z > s.z_added
    warn = s.re_benzene_warn if s.permit_removal_min is None else max(s.re_benzene_warn, s.permit_removal_min)
    weak = re_b is not None and re_b < warn
    voc = sum(r["stack_voc_out_mg_m3_min"] for r in ok) / k
    over = s.permit_voc_mg_m3 is not None and voc > s.permit_voc_mg_m3
    hint = "added" if added else ("over_limit" if over else ("weak" if weak else "ok"))
    return {"status_hint": hint,
            "stack_voc_out_mg_m3_min": voc, "over_permit_limit": over,
            "z_hour": z, "removal_benzene": re_b, "valid_cycles": k,
            "totals_test_says_pass": all(r["totals_test_says_pass"] for r in ok)}


# --------------------------------------------------------------------------
# Streaming monitor with case management
# --------------------------------------------------------------------------
@dataclass
class Case:
    opened: datetime
    level: str
    cause: str
    action_logged: Optional[datetime] = None
    closed: Optional[datetime] = None
    escalated: Optional[datetime] = None
    log: list = field(default_factory=list)


class MisbarMonitor:
    """Feed it hourly results in time order; it keeps the status and the case."""

    def __init__(self, settings: Settings = Settings()):
        self.s = settings
        self.hours: list[dict] = []
        self.status = "GREEN"
        self.case: Optional[Case] = None
        self.closed_cases: list[Case] = []
        self.green_streak = 0

    def push_hour(self, t: datetime, hour: dict, ai_risk: Optional[float] = None,
                  ai_threshold: float = 0.5) -> str:
        self.hours.append(hour)
        last4 = [h.get("status_hint") for h in self.hours[-4:]]
        lastY = [h.get("status_hint") for h in self.hours[-self.s.yellow_hours_needed:]]

        if hour.get("status") == "INCONCLUSIVE":
            new = "INCONCLUSIVE"
        elif sum(x in ("added", "over_limit") for x in last4) >= self.s.red_hours_needed:
            new = "RED"
        elif (len(lastY) == self.s.yellow_hours_needed and all(x in ("weak", "added", "over_limit") for x in lastY)) \
                or (ai_risk is not None and ai_risk >= ai_threshold):
            new = "YELLOW"
        else:
            new = "GREEN"
        self.status = new
        self._update_case(t, new, hour, ai_risk)
        return new

    def _cause(self, hour: dict, ai_risk) -> str:
        if hour.get("status_hint") == "added":
            return "benzene after the device exceeds benzene before it (roll-up or incomplete reaction)"
        if hour.get("status_hint") == "over_limit":
            return (f"stack VOC >= {hour['stack_voc_out_mg_m3_min']:.1f} mg/m3, above the permit limit "
                    f"{self.s.permit_voc_mg_m3} mg/m3")
        if hour.get("status_hint") == "weak":
            return "benzene removal falling (carbon approaching saturation or weak UV)"
        if ai_risk is not None:
            return f"AI early warning (risk {ai_risk:.2f})"
        return "unspecified"

    def log_action(self, t: datetime, what: str):
        if self.case:
            self.case.action_logged = t
            self.case.log.append((t, "action", what))

    def _update_case(self, t, status, hour, ai_risk):
        if status in ("YELLOW", "RED"):
            self.green_streak = 0
            if self.case is None:
                self.case = Case(opened=t, level=status, cause=self._cause(hour, ai_risk))
                self.case.log.append((t, "opened", self.case.cause))
            elif status == "RED" and self.case.level != "RED":
                self.case.level = "RED"
                self.case.log.append((t, "upgraded", "RED"))
            if (self.case.level == "RED" and self.case.escalated is None
                    and t - self.case.opened >= timedelta(hours=self.s.escalate_hours)):
                self.case.escalated = t
                self.case.log.append((t, "escalated", "unresolved 72 h -> regulator"))
        elif status == "GREEN" and self.case is not None:
            self.green_streak += 1
            if self.case.action_logged and self.green_streak >= self.s.verify_hours:
                self.case.closed = t
                self.case.log.append((t, "closed", "24 h green after action"))
                self.closed_cases.append(self.case)
                self.case = None
                self.green_streak = 0
