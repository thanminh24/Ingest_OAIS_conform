"""
Batch ingestion: chunk files, run per-SIP processing.
"""

from __future__ import annotations

import math
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List

SUPPORTED_EXTS = {
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
    ".gif",
    ".bmp",
    ".mp4",
    ".mov",
    ".mkv",
    ".avi",
}


def generate_case_id(prefix: str = "A01") -> str:
    """Generate case_id: PREFIX_YYYYMMDD_<6 random digits>."""
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    rand = f"{random.randint(0, 999999):06d}"
    return f"{prefix}_{today}_{rand}"


def find_media_files(ingest_dir: Path) -> List[Path]:
    """Return sorted list of supported files under ingest_dir (non-recursive)."""
    return sorted(p for p in ingest_dir.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS)


def find_pdfs(ingest_dir: Path) -> List[Path]:
    """Backward-compatible wrapper for legacy callers (PDF-only)."""
    return [p for p in find_media_files(ingest_dir) if p.suffix.lower() == ".pdf"]


def chunk_items(items: List[Path], size: int) -> Iterable[List[Path]]:
    """Yield chunks of given size."""
    for i in range(0, len(items), size):
        yield items[i : i + size]


def sip_batch_name(prefix: str, batch_idx: int, total_batches: int) -> str:
    """Generate a human-readable SIP name."""
    width = int(math.log10(total_batches)) + 1 if total_batches > 0 else 1
    return f"{prefix}_{batch_idx:0{width}d}"
