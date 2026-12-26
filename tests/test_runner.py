"""Tests for the scanner runner.

Every test injects a fake MCPProbe invocation, so no real server is
launched. The paths covered: a graded scan appends score + history,
a partial scan excludes not_run from the denominator, a handshake
failure / scaffold report / timeout / missing executable is recorded
as unreachable with a reason and never as a zero, an unreachable
record preserves earlier history, and a same-day rescan replaces
that day's history point instead of duplicating it.
"""

import json
import subprocess
from datetime import date

import pytest

from serverscore import runner
from serverscore.cli import main as cli_main
from serverscore.grading import RUBRIC, grade_checks
from serverscore.validate import validate_scoreboard

SCAN_DAY = date(2026, 12, 24)

# The bundled data now carries real scans dated 2026-12-26. A batch
# scan recorded *before* stored history would leave those entries
# with a last_scan earlier than their latest history point, which
# the validator rightly rejects, so the scan-all tests run their
# batch on the newest stored date instead.
LATER_DAY = date(2026, 12, 26)
LATER_STAMP = "2026-12-26T06:00:00Z"


def make_report(statuses: dict, *, status="complete", version="0.1.0",
                generated_at="2026-12-24T06:00:00Z"):
    """An MCPProbe-shaped report dict; statuses maps check id -> status."""
    checks = []
    for cid in RUBRIC:
        checks.append({
            "id": cid,
            "category": cid.split(".")[0],
            "name": cid,
            "status": statuses.get(cid, "not_run"),
            "severity": "medium",
            "detail": f"detail for {cid}",
        })
    return {
        "tool": {"name": "mcpprobe", "version": version},
        "target": {"transport": "stdio", "command": ["fake"], "url": None},
        "generated_at": generated_at,
        "status": status,
        "checks": checks,
    }


def all_status(value):
    return {cid: value for cid in RUBRIC}


def invoke_returning(report):
    def invoke(server, timeout=600):
        return report
    return invoke


def invoke_raising(exc):
    def invoke(server, timeout=600):
        raise exc
    return invoke


def entry(data, name):
    return next(s for s in data["servers"] if s["name"] == name)


def test_build_command_for_npm_entry(fresh_copy):
    server = entry(fresh_copy, "server-filesystem")
    command = runner.build_command(server)
    # The entry's args ride along after the package name (a filesystem
    # server's allowed directory); the exact directory is the entry's
    # own data, not the runner's business.
    assert command[:3] == [
        "npx", "-y", "@modelcontextprotocol/server-filesystem",
    ]
    assert command[3:] == list(server.get("args") or [])


def test_build_command_rejects_underivable_source(fresh_copy):
    server = entry(fresh_copy, "server-github")
    server["source"] = {"type": "url", "value": "https://example.com/x"}
    with pytest.raises(runner.ScanError):
        runner.build_command(server)


def test_scan_grades_and_appends_history(fresh_copy):
    report = make_report(all_status("pass"), version="0.2.0")
    summary = runner.run_scan(
        fresh_copy, "server-filesystem",
        scan_date=SCAN_DAY, invoke=invoke_returning(report),
    )
    assert summary["outcome"] == "scanned"
    assert summary["score"] == 100.0
    assert summary["grade"] == "A"
    server = entry(fresh_copy, "server-filesystem")
    assert server["status"] == "scanned"
    assert server["score"] == 100.0
    assert server["scanner"] == {"name": "mcpprobe", "version": "0.2.0"}
    assert server["last_scan"] == "2026-12-24"
    assert server["last_attempt"] == "2026-12-24"
    assert server["attempt_error"] is None
    assert server["history"] == [
        {"date": "2026-12-24", "score": 100.0, "grade": "A"}
    ]
    assert len(server["checks"]) == 11
    assert validate_scoreboard(fresh_copy) == []


def test_scan_partial_excludes_not_run_from_denominator(fresh_copy):
    statuses = all_status("not_run")
    statuses["protocol.handshake"] = "pass"
    statuses["tools.listing"] = "fail"
    statuses["security.description_poisoning"] = "warn"
    report = make_report(statuses)
    summary = runner.run_scan(
        fresh_copy, "server-github",
        scan_date=SCAN_DAY, invoke=invoke_returning(report),
    )
    expected_score, expected_grade = grade_checks(
        runner._stored_checks(report)
    )
    # (12 pass + 0 fail + 6 warn-half) out of (12 + 10 + 12) measured.
    assert expected_score == round(100.0 * 18 / 34, 1)
    assert summary["outcome"] == "scanned"
    assert summary["score"] == expected_score
    assert summary["grade"] == expected_grade
    assert validate_scoreboard(fresh_copy) == []


