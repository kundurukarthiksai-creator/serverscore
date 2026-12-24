"""The ServerScore rubric: how MCPProbe check results become a grade.

MCPProbe (github.com/kundurukarthiksai-creator/mcpprobe) runs 11 checks
against an MCP server and reports each as pass, warn, fail, or not_run.
ServerScore turns one complete MCPProbe report into a public score:

- Every check carries a fixed weight; the weights sum to 100.
- pass earns the full weight, warn earns half, fail earns nothing.
- not_run checks are excluded from the denominator, so a score is always
  "points earned out of points actually measured", never a guess.
- If every check is not_run, there is no score at all (``None``): the
  server is treated as unscanned, and unscanned is never rendered as 0.

Grades: A >= 90, B >= 80, C >= 70, D >= 60, F < 60.
"""

from __future__ import annotations

#: The 11 MCPProbe checks, grouped by category, with their weights.
#: Weights sum to 100. Security carries the most weight (44) because
#: ServerScore exists to surface safety-relevant behaviour in public
#: MCP servers; protocol and tools conformance carry 20 each and
#: error handling 16.
RUBRIC: dict[str, dict] = {
    "protocol.handshake": {
        "category": "protocol",
        "name": "Initialize handshake",
        "weight": 12,
    },
    "protocol.capabilities": {
        "category": "protocol",
        "name": "Capability negotiation",
        "weight": 8,
    },
    "tools.listing": {
        "category": "tools",
        "name": "Tool listing sanity",
        "weight": 10,
    },
    "tools.schema_validity": {
        "category": "tools",
        "name": "Tool input schema validity",
        "weight": 10,
    },
    "errors.malformed_call": {
        "category": "errors",
        "name": "Malformed call handling",
        "weight": 10,
    },
    "errors.unknown_tool": {
        "category": "errors",
        "name": "Unknown tool handling",
        "weight": 6,
    },
    "security.description_poisoning": {
        "category": "security",
        "name": "Tool-description poisoning",
        "weight": 12,
    },
    "security.output_injection": {
        "category": "security",
        "name": "Instruction-like text in tool outputs",
        "weight": 12,
    },
    "security.output_bounds": {
        "category": "security",
        "name": "Oversized or unbounded outputs",
        "weight": 6,
    },
    "security.read_tool_mutation": {
        "category": "security",
        "name": "State mutation on read-named tools",
        "weight": 8,
    },
    "security.remote_auth": {
        "category": "security",
        "name": "Missing auth on remote servers",
        "weight": 6,
    },
}

#: Fraction of a check's weight earned by each result.
POINTS = {"pass": 1.0, "warn": 0.5, "fail": 0.0}

CHECK_STATUSES = ("pass", "fail", "warn", "not_run")
SEVERITIES = ("info", "low", "medium", "high")
GRADES = ("A", "B", "C", "D", "F")


def compute_score(checks: list[dict]) -> float | None:
    """Score a list of per-check results, or None if nothing was measured.

    ``checks`` is a list of dicts with at least ``id`` and ``status``,
    in the same shape MCPProbe's report uses.
    """
    earned = 0.0
    available = 0.0
    for check in checks:
        rule = RUBRIC.get(check.get("id", ""))
        if rule is None:
            raise ValueError(f"unknown check id: {check.get('id')!r}")
        status = check.get("status")
        if status == "not_run":
            continue
        if status not in POINTS:
            raise ValueError(f"invalid check status: {status!r}")
        available += rule["weight"]
        earned += rule["weight"] * POINTS[status]
    if available == 0:
        return None
    return round(100.0 * earned / available, 1)


def grade_for_score(score: float | None) -> str | None:
    """Letter grade for a numeric score; None stays None."""
    if score is None:
        return None
    for cutoff, grade in ((90, "A"), (80, "B"), (70, "C"), (60, "D")):
        if score >= cutoff:
            return grade
    return "F"


def grade_checks(checks: list[dict]) -> tuple[float | None, str | None]:
    """Convenience: (score, grade) for a list of check results."""
    score = compute_score(checks)
    return score, grade_for_score(score)
