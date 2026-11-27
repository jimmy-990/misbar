# MISBAR — project summary in English
Source: the team's pitch deck (Qafathon 2026, technology track, team GVT-2026-0244) and the v5 AI document.

## Idea
MISBAR continuously verifies that vapor-treatment devices in factories do not release more benzene (a Group 1 carcinogen) than they take in, and warns the plant before workers and nearby neighborhoods are harmed.
"Everyone measures how much pollutant was removed… we measure what came out instead."

## Problem
Today's stack test (EPA Method 25A, FID) measures total VOCs only. An activated-carbon filter near saturation can push out benzene (roll-up) and a weak-UV PCO unit can turn toluene into benzene, while the total-VOC test still says "pass".

## How it works
One KAUST laser sensor samples the air before (P0) and after (P1) the treatment device every 5 minutes (2 minutes each side, one reading every 10 seconds). Detection limit 11.4 ppb benzene in 10 s, calibration error 3.76 %, 5 cm cell with a ~139 m optical path, samples diluted 200× (Mhanna et al., Applied Optics 2024).
The platform compares benzene before and after, AI forecasts problems and time left, alerts go to the plant and to ETMA, then MISBAR monitors 24 h to verify the fix. Green = healthy, yellow = early warning, red = emitting benzene.

## AI results (real EPA data: trained on 2024, tested on 2025)
- New benzene rise within 3 h: ROC-AUC 0.871 (simple baseline 0.846); 6 h: 0.816 (0.797); 12 h: 0.777 (0.733); 6-hour forecast error 0.20 ppb (baseline 0.31).
- Hour-by-hour replay of 2025: warned before 85 % of 93 real episodes, median lead 5 h, 3.5 false warnings per week (baseline 82 %, random 67 %).
- Anomaly detection on planted cases: gradual rise 100 %, stuck reading 100 %, missing data 100 %, unusual benzene/toluene ratio 85 %, sudden spike 70 %; false-alarm rate 3.2 % on real 2025 hours.
- Honest limits: the EPA station measures outdoor air, so it proves the method works on real benzene readings, not MISBAR's accuracy inside a plant. Device MSB-001 readings in the demo are simulated.

## Implementation and cost (estimates)
- Pilot: 3-month lab trial, then a 6-month pilot with ETMA and three factories, then scale through the association.
- Setup for 3 factories and the platform: 15,000–32,000 SAR one-time; operations 6,000–12,000 SAR per year; each factory 2,000–4,000 SAR per year.
- KAUST sensor not included: estimated 150,000–250,000 SAR per unit (price unpublished), requested on loan through the partnership.
- Plants save about 100,000 SAR per filter per year in simulation versus cautious 14-day carbon changes.
- All MISBAR performance numbers in the deck come from team simulation, not a field trial.

## ETMA
Environmental Technology & Management Association: a non-profit professional association in the Eastern Province and the Saudi section of the Air & Waste Management Association; proposed as the neutral party that follows every case until closed. MISBAR is not a regulator.

## Team
ريماس القحطاني، فاطمة الزاير، أبرار المهري، جواهر المسلمي، فاطمة الباشا (names kept in Arabic as written by the team) — Imam Abdulrahman Bin Faisal University and King Fahad Military Medical Complex (AI, computer science, clinical nutrition; roles: programming, AI, presentation).
