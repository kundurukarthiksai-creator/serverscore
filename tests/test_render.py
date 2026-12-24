import re

from serverscore.render import render_html


def _row_for(page: str, name: str) -> str:
    # The name cell is an exact <td>name</td> match: a bare substring
    # search would let "server-git" match the "server-github" row.
    match = re.search(
        rf"<tr[^>]*>(?:(?!</tr>).)*<td>{re.escape(name)}</td>.*?</tr>",
        page,
        flags=re.DOTALL,
    )
    assert match, f"no summary row found for {name}"
    return match.group(0)


def test_page_is_self_contained(scoreboard_data):
    page = render_html(scoreboard_data)
    assert "<script" not in page
    assert "<link" not in page
    assert "<img" not in page
    # No external assets are loaded: no src attributes at all. The only
    # URLs in the page are plain hyperlinks (and text inside check
    # details quoted from the scan itself).
    assert "src=" not in page


def _entry(name, status, **overrides):
    base = {
        "name": name,
        "source": {"type": "npm", "value": f"pkg-{name}", "url": None},
        "transport": "stdio",
        "status": status,
        "last_scan": None,
        "last_attempt": None,
        "attempt_error": None,
        "scanner": None,
        "checks": None,
        "score": None,
        "grade": None,
        "history": [],
    }
    base.update(overrides)
    return base


def _board(servers):
    return {"format_version": 1, "updated": "2026-12-24", "servers": servers}


def test_scanned_server_shows_measured_score(scoreboard_data):
    page = render_html(scoreboard_data)
    row = _row_for(page, "server-everything")
    assert "84.0" in row
    assert "(B)" in row
    assert "2026-12-23" in row


def test_unscanned_servers_render_as_unscanned_never_zero(scoreboard_data):
    # State-driven: whichever bundled servers are currently unscanned
    # must render as unscanned, never as a zero or an F.
    page = render_html(scoreboard_data)
    for server in scoreboard_data["servers"]:
        if server["status"] != "unscanned":
            continue
        row = _row_for(page, server["name"])
        assert "Unscanned" in row
        assert "0.0" not in row
        assert "(F)" not in row
        assert "<td>1</td>" not in row


def test_unscanned_synthetic_renders_with_the_explanation():
    page = render_html(_board([_entry("srv-new", "unscanned")]))
    row = _row_for(page, "srv-new")
    assert "Unscanned" in row
    assert "0.0" not in row
    # The detail section says the quiet part out loud.
    assert "Unscanned is a state, not a zero" in page


def test_unreachable_renders_with_reason_never_zero():
    page = render_html(_board([
        _entry(
            "srv-down", "unreachable",
            last_attempt="2026-12-24",
            attempt_error="the server did not answer the handshake",
        )
    ]))
    row = _row_for(page, "srv-down")
    assert "Unreachable" in row
    assert "0.0" not in row
    assert "(F)" not in row
    assert "<td>1</td>" not in row
    assert "2026-12-24" in row
    assert "the server did not answer the handshake" in page
    assert "Unreachable is a failed measurement, not a zero" in page


def test_ordering_scanned_then_unreachable_then_unscanned():
    scanned = _entry(
        "srv-scored", "scanned",
        last_scan="2026-12-24", last_attempt="2026-12-24",
        scanner={"name": "mcpprobe", "version": "0.1.0"},
        checks=[], score=50.0, grade="F",
        history=[{"date": "2026-12-24", "score": 50.0, "grade": "F"}],
    )
    page = render_html(_board([
        _entry("srv-new", "unscanned"),
        _entry(
            "srv-down", "unreachable",
            last_attempt="2026-12-24", attempt_error="boom",
        ),
        scanned,
    ]))
    assert page.index("srv-scored") < page.index("srv-down")
    assert page.index("srv-down") < page.index("srv-new")
    # Only the scored server carries a rank.
    assert "<td>1</td>" in _row_for(page, "srv-scored")


def test_report_card_shows_every_check(scoreboard_data):
    page = render_html(scoreboard_data)
    for fragment in (
        "Initialize handshake",
        "Tool-description poisoning",
        "State mutation on read-named tools",
        "get-resource-reference",
        "Ranking history: 2026-12-23: 84.0 (B)",
    ):
        assert fragment in page


def _scanned_with_history(name, history):
    last = history[-1]
    return _entry(
        name, "scanned",
        last_scan=last["date"], last_attempt=last["date"],
        scanner={"name": "mcpprobe", "version": "0.1.0"},
        checks=[], score=last["score"], grade=last["grade"],
        history=history,
    )


def test_single_scan_shows_no_movement_indicator():
    server = _scanned_with_history("srv-one", [
        {"date": "2026-12-24", "score": 84.0, "grade": "B"},
    ])
    page = render_html(_board([server]))
    row = _row_for(page, "srv-one")
    # One history point: no sparkline, no arrow, no invented flat line.
    assert 'class="spark"' not in page
    assert 'class="change' not in row
    assert "▲" not in row
    assert "▼" not in row


def test_two_scans_show_sparkline_and_change():
    server = _scanned_with_history("srv-two", [
        {"date": "2026-12-20", "score": 70.0, "grade": "C"},
        {"date": "2026-12-24", "score": 84.0, "grade": "B"},
    ])
    page = render_html(_board([server]))
    row = _row_for(page, "srv-two")
    assert 'class="spark"' in row
    assert "▲ +14.0" in row
    assert "C &rarr; B" in row
    assert "since 2026-12-20" in row


def test_score_drop_shows_downward_change():
    server = _scanned_with_history("srv-drop", [
        {"date": "2026-12-20", "score": 96.0, "grade": "A"},
        {"date": "2026-12-24", "score": 84.0, "grade": "B"},
    ])
    row = _row_for(render_html(_board([server])), "srv-drop")
    assert "▼ -12.0" in row
    assert "A &rarr; B" in row


def test_equal_scores_show_flat_change_without_grade_arrow():
    server = _scanned_with_history("srv-flat", [
        {"date": "2026-12-20", "score": 84.0, "grade": "B"},
        {"date": "2026-12-24", "score": 84.0, "grade": "B"},
    ])
    row = _row_for(render_html(_board([server])), "srv-flat")
    assert "■ +0.0" in row
    assert "&rarr;" not in row


def test_sparkline_uses_only_stored_history():
    server = _scanned_with_history("srv-hist", [
        {"date": "2026-12-18", "score": 50.0, "grade": "F"},
        {"date": "2026-12-20", "score": 75.0, "grade": "C"},
        {"date": "2026-12-24", "score": 100.0, "grade": "A"},
    ])
    page = render_html(_board([server]))
    # The sparkline tooltip lists exactly the three stored points.
    assert (
        "Score history: 2026-12-18: 50.0, 2026-12-20: 75.0, "
        "2026-12-24: 100.0"
    ) in page


def test_html_is_escaped():
    data = {
        "format_version": 1,
        "updated": "2026-12-23",
        "servers": [
            {
                "name": "<script>alert(1)</script>",
                "source": {"type": "npm", "value": "x", "url": None},
                "transport": "stdio",
                "status": "unscanned",
                "last_scan": None,
                "scanner": None,
                "checks": None,
                "score": None,
                "grade": None,
                "history": [],
            }
        ],
    }
    page = render_html(data)
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page
