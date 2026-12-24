import copy
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = REPO_ROOT / "data" / "scoreboard.json"
SCHEMA_FILE = REPO_ROOT / "schema" / "scoreboard.schema.json"


@pytest.fixture()
def scoreboard_data() -> dict:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


@pytest.fixture()
def schema_data() -> dict:
    return json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))


@pytest.fixture()
def scanned_server(scoreboard_data) -> dict:
    return next(
        s for s in scoreboard_data["servers"] if s["status"] == "scanned"
    )


@pytest.fixture()
def fresh_copy(scoreboard_data) -> dict:
    return copy.deepcopy(scoreboard_data)


@pytest.fixture()
def synthetic_unscanned(fresh_copy):
    """(data, server): fresh data plus one synthetic unscanned entry.

    Tests that need an unscanned server use this instead of borrowing
    a bundled entry, so they keep working whatever state the real
    watchlist is in.
    """
    server = {
        "name": "server-synthetic",
        "source": {
            "type": "npm",
            "value": "@example/server-synthetic",
            "url": None,
        },
        "transport": "stdio",
        "status": "unscanned",
        "last_scan": None,
        "last_attempt": None,
        "attempt_error": None,
        "scanner": None,
        "checks": None,
        "score": None,
        "grade": None,
        "history": [],
    }
    fresh_copy["servers"].append(server)
    return fresh_copy, server
