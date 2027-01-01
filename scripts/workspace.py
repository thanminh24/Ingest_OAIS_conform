"""
Workspace and SIP context management.
"""

from __future__ import annotations

import hashlib
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class SipContext:
    """Holds paths and identifiers for a SIP workspace."""

    sip_uuid: str
    sip_name: str
    sip_dir: Path
    objects_dir: Path
    logs_dir: Path
    normalized_dir: Path
    quarantine_dir: Path
    file_uuid: str
    input_file: Path
    output_file_base: Path  # extensionless base, append .pdf/.mp4/.pdf for outputs


def sha256_file(path: Path) -> str:
    """Compute the SHA-256 hash of a file."""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def create_sip_workspace(sip_name: str, out_root: Path) -> SipContext:
    """
    Create a SIP-like workspace under out_root and return its context.
    The normalized directory is world-writable to allow container writes.
    """
    sip_uuid = str(uuid.uuid4())
    file_uuid = str(uuid.uuid4())

    out_root.mkdir(parents=True, exist_ok=True)
    # Use sip_out_<name> to mirror reference SIP naming; append UUID for uniqueness.
    sip_dir = out_root / f"sip_out_{sip_name}_{sip_uuid}"
    sip_dir.mkdir(parents=True, exist_ok=False)

    objects_dir = sip_dir / "objects"
    logs_dir = sip_dir / "logs"
    normalized_dir = sip_dir / "normalized"
    quarantine_dir = sip_dir / "quarantine"

    for folder in (objects_dir, logs_dir, normalized_dir, quarantine_dir):
        folder.mkdir(parents=True, exist_ok=True)
    normalized_dir.chmod(0o777)

    input_file = objects_dir / "source.bin"
    output_file_base = normalized_dir / file_uuid

    return SipContext(
        sip_uuid=sip_uuid,
        sip_name=sip_name,
        sip_dir=sip_dir,
        objects_dir=objects_dir,
        logs_dir=logs_dir,
        normalized_dir=normalized_dir,
        quarantine_dir=quarantine_dir,
        file_uuid=file_uuid,
        input_file=input_file,
        output_file_base=output_file_base,
    )


def transfer_into_sip(source: Path, ctx: SipContext, *, target_name: Optional[str] = None) -> Path:
    """Copy the source file into the SIP objects directory, preserving name by default."""
    dest_name = target_name or source.name
    dest = ctx.objects_dir / dest_name
    shutil.copy2(source, dest)
    ctx.input_file = dest
    return dest
