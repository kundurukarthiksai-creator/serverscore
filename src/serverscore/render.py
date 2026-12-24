"""Render the scoreboard as one self-contained HTML page.

Pure stdlib. The output is a single HTML file with inline CSS and no
JavaScript, no external fonts, and no external assets of any kind, so
it can be hosted anywhere static or opened from disk.

Honesty rules baked into the renderer:

- Scanned servers are ranked by score, highest first.
- Unscanned servers are listed after every scored server, shown with
  an "Unscanned" badge and an em dash where a score would go. They are
  never given a 0, a grade, or a rank.
- Unreachable servers (a scan was attempted and failed) are listed
  after the scored servers too, shown with an "Unreachable" badge, the
  attempt date, and the recorded reason. A failed scan is not a score:
  they are never given a 0, a grade, or a rank either.
- Every score shown is the score stored in the data file, which the
  validator has already recomputed from the per-check results.
- The change indicator (sparkline plus movement since the previous
  scan) is drawn only from stored history points, and only when at
  least two exist. A server with a single scan shows no movement
  indicator: one point has no direction, and a flat line would be a
  fabrication.
"""

from __future__ import annotations

import html
from datetime import date

from .grading import RUBRIC

_CSS = """
:root { color-scheme: light dark; }
* { box-sizing: border-box; }
body { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
       margin: 0; padding: 2rem 1rem 4rem; line-height: 1.5; }
main { max-width: 62rem; margin: 0 auto; }
h1 { font-size: 1.6rem; margin-bottom: 0.25rem; }
h2 { font-size: 1.15rem; margin-top: 2.5rem; }
.tagline { opacity: 0.8; margin-top: 0; }
table { border-collapse: collapse; width: 100%; margin-top: 1rem; }
th, td { border: 1px solid #8886; padding: 0.45rem 0.6rem; text-align: left;
         vertical-align: top; }
th { font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.04em; }
td.score { font-weight: 700; white-space: nowrap; }
.badge { display: inline-block; padding: 0.05rem 0.5rem; border-radius: 1rem;
         border: 1px solid currentColor; font-size: 0.8rem; white-space: nowrap; }
.grade-A { color: #1a7f37; } .grade-B { color: #2f6f2f; }
.grade-C { color: #9a6700; } .grade-D { color: #bc4c00; }
.grade-F { color: #cf222e; }
.st-pass { color: #1a7f37; } .st-warn { color: #9a6700; }
.st-fail { color: #cf222e; } .st-not_run { opacity: 0.6; }
.change { font-size: 0.85rem; white-space: nowrap; }
.change-up { color: #1a7f37; } .change-down { color: #cf222e; }
.change-flat { opacity: 0.7; }
.spark { font-family: inherit; letter-spacing: 0.1em; }
.unscanned { opacity: 0.75; }
.unreachable { opacity: 0.85; }
section.server { border: 1px solid #8886; border-radius: 0.5rem;
                 padding: 1rem 1.25rem; margin-top: 1.25rem; }
section.server h3 { margin-top: 0; }
.meta { font-size: 0.9rem; opacity: 0.85; }
footer { margin-top: 3rem; font-size: 0.85rem; opacity: 0.75; }
""".strip()


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _sorted_servers(servers: list[dict]) -> list[dict]:
    scanned = [s for s in servers if s.get("status") == "scanned"]
    unreachable = [s for s in servers if s.get("status") == "unreachable"]
    unscanned = [
        s for s in servers if s.get("status") not in ("scanned", "unreachable")
    ]
    scanned.sort(key=lambda s: (-(s.get("score") or 0), s.get("name", "")))
    unreachable.sort(key=lambda s: s.get("name", ""))
    unscanned.sort(key=lambda s: s.get("name", ""))
    return scanned + unreachable + unscanned


def _source_label(server: dict) -> str:
    source = server.get("source") or {}
    value = _esc(source.get("value", ""))
    url = source.get("url")
    if url:
        return f'<a href="{_esc(url)}">{value}</a>'
    return value


#: Block characters for the history sparkline, low to high.
_SPARK_BLOCKS = "▁▂▃▄▅▆▇█"


def _history_points(server: dict) -> list[dict]:
    """Stored history points, oldest first, as the data recorded them."""
    return sorted(
        server.get("history") or [], key=lambda p: p.get("date", "")
    )


