"""Loader and validator for ServerScore scoreboard data (stdlib only).

The structural contract lives in ``schema/scoreboard.schema.json``
(JSON Schema, draft 2020-12). This module enforces the same contract in
pure Python so validation runs anywhere with no third-party packages,
and it enforces two rules JSON Schema cannot express:

- a scanned server's stored ``score`` and ``grade`` must equal the
  values recomputed from its per-check results via the rubric in
  :mod:`serverscore.grading` (nobody hand-edits a score into the data);
- an unscanned server must carry no score, no grade, and no check
  results (unscanned is a state, not a zero);
- an unreachable server (a scan was attempted and failed) must carry
  the attempt date and the failure reason, and likewise no score, no
  grade, and no check results; history from earlier successful scans
  may stay, tied to its last_scan date.

Validation returns a list of human-readable error strings; an empty
list means the data is valid.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from .grading import CHECK_STATUSES, GRADES, RUBRIC, SEVERITIES, grade_checks

FORMAT_VERSION = 1
TRANSPORTS = ("stdio", "sse")
SERVER_STATUSES = ("scanned", "unscanned", "unreachable")
SOURCE_TYPES = ("npm", "pypi", "repository", "url")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load_scoreboard(path: str | Path) -> dict:
    """Load a scoreboard JSON file. Raises ValueError on bad JSON."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path}: top level must be a JSON object")
    return data


def _is_date(value: object) -> bool:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _validate_check(check: object, where: str, errors: list[str]) -> None:
    if not isinstance(check, dict):
        errors.append(f"{where}: check result must be an object")
        return
    cid = check.get("id")
    if cid not in RUBRIC:
        errors.append(f"{where}: unknown check id {cid!r}")
        return
    if check.get("status") not in CHECK_STATUSES:
        errors.append(
            f"{where}: check {cid}: status must be one of {CHECK_STATUSES}"
        )
    if check.get("severity") not in SEVERITIES:
        errors.append(
            f"{where}: check {cid}: severity must be one of {SEVERITIES}"
        )
    if not isinstance(check.get("detail"), str):
        errors.append(f"{where}: check {cid}: detail must be a string")


