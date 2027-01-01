"""
Command runner helpers used across the pipeline.
"""

from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO 8601 format."""
    return datetime.now(timezone.utc).isoformat()


def run_cmd(
    cmd: List[str],
    *,
    log_path: Path,
    cwd: Optional[Path] = None,
    env: Optional[Dict[str, str]] = None,
) -> Tuple[int, str]:
    """
    Run an external command (no shell), capture stdout/stderr, write to log, and echo to console.
    Returns (exit_code, combined_output).
    """
    cmd_display = [str(part) for part in cmd]
    header = f"\n--- {utc_now_iso()} RUN: {' '.join(cmd_display)}\n"
    print(header.strip())
    process = subprocess.run(
        cmd_display,
        cwd=str(cwd) if cwd else None,
        env={**os.environ, **env} if env else None,
        capture_output=True,
        text=False,
    )
    output_bytes = (process.stdout or b"") + (process.stderr or b"")
    output = output_bytes.decode("utf-8", errors="replace")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as log_file:
        log_file.write(header)
        log_file.write(output)
    if output:
        print(output.rstrip())
    return process.returncode, output
