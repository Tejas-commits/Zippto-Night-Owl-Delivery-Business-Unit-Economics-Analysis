"""Single-command end-to-end reproduction script for Zippto Night Owl.

Runs every analytical stage cleanly from the untouched raw CSVs in the repo root:
  1. M1 Cleaning & Parquet exports        (src.pipeline)
  2. M2 Unit economics & store-night spine (src.unit_economics)
  3. M3 Q1-Q12 reproducible SQL table      (src.questions)
  4. M4 Free-delivery experiment readout   (src.experiment)
  5. Bonus A Daytime halo causal DiD       (src.bonus_did)
  6. Bonus B 4-week night demand forecast  (src.bonus_forecast)
  7. High-DPI PNG chart exports            (src.charts)
  8. M6 1-page CFO memo & full report PDFs (src.report_builder)
"""

from __future__ import annotations

import subprocess
import sys
import time

STAGES = [
    ("M1 Cleaning Pipeline", "src.pipeline"),
    ("M2 Unit Economics & Spine", "src.unit_economics"),
    ("M3 Q1-Q12 Answer Table", "src.questions"),
    ("M4 Experiment Readout", "src.experiment"),
    ("Bonus A Daytime Halo DiD", "src.bonus_did"),
    ("Bonus B 4-Week Forecast", "src.bonus_forecast"),
    ("Chart PNG Exports", "src.charts"),
    ("M6 CFO Memo & Full Report PDFs", "src.report_builder"),
]


def main() -> None:
    t0 = time.perf_counter()
    for idx, (label, module_name) in enumerate(STAGES, start=1):
        print(f"\n[{idx}/{len(STAGES)}] {label} ({module_name}) ...")
        stage_start = time.perf_counter()
        result = subprocess.run([sys.executable, "-m", module_name], check=False)
        if result.returncode != 0:
            print(f"FAILED at stage {idx}: {label} (exit code {result.returncode})")
            sys.exit(result.returncode)
        print(f"    OK ({time.perf_counter() - stage_start:.1f}s)")
    print(f"\nALL {len(STAGES)} STAGES COMPLETED CLEANLY in {time.perf_counter() - t0:.1f}s.")


if __name__ == "__main__":
    main()
