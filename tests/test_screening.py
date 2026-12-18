import json
from pathlib import Path

import pytest

from backend.screening import JobInput, Result, fixture_placement, screen


ROOT = Path(__file__).resolve().parents[1]
MATCHING = json.loads((ROOT / "matching-cases.json").read_text(encoding="utf-8"))
SHORTLIST = json.loads((ROOT / "shortlist-cases.json").read_text(encoding="utf-8"))


def baseline(**changes):
    return JobInput(**({
        "title": "Python Backend Engineer", "company": "Fixture",
        "description": "Build and maintain Python APIs.", "workplace": "remote",
        "texas": "allowed", "employment": "permanent", "salary_min": 12_500_000,
        "salary_max": 12_500_000,
    } | changes))


@pytest.mark.parametrize("case", MATCHING, ids=[case["posting_excerpt"] for case in MATCHING])
def test_matching_cases(case):
    result = screen(baseline(description=case["posting_excerpt"]))
    assert result.status == case["expected_screen"]
    if result.status == Result.EXCLUDE:
        assert any(finding.excerpt == case["posting_excerpt"] for finding in result.findings)


@pytest.mark.parametrize(("changes", "expected"), [
    ({}, Result.PASS),
    ({"workplace": "hybrid"}, Result.EXCLUDE),
    ({"texas": "excluded"}, Result.EXCLUDE),
    ({"salary_min": 10_999_900, "salary_max": 10_999_900}, Result.EXCLUDE),
    ({"salary_min": 11_000_000, "salary_max": 11_000_000}, Result.PASS),
    ({"salary_min": 10_000_000, "salary_max": 13_500_000}, Result.REVIEW),
    ({"salary_min": None, "salary_max": None}, Result.REVIEW),
    ({"salary_min": None}, Result.REVIEW),
    ({"employment": "contract"}, Result.EXCLUDE),
    ({"employment": "contract_to_hire"}, Result.REVIEW),
    ({"description": "Requires 5 years. Develop Python services for finance."}, Result.PASS),
    ({"description": "Requires 4 years, 7 years preferred."}, Result.PASS),
    ({"description": "Requires 7 years, 4 years preferred."}, Result.EXCLUDE),
    ({"description": "Requires 8 years of experience or 4 years with a degree."}, Result.PASS),
    ({"description": "Requires 8 years of experience or equivalent education."}, Result.REVIEW),
])
def test_phase_one_boundaries(changes, expected):
    assert screen(baseline(**changes)).status == expected


def test_keep_all_exclusions():
    result = screen(baseline(workplace="hybrid", texas="excluded", employment="contract",
                             salary_min=0, salary_max=10_999_900))
    assert [finding.rule for finding in result.findings if finding.level == Result.EXCLUDE] == [
        "Remote only", "Must allow Texas", "Standard contract", "Salary ceiling below $110,000",
    ]


def placement(case, verified_years=None):
    return fixture_placement(
        description=case["description"], alignment=case["alignment"],
        verified_years=verified_years if verified_years is not None else
        SHORTLIST["synthetic_profile"]["verified_relevant_years"],
        years=case["years"], mandatory_years=case["mandatory_years"],
        salary_low=case["salary_low"] * 100, salary_high=case["salary_high"] * 100,
    )


@pytest.mark.parametrize("case", SHORTLIST["examples"], ids=[case["alignment"] for case in SHORTLIST["examples"]])
def test_shortlist_cases(case):
    view, warnings = placement(case)
    assert view == case["expected_view"]
    if case["alignment"] == "domain_gap":
        assert "Salesforce experience missing" in warnings
    if case["alignment"] == "mixed_ai_automation":
        assert warnings == [
            "Pay may fall below $110,000", "Supporting infrastructure ownership",
            "Up to 20 travel days annually", "In-person final interview",
        ]


def test_verified_tenure_changes_fixture_placement():
    case = next(case for case in SHORTLIST["examples"] if case["years"] == 5 and case["mandatory_years"])
    assert placement(case, verified_years=5) == ("daily", [])
    assert screen(baseline(description="Requires 6+ years of experience.")).status == Result.PASS
    view, warnings = placement(case | {"years": 6}, verified_years=2)
    assert view == "opportunities_only"
    assert "Requires 6 years and fixture verifies 2" in warnings
