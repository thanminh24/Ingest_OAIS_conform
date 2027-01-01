"""
Helpers to fetch identify/verify/normalize commands from the FPR tables.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass
class IdentifyVerifyCommand:
    identify_cmd: str
    verify_cmd: str
    vars: Dict[str, Any]


@dataclass
class NormalizeCommand:
    format: str
    normalize_cmd: str
    vars: Dict[str, Any]


def fetch_format_for_puid(cursor, puid: str) -> str:
    """
    Map a PUID to a format key using fpr_format_map. Raises if unknown.
    """
    cursor.execute("SELECT format FROM fpr_format_map WHERE puid=%s", (puid,))
    row = cursor.fetchone()
    if not row:
        raise LookupError(f"No format mapping for PUID {puid}")
    return row[0]


def fetch_identify_verify(cursor) -> IdentifyVerifyCommand:
    """
    Fetch identify/verify commands from universal_cmd where command_type in ('identify','verify').
    """
    cursor.execute(
        "SELECT command_type, command, vars FROM universal_cmd WHERE command_type IN ('identify','verify')"
    )
    rows = cursor.fetchall()
    if not rows:
        raise LookupError("No identify/verify commands configured in universal_cmd")
    commands = {r[0]: (r[1], r[2] or {}) for r in rows}
    if "identify" not in commands or "verify" not in commands:
        raise LookupError("Incomplete identify/verify commands in universal_cmd")
    identify_cmd, ivars = commands["identify"]
    verify_cmd, vvars = commands["verify"]
    merged_vars = {}
    merged_vars.update(ivars)
    merged_vars.update(vvars)
    return IdentifyVerifyCommand(identify_cmd=identify_cmd, verify_cmd=verify_cmd, vars=merged_vars)


def fetch_normalize(cursor, format_name: str) -> NormalizeCommand:
    """
    Fetch normalization command from universal_cmd using command_type normalize_<format>.
    """
    fmt = format_name.lower()
    fmt_key = "tiff" if fmt in ("tif", "tiff") else fmt
    cmd_type = f"normalize_{fmt_key}"
    cursor.execute(
        "SELECT command, vars FROM universal_cmd WHERE command_type=%s",
        (cmd_type,),
    )
    row = cursor.fetchone()
    if not row:
        raise LookupError(f"No normalize command for format {format_name}")
    norm_cmd, vars_json = row
    return NormalizeCommand(format=fmt_key, normalize_cmd=norm_cmd, vars=vars_json or {})


def render_command(template: str, variables: Dict[str, str]) -> str:
    """
    Replace placeholders in a command template with provided variables.
    Simple string replace for keys like %INPUT%, %OUTPUT%, etc.
    """
    cmd = template
    for key, val in variables.items():
        cmd = cmd.replace(f"%{key}%", val)
    return cmd