def test_handshake_failure_is_unreachable_never_zero(synthetic_unscanned):
    data, _server = synthetic_unscanned
    statuses = all_status("not_run")
    statuses["protocol.handshake"] = "fail"
    report = make_report(statuses)
    report["checks"][0]["detail"] = "server exited before answering"
    summary = runner.run_scan(
        data, "server-synthetic",
        scan_date=SCAN_DAY, invoke=invoke_returning(report),
    )
    assert summary["outcome"] == "unreachable"
    server = entry(data, "server-synthetic")
    assert server["status"] == "unreachable"
    assert server["score"] is None
    assert server["grade"] is None
    assert server["checks"] is None
    assert server["last_scan"] is None
    assert server["history"] == []
    assert server["last_attempt"] == "2026-12-24"
    assert "did not answer the MCP initialize handshake" in (
        server["attempt_error"]
    )
    assert "exited before answering" in server["attempt_error"]
    assert validate_scoreboard(data) == []


def test_launch_failure_is_unreachable_never_scored(synthetic_unscanned):
    # The server process never started (its launcher was missing), so
    # the handshake failed with a launch error while the one check
    # that needs no server still passed. That is a failed scan of the
    # scanning setup, not a measurement of the server: unreachable,
    # never a score built from the local checks alone.
    data, _server = synthetic_unscanned
    statuses = all_status("not_run")
    statuses["protocol.handshake"] = "fail"
    statuses["security.remote_auth"] = "pass"
    report = make_report(statuses)
    report["checks"][0]["detail"] = (
        "The initialize handshake did not produce a result: "
        "could not launch server: [Errno 2] No such file or "
        "directory: 'uvx'."
    )
    summary = runner.run_scan(
        data, "server-synthetic",
        scan_date=SCAN_DAY, invoke=invoke_returning(report),
    )
    assert summary["outcome"] == "unreachable"
    server = entry(data, "server-synthetic")
    assert server["status"] == "unreachable"
    assert server["score"] is None
    assert server["grade"] is None
    # The reason names the launch failure itself.
    assert "could not launch server" in server["attempt_error"]
    assert validate_scoreboard(data) == []


def test_handshake_failure_with_only_local_pass_is_unreachable(
    synthetic_unscanned,
):
    # A crashed server (the sqlite pattern): handshake fail, every
    # server-dependent check not_run, and only the stdio remote-auth
    # note passing, because that check describes the transport, not
    # the server. Scoring that as 33.3 would grade a server that was
    # never measured; it is unreachable.
    data, _server = synthetic_unscanned
    statuses = all_status("not_run")
    statuses["protocol.handshake"] = "fail"
    statuses["security.remote_auth"] = "pass"
    report = make_report(statuses)
    report["checks"][0]["detail"] = (
        "The initialize handshake did not produce a result: "
        "TransportError: server closed the connection."
    )
    summary = runner.run_scan(
        data, "server-synthetic",
        scan_date=SCAN_DAY, invoke=invoke_returning(report),
    )
    assert summary["outcome"] == "unreachable"
    server = entry(data, "server-synthetic")
    assert server["score"] is None
    assert "did not answer the MCP initialize handshake" in (
        server["attempt_error"]
    )
    assert validate_scoreboard(data) == []


def test_partial_scan_with_failed_handshake_still_scores(fresh_copy):
    # The opposite edge: the handshake failed but other
    # server-dependent checks genuinely ran and measured things.
    # That is a (bad) measurement, not a failed scan, so it scores.
    statuses = all_status("not_run")
    statuses["protocol.handshake"] = "fail"
    statuses["tools.listing"] = "pass"
    statuses["security.remote_auth"] = "pass"
    report = make_report(statuses)
    summary = runner.run_scan(
        fresh_copy, "server-github",
        scan_date=SCAN_DAY, invoke=invoke_returning(report),
    )
    assert summary["outcome"] == "scanned"
    assert summary["score"] is not None
    assert validate_scoreboard(fresh_copy) == []


def test_scaffold_report_is_unreachable(fresh_copy):
    report = make_report(all_status("not_run"), status="scaffold")
    summary = runner.run_scan(
        fresh_copy, "server-github",
        scan_date=SCAN_DAY, invoke=invoke_returning(report),
    )
    assert summary["outcome"] == "unreachable"
    server = entry(fresh_copy, "server-github")
    assert server["score"] is None
    assert "scaffold" in server["attempt_error"]
    assert validate_scoreboard(fresh_copy) == []


