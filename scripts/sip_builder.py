"""
Helpers to assemble a CSIP-like SIP structure (simplified).
"""

from __future__ import annotations

import os
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from .cmd_runner import utc_now_iso
from .workspace import sha256_file


def _pages(rec: "FileRecord") -> int:
    if rec.metadata and isinstance(rec.metadata.get("pages"), (int, float)):
        try:
            return int(rec.metadata.get("pages"))
        except Exception:
            return 0
    return 0


@dataclass
class FileRecord:
    """Represents a processed file within a SIP."""

    source_path: Path
    normalized_path: Path
    source_sha: str
    file_uuid: str
    title: str
    sha256: str
    size: int
    media_type: str
    mime: str
    ext: str
    metadata: Optional[Dict[str, object]] = None


@dataclass
class SipMetadata:
    """Descriptive metadata values used to populate EAD/EAD_doc and METS."""

    case_id: str
    title: str
    condition: str = "Tài liệu bảo quản nguyên vẹn. Hình ảnh, chữ rõ nét dễ đọc. Tình trạng vật lý của tài liệu tốt"
    language_code: str = "01"
    confidence_level: str = "01"
    process_code: str = "0"
    org_name: str = "Generated SIP"
    start_date: str = ""
    end_date: str = ""
    paper_file_code: str | None = None


def uuid_tag() -> str:
    """Return a CSIP-style uuid string prefixed with 'uuid-'."""
    return f"uuid-{uuid.uuid4()}"


def prepare_structure(sip_root: Path) -> Dict[str, Path]:
    """Create CSIP-like folder tree and return key paths."""
    documentation = sip_root / "documentation"
    metadata_desc = sip_root / "metadata" / "descriptive"
    schemas = sip_root / "schemas"
    rep_data = sip_root / "representations" / "rep1" / "data"
    rep_meta_desc = sip_root / "representations" / "rep1" / "metadata" / "descriptive"
    mets_dir = sip_root / "representations" / "rep1"
    for d in (documentation, metadata_desc, schemas, rep_data, rep_meta_desc, mets_dir):
        d.mkdir(parents=True, exist_ok=True)
    return {
        "documentation": documentation,
        "metadata_desc": metadata_desc,
        "schemas": schemas,
        "rep_data": rep_data,
        "rep_meta_desc": rep_meta_desc,
        "mets_dir": mets_dir,
    }


def populate_schemas(paths: Dict[str, Path]) -> List[Path]:
    """
    Copy schema files from any reference under SIP_EXAMPLE/*/schemas into this SIP.
    Returns the list of schema paths now present.
    """
    root = Path("SIP_EXAMPLE")
    if root.exists():
        for candidate in root.glob("*/schemas"):
            if candidate.is_dir():
                for f in candidate.glob("*.xsd"):
                    target = paths["schemas"] / f.name
                    if not target.exists():
                        target.write_bytes(f.read_bytes())
    return sorted(paths["schemas"].glob("*.xsd"))


def move_normalized_files(paths: Dict[str, Path], base_name: str, records: List[FileRecord]) -> List[FileRecord]:
    """
    Move normalized files into rep1/data with numbering and return updated records.
    """
    updated: List[FileRecord] = []
    for idx, rec in enumerate(records, start=1):
        ext = rec.ext or rec.normalized_path.suffix.lstrip(".") or "bin"
        target_name = f"{base_name}-{idx:03d}.{ext}"
        target_path = paths["rep_data"] / target_name
        target_path.write_bytes(rec.normalized_path.read_bytes())
        updated.append(
            FileRecord(
                source_path=rec.source_path,
                normalized_path=target_path,
                source_sha=rec.source_sha,
                file_uuid=rec.file_uuid,
                title=rec.title,
                sha256=rec.sha256,
                size=target_path.stat().st_size,
                media_type=rec.media_type,
                mime=rec.mime,
                ext=ext,
                metadata=rec.metadata or {},
            )
        )
    return updated


