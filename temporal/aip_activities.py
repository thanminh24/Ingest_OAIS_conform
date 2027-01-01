"""
Temporal activities for AIP processing (Fixty deferred).
"""

from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List

import psycopg2
from temporalio import activity

from aip_pipeline import (
    FileResult,
    build_aip_tree,
    case_from_name,
    collect_data_files,
    extract_if_needed,
    run_command,
    write_simple_mets,
)
from scripts.fpr import fetch_identify_verify, fetch_format_for_puid, fetch_normalize, render_command
from scripts.index_es import index_documents
from scripts.mets_parser import MetsFile, compute_checksum, parse_mets, verify_mets_files
from scripts.packaging import archive_sip
from scripts.db_store import ensure_schema, insert_package


@dataclass
class AipActivityInput:
    sip_path: str
    fpr_dsn: str
    es_url: str
    es_index: str
    oais_root: str
    zip_image: str
    keep: bool = False
    workdir: str = ""


@activity.defn
async def process_aip_activity(params: AipActivityInput) -> dict:
    sip_path = Path(params.sip_path).expanduser().resolve()
    work_root = Path(params.workdir).expanduser().resolve() if params.workdir else Path(tempfile.mkdtemp(prefix="aip_work_"))
    workspace = extract_if_needed(sip_path, work_root)
    case_id = case_from_name(workspace)

    mets_entries = parse_mets(workspace / "METS.xml")
    integrity = verify_mets_files(workspace, mets_entries)

    # Pull in representation-level METS and normalize hrefs relative to workspace
    rep_mets = workspace / "representations" / "rep1" / "METS.xml"
    if rep_mets.exists():
        rep_entries_raw = parse_mets(rep_mets)
        rep_entries: List[MetsFile] = []
        for mf in rep_entries_raw:
            abs_path = (rep_mets.parent / mf.href).resolve()
            try:
                rel = abs_path.relative_to(workspace)
            except ValueError:
                rel = abs_path  # fall back to absolute
            rep_entries.append(
                MetsFile(
                    id=mf.id,
                    href=str(rel),
                    checksum=mf.checksum,
                    checksum_type=mf.checksum_type,
                    size=mf.size,
                    use=mf.use,
                )
            )
        mets_entries.extend(rep_entries)
        integrity.extend(verify_mets_files(workspace, rep_entries))
    bad = [r for r in integrity if not r.get("ok")]
    if bad:
        raise RuntimeError(f"METS checksum failures: {bad}")

    data_files = collect_data_files(mets_entries)
    normalized_dir = workspace / "normalized"
    normalized_dir.mkdir(exist_ok=True)

    conn = psycopg2.connect(params.fpr_dsn)
    cur = conn.cursor()

    normalized_results: List[FileResult] = []
    for idx, mf in enumerate(data_files, start=1):
        src_path = mf.absolute_path(workspace)
        identify_verify = fetch_identify_verify(cur)

        rel = src_path.relative_to(workspace)
        variables = {"WORKDIR": str(workspace), "INPUT_CONT": f"/sip/{rel.as_posix()}"}

        ident_cmd = render_command(identify_verify.identify_cmd, variables)
        ident_proc = run_command(ident_cmd)

        verify_cmd = render_command(identify_verify.verify_cmd, variables)
        verify_proc = run_command(verify_cmd)

        verify_text = (verify_proc.stdout or "") + (verify_proc.stderr or "")
        puid = "unknown"
        for line in verify_text.splitlines():
            if "," in line and not line.lower().startswith("file_path"):
                parts = line.split(",")
                if len(parts) >= 2:
                    puid = parts[1].strip() or "unknown"
                    break
        if puid == "unknown":
            # Try SiegFried JSON as fallback
            try:
                ident_json = json.loads(ident_proc.stdout or "{}")
                matches = ident_json.get("files", [{}])[0].get("matches", [])
                if matches:
                    puid = matches[0].get("id", "unknown") or "unknown"
            except Exception:
                puid = "unknown"

        fmt_key = fetch_format_for_puid(cur, puid)
        normalize_cmd = fetch_normalize(cur, fmt_key)

        if normalize_cmd.normalize_cmd.lower() == "copy":
            out_path = normalized_dir / f"{case_id}-{idx:03d}{src_path.suffix}"
            shutil.copy2(src_path, out_path)
            norm_rc = 0
            norm_output = ""
        else:
            ext = ".tif" if fmt_key != "tiff" else src_path.suffix
            out_path = normalized_dir / f"{case_id}-{idx:03d}{ext}"
            norm_vars = {**variables, "OUTPUT_CONT": f"/sip/normalized/{out_path.name}"}
            norm_cmd = render_command(normalize_cmd.normalize_cmd, norm_vars)
            norm_proc = run_command(norm_cmd)
            norm_output = (norm_proc.stdout or "") + (norm_proc.stderr or "")
            norm_rc = norm_proc.returncode
            if norm_rc != 0 or not out_path.exists():
                raise RuntimeError(f"Normalization failed for {src_path} rc={norm_rc} out={norm_output}")

        # Validate TIFF: exists, size > 0, and identify passes
        if not out_path.exists() or out_path.stat().st_size == 0:
            raise RuntimeError(f"Normalized file missing or empty: {out_path}")
        validate_cmd = f"docker run --rm --entrypoint identify --network none -v {workspace}:/sip:ro,z dpokidov/imagemagick:7.1.1-8 /sip/normalized/{out_path.name}"
        validate_proc = run_command(validate_cmd)
        validate_output = (validate_proc.stdout or "") + (validate_proc.stderr or "")
        if validate_proc.returncode != 0:
            raise RuntimeError(f"Tiff validation failed for {out_path} rc={validate_proc.returncode} out={validate_output}")

        norm_sha = compute_checksum(out_path, "sha-256")
        normalized_results.append(
            FileResult(
                href=str(rel),
                format=fmt_key,
                puid=puid,
                identify_output=(ident_proc.stdout or "") + (ident_proc.stderr or ""),
                verify_output=verify_text,
                normalize_output=norm_output,
                validate_output=validate_output,
                normalized_path=out_path,
                normalized_checksum=norm_sha,
                source_checksum=mf.checksum,
                status="ok" if norm_rc == 0 else "failed",
            )
        )

    out_root = Path.cwd() / "runs"
    out_root.mkdir(exist_ok=True)
    aip_dir = build_aip_tree(workspace, case_id, normalized_results, out_root)
    write_simple_mets(aip_dir, case_id)
    # Persist tool outputs for traceability
    tool_out_dir = aip_dir / "representations" / "rep1" / "metadata" / "technical" / "tool_outputs"
    tool_out_dir.mkdir(parents=True, exist_ok=True)
    for idx, fr in enumerate(normalized_results, start=1):
        log_path = tool_out_dir / f"{case_id}-{idx:03d}.txt"
        log_path.write_text(
            "\n".join(
                [
                    f"href: {fr.href}",
                    f"format: {fr.format}",
                    "",
                    "[identify]",
                    fr.identify_output,
                    "",
                    "[verify]",
                    fr.verify_output,
                    "",
                    "[normalize]",
                    fr.normalize_output,
                    "",
                    "[validate]",
                    fr.validate_output,
                ]
            ),
            encoding="utf-8",
        )

    oais_root = Path(params.oais_root).expanduser().resolve()
    archive_path, arc_rc = archive_sip(aip_dir, oais_root, f"AIP_{case_id}", params.zip_image)
    if arc_rc != 0:
        raise RuntimeError(f"Packaging failed rc={arc_rc}")

    archive_sha = compute_checksum(archive_path, "sha-256")

    # ES index
    docs = []
    for idx, fr in enumerate(normalized_results, start=1):
        norm_name = Path(fr.normalized_path).name
        docs.append(
            {
                "sip_uuid": case_id,
                "sip_name": case_id,
                "file_uuid": f"{case_id}-{idx:03d}",
                "doc_id": f"{case_id}-{idx:03d}",
                "title": Path(fr.href).stem,
                "path": str(Path("representations/rep1/data") / norm_name),
                "normalized_sha256": fr.normalized_checksum,
                "source_sha256": fr.source_checksum,
                "puid": fr.puid,
                "media_type": fr.format,
                "mime": "application/pdf" if fr.format == "pdf" else "image/tiff",
                "archive_path": str(archive_path),
                "archive_sha256": archive_sha,
                "metadata": {"identify": fr.identify_output, "verify": fr.verify_output},
            }
        )
    if params.es_url:
        index_documents(params.es_url, params.es_index, docs)

    ensure_schema()
    insert_package(
        {
            "sip_uuid": case_id,
            "sip_name": case_id,
            "archive_path": str(archive_path),
            "archive_sha256": archive_sha,
            "file_count": len(normalized_results),
            "output_sha256": archive_sha,
            "files": docs,
        }
    )

    report_files = []
    for fr in normalized_results:
        report_files.append(
            {
                "href": fr.href,
                "format": fr.format,
                "puid": fr.puid,
                "identify_output": fr.identify_output,
                "verify_output": fr.verify_output,
                "normalized_path": str(fr.normalized_path),
                "normalized_checksum": fr.normalized_checksum,
                "source_checksum": fr.source_checksum,
                "status": fr.status,
            }
        )

    report = {
        "case_id": case_id,
        "sip_path": str(sip_path),
        "workspace": str(workspace),
        "aip_dir": str(aip_dir),
        "archive": str(archive_path),
        "archive_sha256": archive_sha,
        "files": report_files,
        "integrity": integrity,
    }
    report_path = workspace / "aip_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Persist logs to OAIS_ARCHIVE/logs/<case_id>
    logs_root = Path(params.oais_root).expanduser().resolve() / "logs" / case_id
    logs_root.mkdir(parents=True, exist_ok=True)
    # Copy tool outputs and report
    shutil.copytree(tool_out_dir, logs_root / "tool_outputs", dirs_exist_ok=True)
    shutil.copy2(report_path, logs_root / report_path.name)

    if not params.keep:
        shutil.rmtree(workspace, ignore_errors=True)

    return {
        "case_id": case_id,
        "archive_path": str(archive_path),
        "archive_sha256": archive_sha,
        "file_count": len(normalized_results),
        "files": report_files,
        "report_path": str(report_path),
    }