def test_all_not_run_is_unreachable(fresh_copy):
    report = make_report(all_status("not_run"))
    summary = runner.run_scan(
        fresh_copy, "server-github",
        scan_date=SCAN_DAY, invoke=invoke_returning(report),
    )
    assert summary["outcome"] == "unreachable"
    assert entry(fresh_copy, "server-github")["score"] is None
    assert validate_scoreboard(fresh_copy) == []


def test_invoke_timeout_is_unreachable(fresh_copy):
    summary = runner.run_scan(
        fresh_copy, "server-filesystem", scan_date=SCAN_DAY,
        invoke=invoke_raising(subprocess.TimeoutExpired("npx", 600)),
    )
    assert summary["outcome"] == "unreachable"
    server = entry(fresh_copy, "server-filesystem")
    assert "timed out" in server["attempt_error"]
    assert server["score"] is None
    assert validate_scoreboard(fresh_copy) == []


def test_invoke_missing_executable_is_unreachable(fresh_copy):
    summary = runner.run_scan(
        fresh_copy, "server-filesystem", scan_date=SCAN_DAY,
        invoke=invoke_raising(FileNotFoundError("mcpprobe")),
    )
    assert summary["outcome"] == "unreachable"
    assert entry(fresh_copy, "server-filesystem")["score"] is None
    assert validate_scoreboard(fresh_copy) == []


def test_runner_unreachable_reason_is_recorded(fresh_copy):
    summary = runner.run_scan(
        fresh_copy, "server-github", scan_date=SCAN_DAY,
        invoke=invoke_raising(
            runner.RunnerUnreachable("MCPProbe exited with code 1: boom")
        ),
    )
    assert summary["outcome"] == "unreachable"
    server = entry(fresh_copy, "server-github")
    assert server["attempt_error"] == "MCPProbe exited with code 1: boom"
    assert validate_scoreboard(fresh_copy) == []


def test_unreachable_preserves_earlier_history(fresh_copy):
    before = entry(fresh_copy, "server-everything")
    history_before = list(before["history"])
    summary = runner.run_scan(
        fresh_copy, "server-everything", scan_date=SCAN_DAY,
        invoke=invoke_raising(runner.RunnerUnreachable("network down")),
    )
    assert summary["outcome"] == "unreachable"
    server = entry(fresh_copy, "server-everything")
    assert server["status"] == "unreachable"
    assert server["score"] is None
    assert server["history"] == history_before
    assert server["last_scan"] == "2026-12-23"
    assert server["last_attempt"] == "2026-12-24"
    assert validate_scoreboard(fresh_copy) == []


def test_rescan_same_day_replaces_history_point(fresh_copy):
    report = make_report(
        all_status("warn"), generated_at="2026-12-23T06:00:00Z"
    )
    summary = runner.run_scan(
        fresh_copy, "server-everything",
        scan_date=date(2026, 12, 23), invoke=invoke_returning(report),
    )
    assert summary["outcome"] == "scanned"
    server = entry(fresh_copy, "server-everything")
    # Same date as the existing point: replaced, not duplicated.
    assert len(server["history"]) == 1
    assert server["history"][0]["score"] == 50.0
    assert server["score"] == 50.0
    assert validate_scoreboard(fresh_copy) == []


def test_unknown_server_raises_and_changes_nothing(fresh_copy):
    before = json.dumps(fresh_copy, sort_keys=True)
    with pytest.raises(runner.ScanError):
        runner.run_scan(
            fresh_copy, "server-nope", scan_date=SCAN_DAY,
            invoke=invoke_returning(make_report(all_status("pass"))),
        )
    assert json.dumps(fresh_copy, sort_keys=True) == before


def test_scan_all_records_every_server(fresh_copy):
    def invoke(server, timeout=600):
        if server["name"] == "server-filesystem":
            return make_report(
                all_status("warn"), generated_at=LATER_STAMP
            )
        return make_report(all_status("pass"), generated_at=LATER_STAMP)

    summaries = runner.run_scan_all(
        fresh_copy, scan_date=LATER_DAY, invoke=invoke
    )
    # One summary per watchlist entry, in watchlist order.
    assert [s["name"] for s in summaries] == [
        s["name"] for s in fresh_copy["servers"]
    ]
    assert all(s["outcome"] == "scanned" for s in summaries)
    assert entry(fresh_copy, "server-filesystem")["score"] == 50.0
    assert validate_scoreboard(fresh_copy) == []


