"""
Siegfried-based detection helper to classify files before normalization.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Optional

from .cmd_runner import run_cmd


def _classify_media_type(mime: Optional[str]) -> str:
    """Map mime type to coarse media_type."""
    if not mime:
        return "other"
    if mime == "application/pdf":
        return "pdf"
    if mime.startswith("image/"):
        return "image"
    if mime.startswith("video/"):
        return "video"
    return "other"


def detect_file(path: Path, *, sf_bin: str = "sf", sf_image: Optional[str] = None, log_path: Optional[Path] = None) -> Dict[str, object]:
    """
    Run Siegfried against a file and return media_type, mime, ext, and raw output.

    If sf_image is provided, the command runs inside docker with /input mount; otherwise
    it expects a local sf binary.
    """
    if not path.exists():
        raise FileNotFoundError(path)

    log_path = log_path or path.with_suffix(path.suffix + ".sf.log")
    cmd = [sf_bin, "-json", str(path)]
    if sf_image:
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "-v",
            f"{path.parent}:/input:ro,z",
            sf_image,
            "sf",
            "-json",
            f"/input/{path.name}",
        ]

    rc, output = run_cmd(cmd, log_path=log_path)
    media_type = "other"
    mime: Optional[str] = None
    ext: Optional[str] = None
    format_name: Optional[str] = None

    try:
        data = json.loads(output)
        files = data.get("files") or []
        if files and files[0].get("matches"):
            match = files[0]["matches"][0]
            mime = match.get("mime")
            format_name = match.get("format")
            extensions = match.get("extensions") or []
            if extensions:
                ext = extensions[0].lstrip(".")
        media_type = _classify_media_type(mime)
    except Exception:
        # Keep defaults on parse errors; caller can fall back to file suffix.
        pass

    if not ext:
        ext = path.suffix.lstrip(".").lower()

    return {
        "exit_code": rc,
        "output": output,
        "media_type": media_type,
        "mime": mime,
        "ext": ext,
        "format": format_name,
    }


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Detect media type using Siegfried (sf)")
    parser.add_argument("path", help="Path to file")
    parser.add_argument("--sf-bin", default="sf", help="sf binary to use (ignored if --sf-image provided)")
    parser.add_argument("--sf-image", default="", help="Optional docker image to run sf")
    parser.add_argument("--log", default="", help="Optional log path")
    args = parser.parse_args()
    target = Path(args.path).expanduser().resolve()
    result = detect_file(target, sf_bin=args.sf_bin, sf_image=args.sf_image or None, log_path=Path(args.log) if args.log else None)
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
