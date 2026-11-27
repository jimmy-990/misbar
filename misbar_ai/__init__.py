"""MISBAR AI layer (v5).

Everything here is built on REAL data or published equations:
  forecast.py     early warning + 6 h benzene forecast, trained on EPA 2024, tested on EPA 2025
  anomaly.py      anomaly detection (spike, drift, stuck/zero, ratio, missing, multivariate)
  breakthrough.py Yoon-Nelson carbon breakthrough (physics, fitted on the plant's own readings)
  engine_real.py  the MISBAR decision engine (KAUST sensor constants, RCER limits)
  whatif.py       what-if scenarios using the same equations
  advisor.py      root cause, recommendations, interpretation (rule tables, no free text)
  api.py          one JSON interface for the chatbot and the 3D story
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "ai_data")
MODEL_DIR = os.path.join(ROOT, "models")
RESULTS_DIR = os.path.join(ROOT, "ai_results")
