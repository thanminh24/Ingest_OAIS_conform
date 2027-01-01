"""
ImageMagick helpers for image normalization.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

from .cmd_runner import run_cmd
from .workspace import SipContext


def _container_path(ctx: SipContext, path: Path) -> str:
    return str(path).replace(str(ctx.sip_dir), "/sip")


def _identify_dimensions(ctx: SipContext, image: str, src: Path, log_path: Path) -> Optional[Tuple[int, int]]:
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--entrypoint",
        "magick",
        "-v",
        f"{ctx.sip_dir}:/sip:ro,z",
        image,
        "identify",
        "-format",
        "%w %h",
        _container_path(ctx, src),
    ]
    rc, output = run_cmd(cmd, log_path=log_path)
    if rc == 0:
        parts = output.strip().split()
        if len(parts) == 2:
            try:
                return int(parts[0]), int(parts[1])
            except Exception:
                return None
    return None


def convert_image(ctx: SipContext, image: str, input_path: Optional[Path] = None, output_path: Optional[Path] = None, log_suffix: str = "imagemagick") -> Dict[str, object]:
    """
    Convert an image to PDF using ImageMagick container.
    Returns a dict with exit_code, output_path, and parsed dimensions.
    """
    src = input_path if input_path else ctx.input_file
    out_path = output_path if output_path else ctx.output_file_base.with_suffix(".pdf")
    log_path = ctx.logs_dir / f"{log_suffix}.txt"

    dims = _identify_dimensions(ctx, image, src, log_path)

    cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--user",
        "0:0",
        "--entrypoint",
        "magick",
        "-v",
        f"{ctx.sip_dir}:/sip:Z",
        image,
        "convert",
        _container_path(ctx, src),
        _container_path(ctx, out_path),
    ]
    rc, output = run_cmd(cmd, log_path=log_path)
    print(f"[imagemagick] exit={rc}")
    return {"exit_code": rc, "output_path": str(out_path), "output": output, "dimensions": dims}
