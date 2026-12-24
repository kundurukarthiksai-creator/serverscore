import json
from pathlib import Path

from serverscore.validate import validate_file, validate_scoreboard

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = REPO_ROOT / "data" / "scoreboard.json"
SCHEMA_FILE = REPO_ROOT / "schema" / "scoreboard.schema.json"


def test_bundled_data_is_valid(scoreboard_data):
    assert validate_scoreboard(scoreboard_data) == []


def test_bundled_data_file_is_valid():
    assert validate_file(DATA_FILE) == []


def test_schema_file_is_valid_json():
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    assert schema["title"].startswith("ServerScore")
    server_required = set(schema["$defs"]["server"]["required"])
    assert {"name", "source", "transport", "status", "checks", "score",
            "grade", "history"} <= server_required


def test_wrong_format_version_rejected(fresh_copy):
    fresh_copy["format_version"] = 99
    errors = validate_scoreboard(fresh_copy)
    assert any("format_version" in e for e in errors)


def test_unscanned_server_with_score_rejected(synthetic_unscanned):
    data, unscanned = synthetic_unscanned
    unscanned["score"] = 0
    unscanned["grade"] = "F"
    errors = validate_scoreboard(data)
    assert any("unscanned" in e and "score" in e for e in errors)


def test_hand_edited_score_rejected(fresh_copy):
    scanned = next(
        s for s in fresh_copy["servers"] if s["status"] == "scanned"
    )
    scanned["score"] = 100.0
    scanned["grade"] = "A"
    errors = validate_scoreboard(fresh_copy)
    assert any("does not match" in e for e in errors)


def test_missing_check_rejected(fresh_copy):
    scanned = next(
        s for s in fresh_copy["servers"] if s["status"] == "scanned"
    )
    scanned["checks"] = scanned["checks"][:-1]
    errors = validate_scoreboard(fresh_copy)
    assert any("exactly the 11" in e for e in errors)


def test_unknown_check_id_rejected(fresh_copy):
    scanned = next(
        s for s in fresh_copy["servers"] if s["status"] == "scanned"
    )
    scanned["checks"][0]["id"] = "made.up"
    errors = validate_scoreboard(fresh_copy)
    assert any("unknown check id" in e for e in errors)


def test_bad_scan_date_rejected(fresh_copy):
    scanned = next(
        s for s in fresh_copy["servers"] if s["status"] == "scanned"
    )
    scanned["last_scan"] = "23/12/2026"
    errors = validate_scoreboard(fresh_copy)
    assert any("last_scan" in e for e in errors)


def test_duplicate_server_names_rejected(fresh_copy):
    fresh_copy["servers"].append(fresh_copy["servers"][0])
    errors = validate_scoreboard(fresh_copy)
    assert any("unique" in e for e in errors)


def test_missing_file_reports_error(tmp_path):
    errors = validate_file(tmp_path / "nope.json")
    assert errors


def _make_unreachable(server):
    server["status"] = "unreachable"
    server["last_attempt"] = "2026-12-24"
    server["attempt_error"] = "the server did not answer the handshake"
    return server


def test_unreachable_with_reason_is_valid(synthetic_unscanned):
    data, server = synthetic_unscanned
    _make_unreachable(server)
    assert validate_scoreboard(data) == []


def test_unreachable_with_score_rejected(synthetic_unscanned):
    data, server = synthetic_unscanned
    _make_unreachable(server)
    server["score"] = 0
    server["grade"] = "F"
    errors = validate_scoreboard(data)
    assert any("unreachable" in e and "score" in e for e in errors)


def test_unreachable_without_reason_rejected(synthetic_unscanned):
    data, server = synthetic_unscanned
    _make_unreachable(server)
    server["attempt_error"] = None
    errors = validate_scoreboard(data)
    assert any("attempt_error" in e for e in errors)


def test_unreachable_without_attempt_date_rejected(synthetic_unscanned):
    data, server = synthetic_unscanned
    _make_unreachable(server)
    server["last_attempt"] = None
    errors = validate_scoreboard(data)
    assert any("last_attempt" in e for e in errors)


def test_unreachable_keeps_history_of_scanned_server(fresh_copy):
    server = next(
        s for s in fresh_copy["servers"] if s["status"] == "scanned"
    )
    server["status"] = "unreachable"
    server["checks"] = None
    server["score"] = None
    server["grade"] = None
    server["scanner"] = None
    server["last_attempt"] = "2026-12-24"
    server["attempt_error"] = "scan timed out"
    assert validate_scoreboard(fresh_copy) == []