def write_sip_ead(paths: Dict[str, Path], meta: SipMetadata, records: List[FileRecord]) -> Path:
    """Write SIP-level EAD.xml with basic descriptive fields."""
    root = ET.Element(
        "simpledc",
        {
            "xmlns": "urn:isbn:1-931666-22-9",
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xsi:schemaLocation": "urn:isbn:1-931666-22-9 ../../schemas/EAD.xsd",
        },
    )
    ET.SubElement(root, "fileCode").text = meta.case_id
    ET.SubElement(root, "title").text = meta.title
    ET.SubElement(root, "maintenance")
    ET.SubElement(root, "mode")
    ET.SubElement(root, "language")
    if meta.start_date:
        ET.SubElement(root, "startDate").text = meta.start_date
    if meta.end_date:
        ET.SubElement(root, "endDate").text = meta.end_date
    ET.SubElement(root, "keyword")
    ET.SubElement(root, "totalDoc")
    ET.SubElement(root, "numberOfPaper")
    ET.SubElement(root, "numberOfPage").text = str(sum(_pages(r) for r in records))
    ET.SubElement(root, "format").text = meta.condition
    ET.SubElement(root, "inforSign")
    ET.SubElement(root, "confidenceLevel")
    ET.SubElement(root, "paperFileCode").text = meta.paper_file_code or meta.case_id
    ET.SubElement(root, "description").text = meta.org_name
    tree = ET.ElementTree(root)
    out_path = paths["metadata_desc"] / "EAD.xml"
    tree.write(out_path, encoding="utf-8", xml_declaration=True)
    return out_path


def write_file_eads(paths: Dict[str, Path], base_name: str, meta: SipMetadata, records: List[FileRecord]) -> List[Path]:
    """Write per-file descriptive XMLs."""
    outputs: List[Path] = []
    for idx, rec in enumerate(records, start=1):
        root = ET.Element(
            "simpledc",
            {
                "xmlns": "urn:bnv:ead:doc",
                "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
                "xsi:schemaLocation": "urn:bnv:ead:doc ../../../../schemas/EAD_doc.xsd",
            },
        )
        ET.SubElement(root, "docId").text = f"{meta.case_id}-{idx:03d}"
        ET.SubElement(root, "docCode").text = meta.case_id
        ET.SubElement(root, "maintenance").text = meta.process_code
        ET.SubElement(root, "typeName").text = ""
        ET.SubElement(root, "codeNumber").text = ""
        ET.SubElement(root, "codeNotation").text = ""
        ET.SubElement(root, "issuedDate").text = ""
        ET.SubElement(root, "organName").text = ""
        ET.SubElement(root, "subject").text = rec.title
        ET.SubElement(root, "language").text = meta.language_code
        pages = _pages(rec)
        if pages:
            ET.SubElement(root, "pages").text = str(pages)
            ET.SubElement(root, "numberOfPage").text = str(pages)
        else:
            ET.SubElement(root, "numberOfPage")
        ET.SubElement(root, "inforSign").text = ""
        ET.SubElement(root, "keyword").text = ""
        ET.SubElement(root, "mode").text = ""
        ET.SubElement(root, "confidenceLevel").text = meta.confidence_level
        ET.SubElement(root, "autograph").text = ""
        ET.SubElement(root, "format").text = meta.condition
        ET.SubElement(root, "process").text = meta.process_code
        ET.SubElement(root, "description").text = meta.org_name
        tree = ET.ElementTree(root)
        out_path = paths["rep_meta_desc"] / f"EAD_doc_{base_name}-{idx:03d}.xml"
        tree.write(out_path, encoding="utf-8", xml_declaration=True)
        outputs.append(out_path)
    return outputs


