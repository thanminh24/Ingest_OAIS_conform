"""
Postgres persistence helpers for SIP packages using docker exec to psql.
"""

from __future__ import annotations

import json
import subprocess
from typing import Dict, List, Optional

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sip_packages (
  id serial primary key,
  sip_uuid text not null,
  sip_name text not null,
  archive_path text not null,
  archive_sha256 text,
  file_count integer not null,
  output_sha256 text,
  media_types jsonb,
  files jsonb,
  created_at timestamptz default now()
);
""".strip()

ALTER_TABLE_SQL = [
    "ALTER TABLE sip_packages ADD COLUMN IF NOT EXISTS media_types jsonb;",
    "ALTER TABLE sip_packages ADD COLUMN IF NOT EXISTS files jsonb;",
]


def _psql_exec(sql: str, user: str = "sip", db: str = "sip", container: str = "sip_poc_postgres") -> int:
    cmd = ["docker", "exec", "-i", container, "psql", "-U", user, "-d", db, "-c", sql]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.stdout:
        print(result.stdout.strip())
    if result.stderr and result.returncode != 0:
        print(result.stderr.strip())
    return result.returncode


def ensure_schema() -> None:
    """Ensure table exists via docker exec psql, adding columns when missing."""
    rc = _psql_exec(CREATE_TABLE_SQL)
    if rc != 0:
        raise RuntimeError("Failed to ensure Postgres schema")
    for stmt in ALTER_TABLE_SQL:
        rc = _psql_exec(stmt)
        if rc != 0:
            raise RuntimeError("Failed to migrate Postgres schema")


def _json_literal(value: Optional[object]) -> str:
    if value is None:
        return "NULL"
    dumped = json.dumps(value)
    escaped = dumped.replace("'", "''")
    return f"'{escaped}'::jsonb"


def insert_package(row: Dict[str, object]) -> None:
    """Insert one package row via docker exec psql."""
    files: Optional[List[Dict[str, object]]] = row.get("files")  # type: ignore[assignment]
    media_types = row.get("media_types")
    if not media_types and files:
        media_types = sorted({doc.get("media_type") for doc in files if doc.get("media_type")})

    sql = (
        "INSERT INTO sip_packages (sip_uuid, sip_name, archive_path, archive_sha256, file_count, output_sha256, media_types, files) "
        f"VALUES ('{row.get('sip_uuid')}', '{row.get('sip_name')}', '{row.get('archive_path')}', "
        f"{'NULL' if not row.get('archive_sha256') else repr(row.get('archive_sha256'))}, "
        f"{int(row.get('file_count',0))}, "
        f"{'NULL' if not row.get('output_sha256') else repr(row.get('output_sha256'))}, "
        f"{_json_literal(media_types)}, {_json_literal(files)});"
    )
    rc = _psql_exec(sql)
    if rc != 0:
        raise RuntimeError("Failed to insert package row")
