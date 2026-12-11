"""S6 Canon by audience: superseded on 2026-11-22 (no public canon) by T1, one canon. Runs checks/t1_canon.py."""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).with_name("t1_canon.py")), run_name="__main__")