def write_mets(
    paths: Dict[str, Path],
    base_name: str,
    sip_uuid: str,
    meta: SipMetadata,
    ead_path: Path,
    file_desc_paths: List[Path],
    records: List[FileRecord],
    doc_files: List[Path],
) -> Path:
    """Generate representation METS with schemas, documentation, metadata, data, and metadata links."""
    created = utc_now_iso()
    mets = ET.Element(
        "mets",
        {
            "xmlns": "http://www.loc.gov/METS/",
            "xmlns:xlink": "http://www.w3.org/1999/xlink",
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xmlns:csip": "https://DILCIS.eu/XML/METS/CSIPExtensionMETS",
            "OBJID": f"uuid-{sip_uuid}",
            "TYPE": "Mixed",
            "csip:CONTENTINFORMATIONTYPE": "MIXED",
            "PROFILE": "https://earkcsip.dilcis.eu/profile/E-ARK-CSIP.xml",
            "xsi:schemaLocation": "http://www.loc.gov/METS/ ../../schemas/mets1-12.xsd",
        },
    )
    mets_hdr = ET.SubElement(mets, "metsHdr", {"CREATEDATE": created, "RECORDSTATUS": "NEW"})
    agent = ET.SubElement(mets_hdr, "agent", {"ROLE": "CREATOR", "TYPE": "ORGANIZATION", "OTHERTYPE": "SOFTWARE"})
    ET.SubElement(agent, "name").text = meta.org_name

    # dmdSec entries: per-file + SIP EAD (OTHER/EAD)
    dmd_entries: List[tuple[str, Path, str, str]] = []
    for p in file_desc_paths:
        dmd_entries.append((uuid_tag(), p, "DC", "text/xml"))
    dmd_entries.append((uuid_tag(), ead_path, "OTHER", "text/xml"))

    for dmd_id, path, mdtype, mimetype in dmd_entries:
        dmd = ET.SubElement(mets, "dmdSec", {"ID": dmd_id, "CREATED": created, "STATUS": "CURRENT"})
        file_id = uuid_tag()
        attrs = {
            "ID": file_id,
            "LOCTYPE": "URL",
            "MDTYPE": mdtype,
            "xlink:href": str(Path(os.path.relpath(path, paths["mets_dir"]))),
            "MIMETYPE": mimetype,
            "SIZE": str(path.stat().st_size),
            "CREATED": created,
            "CHECKSUMTYPE": "SHA-256",
            "CHECKSUM": sha256_file(path),
        }
        if mdtype == "OTHER":
            attrs["OTHERMDTYPE"] = "EAD"
            attrs["MDTYPEVERSION"] = "1.0"
        ET.SubElement(dmd, "mdRef", attrs)

    file_sec = ET.SubElement(mets, "fileSec", {"ID": uuid_tag()})
    # Schemas group
    schemas_grp = ET.SubElement(file_sec, "fileGrp", {"ID": uuid_tag(), "USE": "Schemas"})
    schema_files = sorted(paths["schemas"].glob("*.xsd"))
    schema_ids = []
    for f in schema_files:
        fid = f"ID-{uuid_tag()}"
        schema_ids.append(fid)
        file_el = ET.SubElement(
            schemas_grp,
            "file",
            {
                "ID": fid,
                "MIMETYPE": "application/octet-stream",
                "SIZE": str(f.stat().st_size),
                "CREATED": created,
                "CHECKSUMTYPE": "SHA-256",
                "CHECKSUM": sha256_file(f),
            },
        )
        ET.SubElement(file_el, "FLocat", {"xlink:type": "simple", "xlink:href": f"../../schemas/{f.name}", "LOCTYPE": "URL"})

    # Documentation group
    doc_ids = []
    if doc_files:
        doc_grp = ET.SubElement(file_sec, "fileGrp", {"ID": uuid_tag(), "USE": "Documentation"})
        for f in doc_files:
            fid = f"ID-{uuid_tag()}"
            doc_ids.append(fid)
            file_el = ET.SubElement(
                doc_grp,
                "file",
                {
                    "ID": fid,
                    "MIMETYPE": "application/pdf",
                    "SIZE": str(f.stat().st_size),
                    "CREATED": created,
                    "CHECKSUMTYPE": "SHA-256",
                    "CHECKSUM": sha256_file(f),
                },
            )
            rel = Path("../../documentation") / f.name
            ET.SubElement(file_el, "FLocat", {"xlink:type": "simple", "xlink:href": str(rel), "LOCTYPE": "URL"})

    # Metadata group (EAD + per-file)
    meta_grp = ET.SubElement(file_sec, "fileGrp", {"ID": uuid_tag(), "USE": "Metadata"})
    metadata_ids = []
    # SIP-level EAD
    fid_ead = f"ID-{uuid_tag()}"
    metadata_ids.append(fid_ead)
    ead_file_el = ET.SubElement(
        meta_grp,
        "file",
        {
            "ID": fid_ead,
            "MIMETYPE": "text/xml",
            "SIZE": str(ead_path.stat().st_size),
            "CREATED": created,
            "CHECKSUMTYPE": "SHA-256",
            "CHECKSUM": sha256_file(ead_path),
        },
    )
    ET.SubElement(ead_file_el, "FLocat", {"xlink:type": "simple", "xlink:href": "../../metadata/descriptive/EAD.xml", "LOCTYPE": "URL"})
    # Per-file EAD_doc
    file_dmd_ids: List[str] = []
    for p in file_desc_paths:
        fid = f"ID-{uuid_tag()}"
        metadata_ids.append(fid)
        file_dmd_ids.append(fid)
        file_el = ET.SubElement(
            meta_grp,
            "file",
            {
                "ID": fid,
                "MIMETYPE": "text/xml",
                "SIZE": str(p.stat().st_size),
                "CREATED": created,
                "CHECKSUMTYPE": "SHA-256",
                "CHECKSUM": sha256_file(p),
            },
        )
        rel = Path("metadata/descriptive") / p.name
        ET.SubElement(file_el, "FLocat", {"xlink:type": "simple", "xlink:href": str(rel), "LOCTYPE": "URL"})

    # Data group
    data_grp = ET.SubElement(file_sec, "fileGrp", {"ID": uuid_tag(), "USE": "Data"})
    data_ids = []
    for idx, rec in enumerate(records, start=1):
        f_id = uuid_tag()
        data_ids.append(f_id)
        use_attr = rec.media_type if rec.media_type else "Data"
        file_el = ET.SubElement(
            data_grp,
            "file",
            {
                "ID": f_id,
                "USE": use_attr,
                "MIMETYPE": rec.mime or "application/octet-stream",
                "SIZE": str(rec.size),
                "CREATED": created,
                "CHECKSUMTYPE": "SHA-256",
                "CHECKSUM": rec.sha256,
            },
        )
        ET.SubElement(file_el, "FLocat", {"xlink:type": "simple", "xlink:href": f"data/{base_name}-{idx:03d}.{rec.ext}", "LOCTYPE": "URL"})

        # Optional techMD with media metadata
        if rec.metadata:
            amd_sec = ET.SubElement(mets, "amdSec", {"ID": uuid_tag()})
            tech_id = uuid_tag()
            tech_md = ET.SubElement(amd_sec, "techMD", {"ID": tech_id})
            md_wrap = ET.SubElement(tech_md, "mdWrap", {"MDTYPE": "OTHER", "OTHERMDTYPE": "MEDIAINFO"})
            xml_data = ET.SubElement(md_wrap, "xmlData")
            info = ET.SubElement(xml_data, "mediaInfo")
            ET.SubElement(info, "mediaType").text = rec.media_type
            if rec.mime:
                ET.SubElement(info, "mimeType").text = rec.mime
            for key, val in (rec.metadata or {}).items():
                try:
                    ET.SubElement(info, key).text = str(val)
                except Exception:
                    continue
            file_el.set("ADMID", tech_id)

    # structMap with MetadataLink mapping dmdSec to data files
    struct_map = ET.SubElement(mets, "structMap", {"ID": uuid_tag(), "LABEL": "CSIP", "TYPE": "PHYSICAL"})
    div_rep = ET.SubElement(struct_map, "div", {"ID": uuid_tag(), "TYPE": "ORIGINAL", "LABEL": "rep1"})
    div_schemas = ET.SubElement(div_rep, "div", {"ID": uuid_tag(), "LABEL": "Schemas"})
    for fid in schema_ids:
        ET.SubElement(div_schemas, "fptr", {"FILEID": fid})
    div_docs = ET.SubElement(div_rep, "div", {"ID": uuid_tag(), "LABEL": "Documentation"})
    for fid in doc_ids:
        ET.SubElement(div_docs, "fptr", {"FILEID": fid})
    div_meta = ET.SubElement(div_rep, "div", {"ID": uuid_tag(), "LABEL": "Metadata"})
    for fid in metadata_ids:
        ET.SubElement(div_meta, "fptr", {"FILEID": fid})
    div_data = ET.SubElement(div_rep, "div", {"ID": uuid_tag(), "LABEL": "Data"})
    for fid in data_ids:
        ET.SubElement(div_data, "fptr", {"FILEID": fid})

    div_ml = ET.SubElement(div_rep, "div", {"ID": uuid_tag(), "LABEL": "MetadataLink"})
    for idx, dmd in enumerate(dmd_entries[:-1], start=1):  # exclude SIP-level EAD (last)
        link = ET.SubElement(div_ml, "div", {"ID": uuid_tag(), "LABEL": "MetadataLink/File", "DMDID": dmd[0]})
        if idx - 1 < len(data_ids):
            ET.SubElement(link, "fptr", {"FILEID": data_ids[idx - 1]})

    out_path = paths["mets_dir"] / "METS.xml"
    ET.ElementTree(mets).write(out_path, encoding="utf-8", xml_declaration=True)
    return out_path


