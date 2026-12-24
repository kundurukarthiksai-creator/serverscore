import re

from serverscore.render import render_html


def _row_for(page: str, name: str) -> str:
    match = re.search(
        rf"<tr[^>]*>(?:(?!</tr>).)*{re.escape(name)}.*?</tr>",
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


def test_scanned_server_shows_measured_score(scoreboard_data):
    page = render_html(scoreboard_data)
    row = _row_for(page, "server-everything")
    assert "84.0" in row
    assert "(B)" in row
    assert "2026-12-23" in row
    # Ranked first: it is the only scored server so far.
    assert "<td>1</td>" in row


def test_unscanned_servers_render_as_unscanned_never_zero(scoreboard_data):
    page = render_html(scoreboard_data)
    for name in ("server-filesystem", "server-github"):
        row = _row_for(page, name)
        assert "Unscanned" in row
        assert "0.0" not in row
        assert "(F)" not in row
        # No rank for an unscanned server.
        assert "<td>1</td>" not in row
    # The detail section says the quiet part out loud.
    assert "Unscanned is a state, not a zero" in page


def test_unscanned_listed_after_scored(scoreboard_data):
    page = render_html(scoreboard_data)
    assert page.index("server-everything") < page.index("server-filesystem")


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
