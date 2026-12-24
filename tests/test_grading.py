from serverscore.grading import RUBRIC, compute_score, grade_checks, grade_for_score


def _checks(**overrides):
    """All 11 checks passing, with per-id status overrides applied."""
    checks = [
        {"id": cid, "status": "pass", "severity": "info", "detail": ""}
        for cid in RUBRIC
    ]
    for check in checks:
        if check["id"] in overrides:
            check["status"] = overrides[check["id"]]
    return checks


def test_rubric_weights_sum_to_100():
    assert sum(rule["weight"] for rule in RUBRIC.values()) == 100
    assert len(RUBRIC) == 11


def test_all_pass_is_100_and_grade_a():
    score, grade = grade_checks(_checks())
    assert score == 100.0
    assert grade == "A"


def test_warn_earns_half_weight():
    # security.description_poisoning weighs 12; a warn earns 6.
    score, _ = grade_checks(
        _checks(**{"security.description_poisoning": "warn"})
    )
    assert score == 94.0


def test_fail_earns_nothing():
    score, grade = grade_checks(
        _checks(**{"protocol.handshake": "fail"})
    )
    assert score == 88.0
    assert grade == "B"


def test_not_run_is_excluded_from_denominator():
    checks = _checks(**{"protocol.handshake": "not_run"})
    score, grade = grade_checks(checks)
    assert score == 100.0
    assert grade == "A"


def test_all_not_run_has_no_score():
    checks = _checks(**{cid: "not_run" for cid in RUBRIC})
    score, grade = grade_checks(checks)
    assert score is None
    assert grade is None


def test_grade_bands():
    assert grade_for_score(90.0) == "A"
    assert grade_for_score(89.9) == "B"
    assert grade_for_score(80.0) == "B"
    assert grade_for_score(70.0) == "C"
    assert grade_for_score(60.0) == "D"
    assert grade_for_score(59.9) == "F"
    assert grade_for_score(None) is None


def test_reference_scan_scores_84_b(scanned_server):
    # The recorded MCPProbe scan of server-everything, 2026-12-23:
    # 8 pass, 3 warn, 0 fail must grade to exactly 84.0 / B.
    score, grade = grade_checks(scanned_server["checks"])
    assert score == 84.0
    assert grade == "B"
    assert scanned_server["score"] == score
    assert scanned_server["grade"] == grade


def test_unknown_check_id_rejected():
    checks = _checks()
    checks.append(
        {"id": "made.up", "status": "pass", "severity": "info", "detail": ""}
    )
    try:
        compute_score(checks)
    except ValueError:
        pass
    else:
        raise AssertionError("unknown check id must raise ValueError")