def _validate_server(server: object, index: int, errors: list[str]) -> None:
    where = f"servers[{index}]"
    if not isinstance(server, dict):
        errors.append(f"{where}: server entry must be an object")
        return
    name = server.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append(f"{where}: name must be a non-empty string")
        name = "?"
    where = f"server {name!r}"

    source = server.get("source")
    if not isinstance(source, dict):
        errors.append(f"{where}: source must be an object")
    else:
        if source.get("type") not in SOURCE_TYPES:
            errors.append(
                f"{where}: source.type must be one of {SOURCE_TYPES}"
            )
        if not isinstance(source.get("value"), str) or not source["value"]:
            errors.append(f"{where}: source.value must be a non-empty string")
        url = source.get("url")
        if url is not None and not (
            isinstance(url, str) and url.startswith("https://")
        ):
            errors.append(f"{where}: source.url must be an https URL or null")

    if server.get("transport") not in TRANSPORTS:
        errors.append(f"{where}: transport must be one of {TRANSPORTS}")

    args = server.get("args")
    if args is not None and (
        not isinstance(args, list)
        or not all(isinstance(a, str) for a in args)
    ):
        errors.append(f"{where}: args must be a list of strings")

    last_attempt = server.get("last_attempt")
    if last_attempt is not None and not _is_date(last_attempt):
        errors.append(
            f"{where}: last_attempt must be an ISO date or null"
        )
    attempt_error = server.get("attempt_error")
    if attempt_error is not None and not (
        isinstance(attempt_error, str) and attempt_error.strip()
    ):
        errors.append(
            f"{where}: attempt_error must be a non-empty string or null"
        )

    status = server.get("status")
    if status not in SERVER_STATUSES:
        errors.append(f"{where}: status must be one of {SERVER_STATUSES}")
        return

    history = server.get("history", [])
    if not isinstance(history, list):
        errors.append(f"{where}: history must be a list")
        history = []
    for i, point in enumerate(history):
        hwhere = f"{where} history[{i}]"
        if not isinstance(point, dict):
            errors.append(f"{hwhere}: history point must be an object")
            continue
        if not _is_date(point.get("date")):
            errors.append(f"{hwhere}: date must be an ISO date (YYYY-MM-DD)")
        score = point.get("score")
        if not isinstance(score, (int, float)) or not 0 <= score <= 100:
            errors.append(f"{hwhere}: score must be a number in [0, 100]")
        if point.get("grade") not in GRADES:
            errors.append(f"{hwhere}: grade must be one of {GRADES}")

    if status == "unscanned":
        for field in ("last_scan", "checks", "score", "grade", "scanner",
                      "last_attempt", "attempt_error"):
            if server.get(field) is not None:
                errors.append(
                    f"{where}: unscanned server must have {field} = null "
                    "(unscanned is a state, not a zero)"
                )
        if history:
            errors.append(f"{where}: unscanned server must have empty history")
        return

    if status == "unreachable":
        # A failed scan attempt: the reason and the attempt date are
        # the record. No score, no grade, no checks may ride along
        # (unreachable is a failed measurement, not a zero), but any
        # history from earlier successful scans stays, tied to the
        # last_scan date it belongs to.
        for field in ("checks", "score", "grade", "scanner"):
            if server.get(field) is not None:
                errors.append(
                    f"{where}: unreachable server must have {field} = null "
                    "(unreachable is a failed scan, not a zero)"
                )
        if not _is_date(last_attempt):
            errors.append(
                f"{where}: unreachable server needs last_attempt as an "
                "ISO date"
            )
        if not (isinstance(attempt_error, str) and attempt_error.strip()):
            errors.append(
                f"{where}: unreachable server needs attempt_error "
                "explaining why the scan failed"
            )
        scan_ref = server.get("scan_report")
        if scan_ref is not None and not isinstance(scan_ref, str):
            errors.append(f"{where}: scan_report must be a string or null")
        if history:
            if not _is_date(server.get("last_scan")):
                errors.append(
                    f"{where}: unreachable server with history needs "
                    "last_scan as an ISO date"
                )
            else:
                latest = max(history, key=lambda p: p.get("date", ""))
                if latest.get("date") != server.get("last_scan"):
                    errors.append(
                        f"{where}: latest history point must be the "
                        "last_scan date"
                    )
        elif server.get("last_scan") is not None:
            errors.append(
                f"{where}: unreachable server with no history must "
                "have last_scan = null"
            )
        return

    # status == "scanned"
    if attempt_error is not None:
        errors.append(
            f"{where}: scanned server must have attempt_error = null"
        )
    if not _is_date(server.get("last_scan")):
        errors.append(
            f"{where}: scanned server needs last_scan as an ISO date"
        )
    scanner = server.get("scanner")
    if not isinstance(scanner, dict) or scanner.get("name") != "mcpprobe":
        errors.append(f"{where}: scanner must name mcpprobe")
    elif not isinstance(scanner.get("version"), str) or not scanner["version"]:
        errors.append(f"{where}: scanner.version must be a non-empty string")
    scan_ref = server.get("scan_report")
    if scan_ref is not None and not isinstance(scan_ref, str):
        errors.append(f"{where}: scan_report must be a string or null")

    checks = server.get("checks")
    if not isinstance(checks, list):
        errors.append(f"{where}: scanned server needs a checks list")
        return
    for i, check in enumerate(checks):
        _validate_check(check, f"{where} checks[{i}]", errors)
    ids = [c.get("id") for c in checks if isinstance(c, dict)]
    if sorted(ids) != sorted(RUBRIC):
        errors.append(
            f"{where}: checks must cover exactly the {len(RUBRIC)} "
            "MCPProbe checks in the rubric"
        )
        return
    try:
        expected_score, expected_grade = grade_checks(checks)
    except ValueError as exc:
        errors.append(f"{where}: {exc}")
        return
    if expected_score is None:
        errors.append(
            f"{where}: scanned server has every check not_run; "
            "that is an unscanned result, not a score"
        )
        return
    if server.get("score") != expected_score:
        errors.append(
            f"{where}: stored score {server.get('score')!r} does not match "
            f"the rubric-computed score {expected_score!r}"
        )
    if server.get("grade") != expected_grade:
        errors.append(
            f"{where}: stored grade {server.get('grade')!r} does not match "
            f"the rubric-computed grade {expected_grade!r}"
        )
    if history:
        latest = max(history, key=lambda p: p.get("date", ""))
        if latest.get("date") != server.get("last_scan"):
            errors.append(
                f"{where}: latest history point must be the last_scan date"
            )
        elif latest.get("score") != expected_score:
            errors.append(
                f"{where}: latest history point score does not match "
                "the current score"
            )


def validate_scoreboard(data: dict) -> list[str]:
    """Return a list of validation errors; empty means valid."""
    errors: list[str] = []
    if data.get("format_version") != FORMAT_VERSION:
        errors.append(
            f"format_version must be {FORMAT_VERSION}, "
            f"got {data.get('format_version')!r}"
        )
    updated = data.get("updated")
    if updated is not None and not _is_date(updated):
        errors.append("updated must be an ISO date (YYYY-MM-DD) or null")
    servers = data.get("servers")
    if not isinstance(servers, list):
        errors.append("servers must be a list")
        return errors
    names = [s.get("name") for s in servers if isinstance(s, dict)]
    if len(names) != len(set(names)):
        errors.append("server names must be unique")
    for i, server in enumerate(servers):
        _validate_server(server, i, errors)
    return errors


def validate_file(path: str | Path) -> list[str]:
    """Load and validate a scoreboard file in one call."""
    try:
        data = load_scoreboard(path)
    except (OSError, ValueError) as exc:
        return [str(exc)]
    return validate_scoreboard(data)