def _sparkline(server: dict) -> str:
    """A text sparkline of the stored score history, or "".

    Drawn only from stored history points, and only when at least two
    exist: a single scan has no shape, so nothing is drawn rather than
    a fabricated flat line. Scores map onto the fixed 0-100 scale, so
    heights are comparable across servers.
    """
    points = _history_points(server)
    if len(points) < 2:
        return ""
    chars = "".join(
        _SPARK_BLOCKS[
            min(
                len(_SPARK_BLOCKS) - 1,
                max(0, int((p.get("score") or 0) / 100 * len(_SPARK_BLOCKS))),
            )
        ]
        for p in points
    )
    title = ", ".join(
        f"{p.get('date')}: {p.get('score'):.1f}" for p in points
    )
    return (
        f' <span class="spark" title="Score history: {_esc(title)}">'
        f"{chars}</span>"
    )


def _change_cell(server: dict) -> str:
    """Grade/score movement since the previous scan, from history only.

    With fewer than two stored history points there is no previous
    scan to move from, so the cell says so instead of inventing a
    flat "no change".
    """
    points = _history_points(server)
    if server.get("status") != "scanned" or len(points) < 2:
        return "&mdash;"
    prev, last = points[-2], points[-1]
    delta = (last.get("score") or 0) - (prev.get("score") or 0)
    if delta > 0:
        arrow, cls = "▲", "change-up"
    elif delta < 0:
        arrow, cls = "▼", "change-down"
    else:
        arrow, cls = "■", "change-flat"
    grade_part = ""
    if last.get("grade") != prev.get("grade"):
        grade_part = (
            f" ({_esc(prev.get('grade'))} &rarr; {_esc(last.get('grade'))})"
        )
    return (
        f'<span class="change {cls}">{arrow} {delta:+.1f}{grade_part}</span>'
        f" since {_esc(prev.get('date'))}"
    )


def _summary_row(rank: int | None, server: dict) -> str:
    name = _esc(server.get("name", ""))
    if server.get("status") == "scanned":
        grade = _esc(server.get("grade"))
        return (
            "<tr>"
            f"<td>{rank}</td>"
            f"<td>{name}</td>"
            f"<td>{_source_label(server)}</td>"
            f"<td>{_esc(server.get('transport', ''))}</td>"
            f'<td class="score">{server.get("score"):.1f} '
            f'<span class="grade-{grade}">({grade})</span>'
            f"{_sparkline(server)}</td>"
            f"<td>{_change_cell(server)}</td>"
            f"<td>{_esc(server.get('last_scan', ''))}</td>"
            "</tr>"
        )
    if server.get("status") == "unreachable":
        return (
            '<tr class="unreachable">'
            "<td>&mdash;</td>"
            f"<td>{name}</td>"
            f"<td>{_source_label(server)}</td>"
            f"<td>{_esc(server.get('transport', ''))}</td>"
            '<td><span class="badge">Unreachable</span> &mdash;</td>'
            "<td>&mdash;</td>"
            f"<td>scan attempted {_esc(server.get('last_attempt', ''))}, "
            "failed</td>"
            "</tr>"
        )
    return (
        '<tr class="unscanned">'
        "<td>&mdash;</td>"
        f"<td>{name}</td>"
        f"<td>{_source_label(server)}</td>"
        f"<td>{_esc(server.get('transport', ''))}</td>"
        '<td><span class="badge">Unscanned</span> &mdash;</td>'
        "<td>&mdash;</td>"
        "<td>not yet scanned</td>"
        "</tr>"
    )


def _check_rows(server: dict) -> str:
    rows = []
    for check in server.get("checks") or []:
        rule = RUBRIC.get(check.get("id", ""), {})
        status = _esc(check.get("status", ""))
        rows.append(
            "<tr>"
            f"<td>{_esc(rule.get('name', check.get('id', '')))}</td>"
            f"<td>{_esc(rule.get('category', ''))}</td>"
            f"<td>{_esc(rule.get('weight', ''))}</td>"
            f'<td class="st-{status}">{status}</td>'
            f"<td>{_esc(check.get('detail', ''))}</td>"
            "</tr>"
        )
    return "\n".join(rows)


def _history_line(server: dict) -> str:
    history = server.get("history") or []
    if not history:
        return ""
    points = ", ".join(
        f"{_esc(p.get('date'))}: {p.get('score'):.1f} ({_esc(p.get('grade'))})"
        for p in sorted(history, key=lambda p: p.get("date", ""))
    )
    return f'<p class="meta">Ranking history: {points}</p>'


