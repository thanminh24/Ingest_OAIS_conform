"""
ClamAV-related helpers for the pipeline.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from .cmd_runner import run_cmd
from .workspace import SipContext


def ensure_clamav_db(compose_file: Path, logs_dir: Path) -> None:
    """Ensure freshclam is running and the DB volume is populated."""
    log_path = logs_dir / "clamav-compose.txt"
    rc, _ = run_cmd(["docker", "compose", "-f", str(compose_file), "up", "-d"], log_path=log_path)
    print(f"[clamav-compose] exit={rc}")
    if rc != 0:
        raise RuntimeError("Failed to start ClamAV DB updater (docker compose up -d).")


def clamav_scan(
    ctx: SipContext,
    clamav_db_volume: str,
    clamav_image: str,
    input_path: Optional[Path] = None,
    log_suffix: str = "clamscan",
) -> Dict[str, object]:
    """
    Run clamscan against a target file using the provided DB volume.
    Returns a dict with status, exit_code, and command output.
    """
    target = input_path if input_path else ctx.input_file
    log_path = ctx.logs_dir / f"{log_suffix}.txt"
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "-v",
        f"{clamav_db_volume}:/var/lib/clamav",
        "-v",
        f"{ctx.sip_dir}:/sip:ro,z",
        clamav_image,
        "clamscan",
        "--infected",
        "--no-summary",
        str(target).replace(str(ctx.sip_dir), "/sip"),
    ]
    rc, output = run_cmd(cmd, log_path=log_path)
    if rc == 0:
        status = "clean"
    elif rc == 1:
        status = "infected"
    else:
        status = "error"
    print(f"[clamav] status={status} exit={rc}")
    return {"status": status, "exit_code": rc, "output": output}
