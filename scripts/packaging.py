"""
Packaging helpers for OAIS archive (7z).
"""

from __future__ import annotations

from pathlib import Path
from typing import Tuple

from .cmd_runner import run_cmd


def archive_sip(sip_dir: Path, archive_root: Path, sip_name: str, zip_image: str = "alpine:latest") -> Tuple[Path, int]:
    """
    Create a 7z archive of sip_dir into archive_root/sip_name.7z using a container with p7zip.
    Returns (archive_path, exit_code).
    """
    archive_root.mkdir(parents=True, exist_ok=True)
    archive_path = archive_root / f"{sip_name}.7z"
    # Ensure p7zip present; using alpine with apk add p7zip per run (cached layers).
    cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{sip_dir.parent}:/work:Z",
        "-v",
        f"{archive_root}:/out:Z",
        zip_image,
        "sh",
        "-c",
        "apk add --no-cache p7zip >/dev/null && 7z a /out/{name}.7z /work/{dir_name} >/dev/null".format(
            name=sip_name, dir_name=sip_dir.name
        ),
    ]
    rc, _ = run_cmd(cmd, log_path=sip_dir / "logs" / "archive.txt")
    return archive_path, rc