def _detail_section(server: dict) -> str:
    name = _esc(server.get("name", ""))
    if server.get("status") == "unreachable":
        last_scan = server.get("last_scan")
        last_scan_line = (
            f" &middot; Last successful scan: {_esc(last_scan)}"
            if last_scan else ""
        )
        return (
            '<section class="server unreachable">'
            f"<h3>{name} <span class=\"badge\">Unreachable</span></h3>"
            f'<p class="meta">Source: {_source_label(server)} &middot; '
            f"Transport: {_esc(server.get('transport', ''))} &middot; "
            f"Scan attempted: {_esc(server.get('last_attempt', ''))}"
            f"{last_scan_line}</p>"
            f"<p>Why the scan failed: {_esc(server.get('attempt_error', ''))}</p>"
            f"{_history_line(server)}"
            "<p>No score is shown, because no scan completed. "
            "Unreachable is a failed measurement, not a zero.</p>"
            "</section>"
        )
    if server.get("status") != "scanned":
        return (
            '<section class="server unscanned">'
            f"<h3>{name} <span class=\"badge\">Unscanned</span></h3>"
            f'<p class="meta">Source: {_source_label(server)} &middot; '
            f"Transport: {_esc(server.get('transport', ''))}</p>"
            "<p>This server is on the watchlist but has not been scanned "
            "yet. No score is shown, because no score has been measured. "
            "Unscanned is a state, not a zero.</p>"
            "</section>"
        )
    scanner = server.get("scanner") or {}
    scan_report = server.get("scan_report")
    report_line = ""
    if scan_report:
        report_line = (
            f' &middot; Scan record: <a href="{_esc(scan_report)}">'
            "MCPProbe report</a>"
        )
    return (
        '<section class="server">'
        f"<h3>{name} &mdash; {server.get('score'):.1f} "
        f'<span class="grade-{_esc(server.get("grade"))}">'
        f"({_esc(server.get('grade'))})</span></h3>"
        f'<p class="meta">Source: {_source_label(server)} &middot; '
        f"Transport: {_esc(server.get('transport', ''))} &middot; "
        f"Last scan: {_esc(server.get('last_scan', ''))} &middot; "
        f"Scanner: {_esc(scanner.get('name', ''))} "
        f"{_esc(scanner.get('version', ''))}{report_line}</p>"
        f"{_history_line(server)}"
        "<table><thead><tr><th>Check</th><th>Category</th><th>Weight</th>"
        "<th>Result</th><th>Detail</th></tr></thead>"
        f"<tbody>{_check_rows(server)}</tbody></table>"
        "</section>"
    )


def render_html(data: dict, today: date | None = None) -> str:
    """Render the full scoreboard page from scoreboard data."""
    today = today or date.today()
    servers = _sorted_servers(list(data.get("servers") or []))
    rows = []
    rank = 0
    for server in servers:
        if server.get("status") == "scanned":
            rank += 1
            rows.append(_summary_row(rank, server))
        else:
            rows.append(_summary_row(None, server))
    details = "\n".join(_detail_section(s) for s in servers)
    updated = data.get("updated") or today.isoformat()
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ServerScore: a public scoreboard for MCP servers</title>
<style>{_CSS}</style>
</head>
<body>
<main>
<h1>ServerScore</h1>
<p class="tagline">A living public scoreboard for MCP servers, graded by
<a href="https://github.com/kundurukarthiksai-creator/mcpprobe">MCPProbe</a>
scans. Every score on this page was measured by a real scan. A server
that has not been scanned is shown as unscanned, and a server whose
scan failed is shown as unreachable with the reason, never as zero.</p>
<p class="meta">Scoreboard data updated: {_esc(updated)}</p>
<table>
<thead><tr><th>Rank</th><th>Server</th><th>Source</th><th>Transport</th>
<th>Score</th><th>Change</th><th>Last scan</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody>
</table>
<h2>Report cards</h2>
{details}
<footer>
<p>Rubric: 11 MCPProbe checks, weights summing to 100 (protocol 20,
tools 20, errors 16, security 44). Pass earns the full weight, warn
earns half, fail earns nothing, not_run is excluded from the
denominator. Grades: A &ge; 90, B &ge; 80, C &ge; 70, D &ge; 60,
F &lt; 60. Scores are recomputed from the stored per-check results by
the ServerScore validator; a score that does not match its checks
cannot enter the data file.</p>
</footer>
</main>
</body>
</html>
"""
