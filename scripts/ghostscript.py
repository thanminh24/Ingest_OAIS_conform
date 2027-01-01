"""
Ghostscript-related helpers for PDF normalization.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from .cmd_runner import run_cmd
from .workspace import SipContext


def _extract_pages(output: str) -> Optional[int]:
    """Best-effort extraction of page count from Ghostscript log."""
    for line in output.splitlines():
        line = line.strip()
        if "Processing pages" in line and "through" in line:
            parts = line.split("through")
            try:
                return int(parts[1].strip().strip("."))
            except Exception:
                continue
    return None


def ghostscript_normalize_pdfa(ctx: SipContext, gs_image: str, input_path: Path | None = None, output_base: Path | None = None, log_suffix: str = "ghostscript") -> Dict[str, object]:
    """
    Normalize the SIP input PDF to PDF/A-like output using Ghostscript in a container.
    Returns a dict with exit_code, output_path, and command output.
    """
    src = input_path if input_path else ctx.input_file
    out_base = output_base if output_base else ctx.output_file_base
    log_path = ctx.logs_dir / f"{log_suffix}.txt"
    out_pdf = Path(str(out_base) + ".pdf")
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--user",
        "0:0",
        "-v",
        f"{ctx.sip_dir}:/sip:Z",
        gs_image,
        "-dBATCH",
        "-dNOPAUSE",
        "-sDEVICE=pdfwrite",
        "-dPDFA=2",
        "-dPDFACompatibilityPolicy=1",
        "-sOutputFile=/sip/normalized/" + out_pdf.name,
        str(src).replace(str(ctx.sip_dir), "/sip"),
    ]
    rc, output = run_cmd(cmd, log_path=log_path)
    print(f"[ghostscript] exit={rc}")
    pages = _extract_pages(output)
    return {"exit_code": rc, "output_path": str(out_pdf), "output": output, "pages": pages}
