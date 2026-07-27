from __future__ import annotations

from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABRICKS_ROOT = PROJECT_ROOT / "databricks"
sys.path.insert(0, str(DATABRICKS_ROOT / "src"))
