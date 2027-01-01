#!/usr/bin/env python3
"""
AIP pipeline entrypoint (Fixty deferred).

Flow:
- ingest a SIP folder or zip into the workspace
- parse & verify METS checksums
- identify + verify (Siegfried/DROID) via FPR
- normalize (PDF -> TIFF via Ghostscript; TIFF passthrough) via FPR
- assemble AIP_<CASE> tree and mets
- package to OAIS archive and index to ES/PG
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import psycopg2

from scripts.fpr import fetch_normalize, render_command
from scripts.index_es import index_documents
from scripts.mets_parser import MetsFile, compute_checksum, parse_mets, verify_mets_files
from scripts.packaging import archive_sip
from scripts.db_store import ensure_schema, insert_package


@dataclass
class FileResult:
    href: str
    format: str
    puid: str
    identify_output: str
    verify_output: str
    normalize_output: str
    validate_output: str
    normalized_path: Path
    normalized_checksum: str
    source_checksum: str
    status: str


def extract_if_needed(path: Path, work_root: Path) -> Path:
    """Extract a zip to temp, or copy a folder to temp."""
    if path.is_dir():
        dest = work_root / path.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(path, dest)
        return dest
    if zipfile.is_zipfile(path):
        dest = work_root / path.stem
        dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "r") as zf:
            zf.extractall(dest)
        return dest
    raise ValueError(f"Unsupported input type: {path}")


def run_command(cmd_str: str) -> subprocess.CompletedProcess:
    """Run a command string (shlex split) capturing output."""
    parts = shlex.split(cmd_str)
    proc = subprocess.run(parts, capture_output=True, text=True)
    return proc


def case_from_name(path: Path) -> str:
    name = path.name
    if name.startswith("sip_out_"):
        return name.replace("sip_out_", "", 1)
    return name


def collect_data_files(mets_files: List[MetsFile]) -> List[MetsFile]:
    """Pick files under representations/rep1/data or USE containing Data (pdf/tif)."""
    data = []
    for mf in mets_files:
        href_lower = mf.href.lower()
        use_lower = mf.use.lower()
        if "/data/" in href_lower or use_lower == "data":
            if href_lower.endswith((".pdf", ".tif", ".tiff")):
                data.append(mf)
    return data


def build_aip_tree(
    sip_dir: Path,
    case_id: str,
    normalized: List[FileResult],
    out_root: Path,
) -> Path:
    """Assemble AIP_<CASE> directory with normalized data and copied metadata/docs."""
    aip_dir = out_root / f"AIP_{case_id}"
    if aip_dir.exists():
        shutil.rmtree(aip_dir)
    # Copy schemas and documentation
    for rel in ["schemas", "documentation"]:
        src = sip_dir / rel
        if src.exists():
            shutil.copytree(src, aip_dir / rel)
    # Descriptive metadata: copy EAD and EAD_doc (both package-level and rep-level)
    desc_dest = aip_dir / "representations" / "rep1" / "metadata" / "descriptive"
    desc_dest.mkdir(parents=True, exist_ok=True)
    for desc_src in [
        sip_dir / "metadata" / "descriptive",
        sip_dir / "representations" / "rep1" / "metadata" / "descriptive",
    ]:
        if desc_src.exists():
            for item in desc_src.iterdir():
                if item.is_file():
                    shutil.copy2(item, desc_dest / item.name)
    # Normalized data
    data_dest = aip_dir / "representations" / "rep1" / "data"
    data_dest.mkdir(parents=True, exist_ok=True)
    for fr in normalized:
        shutil.copy2(fr.normalized_path, data_dest / fr.normalized_path.name)
    # Preservation/technical placeholders + simple PREMIS/format IDs
    preservation_dir = aip_dir / "representations" / "rep1" / "metadata" / "preservation"
    preservation_dir.mkdir(parents=True, exist_ok=True)
    tech_dir = aip_dir / "representations" / "rep1" / "metadata" / "technical"
    tool_out_dir = tech_dir / "tool_outputs"
    tool_out_dir.mkdir(parents=True, exist_ok=True)
    # Representation info
    repinfo_schemas = aip_dir / "representations" / "rep1" / "representation_info" / "schemas"
    repinfo_schemas.mkdir(parents=True, exist_ok=True)
    schemas_src = sip_dir / "schemas"
    if schemas_src.exists():
        for item in schemas_src.iterdir():
            if item.is_file():
                shutil.copy2(item, repinfo_schemas / item.name)
    (repinfo_schemas.parent / "README_repinfo.md").write_text(
        "Representation schemas copied from SIP.\n", encoding="utf-8"
    )
    # Identifier
    (aip_dir / "aip_identifier.json").write_text(
        json.dumps({"identifier": case_id, "status": "completed"}, indent=2), encoding="utf-8"
    )

    # PREMIS stubs
    def write_stub(path: Path, root_name: str, content: str) -> None:
        path.write_text(f"<{root_name}>{content}</{root_name}>", encoding="utf-8")

    write_stub(preservation_dir / "premis_objects.xml", "premis_objects", f"<object>{case_id}</object>")
    write_stub(
        preservation_dir / "premis_events.xml",
        "premis_events",
        "<event type='ingest'/><event type='normalize'/>",
    )
    write_stub(preservation_dir / "premis_agents.xml", "premis_agents", "<agent>pipeline</agent>")
    write_stub(preservation_dir / "premis_rights.xml", "premis_rights", "<rights>unknown</rights>")

    # file_format_id.xml from identify/verify outputs
    ffid = tech_dir / "file_format_id.xml"
    lines = ["<file_format_id>"]
    for fr in normalized:
        lines.append(
            f"  <file name='{Path(fr.normalized_path).name}' source='{fr.href}' puid='{fr.puid}' format='{fr.format}'/>"
        )
    lines.append("</file_format_id>")
    ffid.write_text("\n".join(lines), encoding="utf-8")

    return aip_dir


def write_simple_mets(aip_dir: Path, case_id: str) -> None:
    """
    Write a minimal aip_mets.xml covering schemas, documentation, metadata/descriptive, and data.
    Also emit a representation-level mets.xml under rep1 mirroring the data files.
    """
    from xml.etree.ElementTree import Element, SubElement, ElementTree
    import mimetypes

    def mimetype_for(path: Path) -> str:
        mt, _ = mimetypes.guess_type(path.name)
        return mt or "application/octet-stream"

    def add_files(filegrp, paths, prefix):
        """List the files and return their IDs, numbered so that each is unique."""
        ids = []
        for number, p in enumerate(paths, start=1):
            file_id = f"{prefix}-{number:04d}"
            ids.append(file_id)
            f = SubElement(
                filegrp,
                "file",
                {
                    "ID": file_id,
                    "MIMETYPE": mimetype_for(p),
                    "CHECKSUMTYPE": "SHA-256",
                    "CHECKSUM": compute_checksum(p, "sha-256"),
                },
            )
            loc = SubElement(f, "FLocat", {"{http://www.w3.org/1999/xlink}href": str(p.relative_to(aip_dir)), "LOCTYPE": "URL"})
            loc.set("{http://www.w3.org/1999/xlink}type", "simple")
        return ids

    mets = Element(
        "mets",
        {
            "xmlns": "http://www.loc.gov/METS/",
            "xmlns:xlink": "http://www.w3.org/1999/xlink",
            "OBJID": case_id,
            "TYPE": "AIP",
            "PROFILE": "https://earkcsip.dilcis.eu/profile/E-ARK-CSIP.xml",
        },
    )
    fileSec = SubElement(mets, "fileSec")

    schemas = list((aip_dir / "schemas").glob("*")) + list((aip_dir / "representations/rep1/representation_info/schemas").glob("*"))
    docs = list((aip_dir / "documentation").glob("*")) if (aip_dir / "documentation").exists() else []
    desc = list((aip_dir / "representations/rep1/metadata/descriptive").glob("*.xml"))
    data = list((aip_dir / "representations/rep1/data").glob("*"))

    fg_schemas = SubElement(fileSec, "fileGrp", {"USE": "Schemas"})
    schema_ids = add_files(fg_schemas, schemas, "SCHEMA")
    fg_docs = SubElement(fileSec, "fileGrp", {"USE": "Documentation"})
    doc_ids = add_files(fg_docs, docs, "DOC")
    fg_meta = SubElement(fileSec, "fileGrp", {"USE": "Metadata"})
    meta_ids = add_files(fg_meta, desc, "MD")
    fg_data = SubElement(fileSec, "fileGrp", {"USE": "Data"})
    data_ids = add_files(fg_data, data, "DATA")

    # Minimal structMap
    structMap = SubElement(mets, "structMap", {"TYPE": "PHYSICAL"})
    div_root = SubElement(structMap, "div", {"TYPE": "AIP", "LABEL": case_id})
    for file_ids, label in [
        (schema_ids, "Schemas"),
        (doc_ids, "Documentation"),
        (meta_ids, "Metadata"),
        (data_ids, "Data"),
    ]:
        div = SubElement(div_root, "div", {"LABEL": label})
        for file_id in file_ids:
            SubElement(div, "fptr", {"FILEID": file_id})

    tree = ElementTree(mets)
    tree.write(aip_dir / "aip_mets.xml", encoding="utf-8", xml_declaration=True)

    # Representation-level METS (rep1/mets.xml)
    rep_root = Element(
        "mets",
        {
            "xmlns": "http://www.loc.gov/METS/",
            "xmlns:xlink": "http://www.w3.org/1999/xlink",
            "OBJID": f"{case_id}_rep1",
            "TYPE": "Representation",
        },
    )
    rep_fileSec = SubElement(rep_root, "fileSec")
    rep_fg_data = SubElement(rep_fileSec, "fileGrp", {"USE": "Data"})
    rep_ids = add_files(
        rep_fg_data,
        [p for p in (aip_dir / "representations/rep1/data").glob("*")],
        "DATA",
    )
    rep_structMap = SubElement(rep_root, "structMap", {"TYPE": "PHYSICAL"})
    rep_div = SubElement(rep_structMap, "div", {"TYPE": "REPRESENTATION", "LABEL": "rep1"})
    for file_id in rep_ids:
        SubElement(rep_div, "fptr", {"FILEID": file_id})
    rep_tree = ElementTree(rep_root)
    rep_tree.write(aip_dir / "representations" / "rep1" / "mets.xml", encoding="utf-8", xml_declaration=True)
