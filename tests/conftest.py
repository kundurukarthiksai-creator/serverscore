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