def write_top_mets(paths: Dict[str, Path], sip_name: str, sip_uuid: str, meta: SipMetadata, rep_mets: Path, ead_path: Path, doc_files: List[Path]) -> Path:
    """
    Write a top-level METS with schemas, documentation, and rep1 METS pointer.
    """
    created = utc_now_iso()
    mets = ET.Element(
        "mets",
        {
            "xmlns": "http://www.loc.gov/METS/",
            "xmlns:xlink": "http://www.w3.org/1999/xlink",
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xmlns:csip": "https://DILCIS.eu/XML/METS/CSIPExtensionMETS",
            "OBJID": f"uuid-{sip_uuid}",
            "TYPE": "Mixed",
            "PROFILE": "https://earkcsip.dilcis.eu/profile/E-ARK-CSIP.xml",
            "xsi:schemaLocation": "http://www.loc.gov/METS/ schemas/mets1-12.xsd",
        },
    )
    mets_hdr = ET.SubElement(mets, "metsHdr", {"CREATEDATE": created})
    agent = ET.SubElement(mets_hdr, "agent", {"ROLE": "CREATOR", "TYPE": "OTHER", "OTHERTYPE": "SOFTWARE"})
    ET.SubElement(agent, "name").text = "Generated SIP"
    ET.SubElement(agent, "note", {"csip:NOTETYPE": "SOFTWARE VERSION"}).text = "1.0.0"

    # SIP-level dmdSec referencing EAD.xml
    dmd = ET.SubElement(mets, "dmdSec", {"ID": uuid_tag(), "CREATED": created, "STATUS": "CURRENT"})
    ET.SubElement(
        dmd,
        "mdRef",
        {
            "ID": uuid_tag(),
            "LOCTYPE": "URL",
            "MDTYPE": "OTHER",
            "OTHERMDTYPE": "EAD",
            "MDTYPEVERSION": "1.0",
            "xlink:href": "metadata/descriptive/EAD.xml",
            "MIMETYPE": "text/xml",
            "SIZE": str(ead_path.stat().st_size),
            "CREATED": created,
            "CHECKSUMTYPE": "SHA-256",
            "CHECKSUM": sha256_file(ead_path),
        },
    )

    file_sec = ET.SubElement(mets, "fileSec", {"ID": uuid_tag()})
    # Schemas group
    schemas_grp = ET.SubElement(file_sec, "fileGrp", {"ID": uuid_tag(), "USE": "Schemas"})
    schema_files = sorted(paths["schemas"].glob("*.xsd"))
    schema_ids = []
    for f in schema_files:
        fid = f"ID-{uuid_tag()}"
        schema_ids.append(fid)
        file_el = ET.SubElement(
            schemas_grp,
            "file",
            {
                "ID": fid,
                "MIMETYPE": "application/octet-stream",
                "SIZE": str(f.stat().st_size),
                "CREATED": created,
                "CHECKSUMTYPE": "SHA-256",
                "CHECKSUM": sha256_file(f),
            },
        )
        ET.SubElement(file_el, "FLocat", {"xlink:type": "simple", "xlink:href": f"schemas/{f.name}", "LOCTYPE": "URL"})

    # Documentation group
    doc_ids = []
    if doc_files:
        doc_grp = ET.SubElement(file_sec, "fileGrp", {"ID": uuid_tag(), "USE": "Documentation"})
        for f in doc_files:
            fid = f"ID-{uuid_tag()}"
            doc_ids.append(fid)
            file_el = ET.SubElement(
                doc_grp,
                "file",
                {
                    "ID": fid,
                    "MIMETYPE": "application/pdf",
                    "SIZE": str(f.stat().st_size),
                    "CREATED": created,
                    "CHECKSUMTYPE": "SHA-256",
                    "CHECKSUM": sha256_file(f),
                },
            )
            rel = f.relative_to(paths["documentation"].parent)
            ET.SubElement(file_el, "FLocat", {"xlink:type": "simple", "xlink:href": str(rel), "LOCTYPE": "URL"})

    # Rep1 pointer
    rep_grp = ET.SubElement(file_sec, "fileGrp", {"ID": uuid_tag(), "USE": "Representations/rep1"})
    rep_id = "uuid-REP1-METS"
    file_el = ET.SubElement(
        rep_grp,
        "file",
        {
            "ID": rep_id,
            "MIMETYPE": "text/xml",
            "SIZE": str(rep_mets.stat().st_size),
            "CREATED": created,
            "CHECKSUMTYPE": "SHA-256",
            "CHECKSUM": sha256_file(rep_mets),
        },
    )
    ET.SubElement(file_el, "FLocat", {"xlink:type": "simple", "xlink:href": "representations/rep1/METS.xml", "LOCTYPE": "URL"})

    struct_map = ET.SubElement(mets, "structMap", {"ID": uuid_tag(), "LABEL": "CSIP", "TYPE": "PHYSICAL"})
    div_root = ET.SubElement(struct_map, "div", {"ID": uuid_tag(), "LABEL": f"uuid-{sip_uuid}"})
    ET.SubElement(div_root, "div", {"ID": uuid_tag(), "DMDID": dmd.get("ID"), "LABEL": "Metadata"})
    div_schemas = ET.SubElement(div_root, "div", {"ID": uuid_tag(), "LABEL": "Schemas"})
    for fid in schema_ids:
        ET.SubElement(div_schemas, "fptr", {"FILEID": fid})
    div_docs = ET.SubElement(div_root, "div", {"ID": uuid_tag(), "LABEL": "Documentation"})
    for fid in doc_ids:
        ET.SubElement(div_docs, "fptr", {"FILEID": fid})
    div_rep = ET.SubElement(div_root, "div", {"ID": uuid_tag(), "LABEL": "Representations/rep1"})
    ET.SubElement(div_rep, "mptr", {"xlink:type": "simple", "xlink:href": "representations/rep1/METS.xml", "LOCTYPE": "URL"})

    out_path = paths["documentation"].parent.parent / "METS.xml"
    ET.ElementTree(mets).write(out_path, encoding="utf-8", xml_declaration=True)
    return out_path
