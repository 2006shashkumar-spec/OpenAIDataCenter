"""Run the Phase 5 honest chronological evaluation on labelled synthetic data.

Usage (from OpsGenie-Lite root):
    python -m scripts.run_evaluation
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.ml.evaluation import run_honest_evaluation  # noqa: E402


def main() -> int:
    report = run_honest_evaluation(seed=42)
    print(json.dumps(report, indent=2))
    out = ROOT / "datasets" / "evaluation_report.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved report to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