def test_scan_all_one_failure_never_blocks_others(fresh_copy):
    def invoke(server, timeout=600):
        if server["name"] == "server-filesystem":
            raise runner.RunnerUnreachable("npx exploded")
        return make_report(all_status("pass"), generated_at=LATER_STAMP)

    summaries = runner.run_scan_all(
        fresh_copy, scan_date=LATER_DAY, invoke=invoke
    )
    by_name = {s["name"]: s for s in summaries}
    assert by_name["server-filesystem"]["outcome"] == "unreachable"
    assert by_name["server-everything"]["outcome"] == "scanned"
    assert by_name["server-github"]["outcome"] == "scanned"
    down = entry(fresh_copy, "server-filesystem")
    assert down["status"] == "unreachable"
    assert down["score"] is None
    assert down["attempt_error"] == "npx exploded"
    # The failed server's earlier history survives the batch.
    assert down["history"] == [
        {"date": "2026-12-24", "score": 96.0, "grade": "A"}
    ]
    assert down["last_scan"] == "2026-12-24"
    assert validate_scoreboard(fresh_copy) == []


def test_scan_all_underivable_entry_recorded_not_raised(fresh_copy):
    bad = entry(fresh_copy, "server-github")
    bad["source"] = {"type": "url", "value": "https://example.com/x"}

    summaries = runner.run_scan_all(
        fresh_copy, scan_date=LATER_DAY,
        invoke=invoke_returning(
            make_report(all_status("pass"), generated_at=LATER_STAMP)
        ),
    )
    by_name = {s["name"]: s for s in summaries}
    assert by_name["server-github"]["outcome"] == "unreachable"
    assert "cannot derive a launch command" in (
        by_name["server-github"]["reason"]
    )
    assert by_name["server-everything"]["outcome"] == "scanned"
    assert by_name["server-filesystem"]["outcome"] == "scanned"
    assert validate_scoreboard(fresh_copy) == []


def test_cli_scan_all_writes_once_and_saves_reports(
    tmp_path, fresh_copy, monkeypatch
):
    data_file = tmp_path / "scoreboard.json"
    data_file.write_text(json.dumps(fresh_copy), encoding="utf-8")
    reports_dir = tmp_path / "scans"
    report = make_report(all_status("pass"), generated_at=LATER_STAMP)
    monkeypatch.setattr(
        runner, "invoke_mcpprobe",
        lambda server, timeout=600, mcpprobe=None: report,
    )
    rc = cli_main([
        "scan-all", str(data_file),
        "--reports-dir", str(reports_dir),
        "--scan-report-base",
        "https://example.com/scans",
    ])
    assert rc == 0
    written = json.loads(data_file.read_text(encoding="utf-8"))
    assert validate_scoreboard(written) == []
    for name in (
        "server-everything", "server-filesystem", "server-github"
    ):
        server = entry(written, name)
        assert server["status"] == "scanned"
        assert server["score"] == 100.0
        assert server["scan_report"] == (
            f"https://example.com/scans/{name}-2026-12-26.json"
        )
        saved = reports_dir / f"{name}-2026-12-26.json"
        assert json.loads(saved.read_text(encoding="utf-8")) == report


def test_cli_scan_all_invalid_result_leaves_file_unchanged(
    tmp_path, fresh_copy, monkeypatch
):
    data_file = tmp_path / "scoreboard.json"
    original = json.dumps(fresh_copy, indent=2) + "\n"
    data_file.write_text(original, encoding="utf-8")

    def bad_scan_all(data, **kwargs):
        # A batch result that cannot validate: a scanned entry whose
        # stored score no longer matches its checks.
        summaries = _real_scan_all(data, **kwargs)
        entry(data, "server-github")["score"] = 3.0
        return summaries

    _real_scan_all = runner.run_scan_all
    monkeypatch.setattr(runner, "run_scan_all", bad_scan_all)
    monkeypatch.setattr(
        runner, "invoke_mcpprobe",
        lambda server, timeout=600, mcpprobe=None: make_report(
            all_status("pass")
        ),
    )
    rc = cli_main(["scan-all", str(data_file)])
    assert rc == 1
    assert data_file.read_text(encoding="utf-8") == original


def test_cli_scan_records_result(tmp_path, fresh_copy, monkeypatch):
    data_file = tmp_path / "scoreboard.json"
    data_file.write_text(json.dumps(fresh_copy), encoding="utf-8")
    report = make_report(all_status("pass"))
    monkeypatch.setattr(
        runner, "invoke_mcpprobe",
        lambda server, timeout=600, mcpprobe=None: report,
    )
    assert cli_main(["scan", str(data_file), "server-filesystem"]) == 0
    written = json.loads(data_file.read_text(encoding="utf-8"))
    server = entry(written, "server-filesystem")
    assert server["status"] == "scanned"
    assert server["score"] == 100.0
    assert validate_scoreboard(written) == []
