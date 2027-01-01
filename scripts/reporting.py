"""
Reporting helpers for the pipeline.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict


def write_report(report_path: Path, report: Dict[str, object]) -> None:
    """Write the run report as pretty-printed JSON."""
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
