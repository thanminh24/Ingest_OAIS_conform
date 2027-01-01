"""
Helpers to parse METS and verify checksums for SIP/AIP packages.
"""

from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class MetsFile:
    """Represents a file entry from METS fileSec."""

    id: str
    href: str
    checksum: str
    checksum_type: str
    size: Optional[int]
    use: str

    def absolute_path(self, base_dir: Path) -> Path:
        return (base_dir / self.href).resolve()


def parse_mets(mets_path: Path) -> List[MetsFile]:
    """Parse a METS.xml and return all file entries with metadata."""
    tree = ET.parse(mets_path)
    root = tree.getroot()
    ns = {"mets": "http://www.loc.gov/METS/"}
    files: List[MetsFile] = []

    # fileGrp@USE gives us the logical grouping; propagate it to children.
    for filegrp in root.findall(".//mets:fileGrp", ns):
        use = filegrp.attrib.get("USE", "")
        for f in filegrp.findall("mets:file", ns):
            file_id = f.attrib.get("ID", "")
            checksum = f.attrib.get("CHECKSUM", "")
            checksum_type = f.attrib.get("CHECKSUMTYPE", "")
            size_attr = f.attrib.get("SIZE", None)
            size = int(size_attr) if size_attr is not None else None
            flocat = f.find("mets:FLocat", ns)
            if flocat is None:
                continue
            href = flocat.attrib.get("{http://www.w3.org/1999/xlink}href", "")
            files.append(
                MetsFile(
                    id=file_id,
                    href=href,
                    checksum=checksum,
                    checksum_type=checksum_type,
                    size=size,
                    use=use,
                )
            )
    return files


def compute_checksum(path: Path, alg: str) -> str:
    """Compute a checksum for a file; supports SHA-256 and SHA-1, default SHA-256."""
    algo = alg.lower() if alg else "sha-256"
    if algo in {"sha-256", "sha256"}:
        h = hashlib.sha256()
    elif algo in {"sha-1", "sha1"}:
        h = hashlib.sha1()
    else:
        raise ValueError(f"Unsupported checksum type: {alg}")
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(8192), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def verify_mets_files(base_dir: Path, files: List[MetsFile]) -> List[Dict[str, object]]:
    """
    Verify all METS files exist and match checksums.

    Returns a list of result dicts: {href, ok, expected, actual, missing, use}
    """
    results: List[Dict[str, object]] = []
    for mf in files:
        record: Dict[str, object] = {"href": mf.href, "use": mf.use, "expected": mf.checksum}
        target = mf.absolute_path(base_dir)
        if not target.exists():
            record.update({"ok": False, "missing": True, "actual": None})
        else:
            actual = compute_checksum(target, mf.checksum_type or "sha-256")
            record.update({"ok": actual == mf.checksum, "missing": False, "actual": actual})
        results.append(record)
    return results
