"""The scanner runner: one watchlist entry in, one recorded result out.

    serverscore scan data/scoreboard.json server-filesystem
    serverscore scan-all data/scoreboard.json

The runner builds the launch command for a watchlist entry from its
``source`` (plus the entry's optional ``args``), invokes MCPProbe
against it end to end, grades the report through the rubric in
:mod:`serverscore.grading`, and records the outcome in the scoreboard
data: a dated history point, the MCPProbe version that produced the
report, and the full per-check results.

Failure honesty, the same rule the rest of ServerScore follows:

- A server that cannot be reached, crashes before answering, or times
  out is recorded as ``unreachable`` with the reason, never as score 0.
  Zero is a measurement; a failed scan is not one.
- A server whose handshake fails is unreachable, not an F, whenever
  no server-dependent check ran: the only results that can accompany
  a dead handshake are server-free notes like the stdio remote-auth
  pass, which describe the transport, not the server. Nothing about
  the server was measured except that it did not answer. This covers
  the process that never launched at all (its launcher was missing)
  as well: a launch failure measures the scanning machine, and a
  crashed or silent server measures nothing beyond its silence.
- A partial scan (some checks ``not_run``) is still a scan. The rubric
  already excludes ``not_run`` checks from the denominator, so the
  score is points earned out of points actually measured.
- An unreachable record keeps any earlier history and last successful
  scan date untouched. A failed attempt never erases a real score's
  past, it just fails to add to it.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from datetime import date

from .grading import RUBRIC, grade_checks

HANDSHAKE_ID = "protocol.handshake"

#: Per-request timeout handed to MCPProbe, in seconds. The overall
#: subprocess timeout is separate and much larger, because a first
#: ``npx`` run may have to download the server package before it can
#: answer anything.
PER_REQUEST_TIMEOUT = 15

_DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}")

#: MCPProbe's wording when the target process itself never started.
_LAUNCH_FAILURE = re.compile(r"could not launch server", re.IGNORECASE)


class ScanError(Exception):
    """The scan cannot be set up at all (unknown server, bad source).

    This is a configuration problem, not a scan result: nothing is
    recorded in the data when it is raised.
    """


class RunnerUnreachable(Exception):
    """MCPProbe itself could not produce a report for this target."""


def build_command(server: dict) -> list[str]:
    """Derive the stdio launch command for a watchlist entry.

    ``npm`` entries launch with ``npx -y <package>``, ``pypi`` entries
    with ``uvx <package>``; the entry's optional ``args`` are appended
    (a filesystem server, for example, needs its allowed directory).
    Anything else raises :class:`ScanError`: the runner only launches
    what it can derive honestly from the entry.
    """
    source = server.get("source") or {}
    stype = source.get("type")
    value = source.get("value") or ""
    args = [str(a) for a in server.get("args") or []]
    if not value:
        raise ScanError(f"server {server.get('name')!r}: source.value is empty")
    if stype == "npm":
        return ["npx", "-y", value, *args]
    if stype == "pypi":
        return ["uvx", value, *args]
    raise ScanError(
        f"server {server.get('name')!r}: cannot derive a launch command "
        f"from source type {stype!r} (supported: npm, pypi)"
    )


def invoke_mcpprobe(
    server: dict,
    timeout: float = 600,
    mcpprobe: str | None = None,
) -> dict:
    """Run MCPProbe against one watchlist entry; return its JSON report.

    Raises :class:`RunnerUnreachable` with the reason when MCPProbe
    cannot produce a report at all: executable missing, timeout, exit
    code non-zero, or output that is not the report JSON.
    """
    if mcpprobe:
        exe = [mcpprobe]
    elif shutil.which("mcpprobe"):
        exe = ["mcpprobe"]
    else:
        exe = [sys.executable, "-m", "mcpprobe"]
    argv = exe + [
        "scan",
        "--format", "json",
        "--timeout", str(PER_REQUEST_TIMEOUT),
    ]
    if server.get("transport") == "sse":
        source = server.get("source") or {}
        url = source.get("url") or source.get("value")
        argv += ["--url", str(url)]
    else:
        argv += ["--", *build_command(server)]
    try:
        proc = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout
        )
    except FileNotFoundError as exc:
        raise RunnerUnreachable(
            f"MCPProbe executable not found: {exe[0]}"
        ) from exc
    except subprocess.TimeoutExpired:
        raise RunnerUnreachable(
            f"scan timed out after {timeout:g} seconds before MCPProbe "
            "produced a report (the server may have hung on launch or "
            "during the scan)"
        ) from None
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()
        detail = tail[-1] if tail else "no error output"
        raise RunnerUnreachable(
            f"MCPProbe exited with code {proc.returncode}: {detail}"
        )
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise RunnerUnreachable(
            "MCPProbe's output was not valid JSON; no report was produced"
        ) from None
    if not isinstance(report, dict) or "checks" not in report:
        raise RunnerUnreachable(
            "MCPProbe's output was not a report (no checks list)"
        )
    return report


def _report_date(report: dict, fallback: date) -> date:
    generated = report.get("generated_at") or ""
    if _DATE_PREFIX.match(generated):
        try:
            return date.fromisoformat(generated[:10])
        except ValueError:
            pass
    return fallback


def _stored_checks(report: dict) -> list[dict]:
    """Normalise a report's checks to the stored shape, all 11 ids.

    MCPProbe reports every registered check, but if a check is ever
    missing from a report the stored entry still has to cover the
    rubric, so the gap is recorded as ``not_run`` with the reason
    stated, never silently dropped or invented as a result.
    """
    by_id = {}
    for check in report.get("checks") or []:
        if isinstance(check, dict) and check.get("id") in RUBRIC:
            by_id[check["id"]] = check
    stored = []
    for cid in RUBRIC:
        check = by_id.get(cid)
        if check is None:
            stored.append({
                "id": cid,
                "status": "not_run",
                "severity": "info",
                "detail": "MCPProbe did not report this check.",
            })
        else:
            stored.append({
                "id": cid,
                "status": check.get("status", "not_run"),
                "severity": check.get("severity", "info"),
                "detail": check.get("detail", ""),
            })
    return stored


def _classify(report: dict) -> tuple[str, str | None]:
    """Decide what a report means: ("scanned", None) or ("unreachable", reason)."""
    checks = _stored_checks(report)
    measured = [c for c in checks if c["status"] != "not_run"]
    if report.get("status") == "scaffold":
        return "unreachable", (
            "MCPProbe did not connect to this server (report status "
            "'scaffold'), so no check was run and nothing was measured"
        )
    if not measured:
        return "unreachable", (
            "the scan ran but every check reported not_run; "
            "nothing was measured"
        )
    handshake = next(c for c in checks if c["id"] == HANDSHAKE_ID)
    if handshake["status"] == "fail" and all(
        c["id"] == "security.remote_auth" or c["status"] == "not_run"
        for c in checks
        if c["id"] != HANDSHAKE_ID
    ):
        # The handshake failed and no server-dependent check ran.
        # The only results that can accompany a dead handshake are
        # server-free notes like the stdio remote-auth pass, which is
        # a statement about the transport, not a measurement of this
        # server. Nothing about the server was measured.
        return "unreachable", (
            "the server did not answer the MCP initialize handshake, "
            f"so no other check could run: {handshake['detail']}"
        )
    if handshake["status"] == "fail" and _LAUNCH_FAILURE.search(
        handshake["detail"]
    ):
        # The server process never launched (its executable was not
        # there to run), so the remaining measured checks are the
        # ones that need no server at all, like the stdio remote-auth
        # note. A launch failure is a failed scan, not a measurement
        # of the server, however many local checks reported.
        return "unreachable", (
            "the server process could not be launched, so the scan "
            f"measured nothing about it: {handshake['detail']}"
        )
    return "scanned", None


def _apply_scanned(
    data: dict, server: dict, report: dict, scan_date: date
) -> dict:
    checks = _stored_checks(report)
    score, grade = grade_checks(checks)
    day = _report_date(report, scan_date).isoformat()
    version = (report.get("tool") or {}).get("version") or "unknown"
    server["status"] = "scanned"
    server["checks"] = checks
    server["score"] = score
    server["grade"] = grade
    server["scanner"] = {"name": "mcpprobe", "version": version}
    server["last_scan"] = day
    server["last_attempt"] = day
    server["attempt_error"] = None
    history = [p for p in server.get("history") or [] if p.get("date") != day]
    history.append({"date": day, "score": score, "grade": grade})
    history.sort(key=lambda p: p.get("date", ""))
    server["history"] = history
    data["updated"] = day
    return {
        "name": server.get("name"),
        "outcome": "scanned",
        "score": score,
        "grade": grade,
        "date": day,
        "reason": None,
    }


def _apply_unreachable(
    data: dict, server: dict, reason: str, scan_date: date
) -> dict:
    day = scan_date.isoformat()
    server["status"] = "unreachable"
    server["checks"] = None
    server["score"] = None
    server["grade"] = None
    server["scanner"] = None
    server["last_attempt"] = day
    server["attempt_error"] = reason[:500]
    # last_scan, scan_report and history are deliberately untouched:
    # they describe the last successful scan, and a failed attempt
    # does not rewrite that past.
    data["updated"] = day
    return {
        "name": server.get("name"),
        "outcome": "unreachable",
        "score": None,
        "grade": None,
        "date": day,
        "reason": reason,
    }


def run_scan_all(
    data: dict,
    *,
    scan_date: date | None = None,
    timeout: float = 600,
    invoke=None,
) -> list[dict]:
    """Scan every watchlist server, recording each outcome in ``data``.

    One server's failure never blocks the others: a scan that cannot
    even be set up (an entry whose launch command cannot be derived)
    is recorded for that server as unreachable with the configuration
    problem as the reason, and a scan that fails at runtime is
    recorded by :func:`run_scan` the same way. Only programming errors
    propagate. Returns the per-server summaries in watchlist order.
    Nothing is written to disk here; the caller validates the full
    data and writes once, so a batch that would not validate never
    reaches the file.
    """
    scan_date = scan_date or date.today()
    summaries = []
    for server in list(data.get("servers") or []):
        name = server.get("name")
        try:
            summaries.append(
                run_scan(
                    data, name,
                    scan_date=scan_date, timeout=timeout, invoke=invoke,
                )
            )
        except ScanError as exc:
            summaries.append(
                _apply_unreachable(data, server, str(exc), scan_date)
            )
    return summaries


def run_scan(
    data: dict,
    name: str,
    *,
    scan_date: date | None = None,
    timeout: float = 600,
    invoke=None,
) -> dict:
    """Scan one watchlist server and record the outcome in ``data``.

    ``invoke`` is the function that produces an MCPProbe report dict
    for a server entry; it defaults to :func:`invoke_mcpprobe` and is
    injectable so tests never launch a real server. Returns a summary
    dict with the outcome. Raises :class:`ScanError` when the named
    server is not on the watchlist or its entry cannot be launched;
    in that case ``data`` is left unchanged.
    """
    scan_date = scan_date or date.today()
    server = next(
        (s for s in data.get("servers") or [] if s.get("name") == name),
        None,
    )
    if server is None:
        raise ScanError(f"no watchlist server named {name!r}")
    if server.get("transport") != "sse":
        build_command(server)  # raises ScanError before anything runs
    invoke = invoke or invoke_mcpprobe
    try:
        report = invoke(server, timeout=timeout)
    except RunnerUnreachable as exc:
        return _apply_unreachable(data, server, str(exc), scan_date)
    except subprocess.TimeoutExpired:
        return _apply_unreachable(
            data, server,
            f"scan timed out after {timeout:g} seconds before MCPProbe "
            "produced a report",
            scan_date,
        )
    except OSError as exc:
        return _apply_unreachable(
            data, server, f"scan could not run: {exc}", scan_date
        )
    outcome, reason = _classify(report)
    if outcome == "unreachable":
        return _apply_unreachable(data, server, reason or "", scan_date)
    return _apply_scanned(data, server, report, scan_date)
