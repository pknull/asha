"""Exercise the coverage decision through the command shared by all harnesses."""

import json
from pathlib import Path
import subprocess
import sys

import pytest


TOOL = Path(__file__).resolve().parents[2] / "plugins/code/tools/acceptance_evidence.py"
CRITERIA = [
    "  New saves round-trip without losing progress.",
    "Load an old save.\nKeep its progress.",
]
CANDIDATE = "working tree sha256:current"


def run_tool(*args):
    result = subprocess.run(
        [sys.executable, str(TOOL), *map(str, args)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


@pytest.fixture
def criteria_file(tmp_path):
    path = tmp_path / "criteria.json"
    path.write_text(json.dumps(CRITERIA), encoding="utf-8")
    return path


def check(criteria_file, rows, *, quality="APPROVED", blocker=None, candidate=CANDIDATE):
    review = {"quality": quality, "results": rows, "blocker": blocker, "candidate": candidate}
    path = criteria_file.with_name("review.json")
    path.write_text(json.dumps(review), encoding="utf-8")
    return run_tool("check", "--candidate", CANDIDATE, criteria_file, path)


def verified(criterion_id, **changes):
    observation = {
        "AC-1": "The save round-trip retained progress.",
        "AC-2": "The historical fixture loaded with its original progress.",
    }[criterion_id]
    return {
        "id": criterion_id,
        "status": "verified",
        "observation": observation,
        "evidence": f"tests.log#{criterion_id}",
        "candidate": CANDIDATE,
        **changes,
    }


def test_lists_criteria_in_original_order_and_wording(criteria_file):
    assert run_tool("criteria", criteria_file) == [
        {"id": f"AC-{number}", "criterion": criterion}
        for number, criterion in enumerate(CRITERIA, 1)
    ]


def test_green_suite_reports_unexercised_old_save_check(criteria_file):
    next_check = "Load the historical fixture and assert its progress."
    result = check(criteria_file, [
        verified("AC-1"),
        {
            "id": "AC-2",
            "status": "unverified",
            "observation": "The passing suite only creates new saves.",
            "next_check": next_check,
        },
    ])
    assert result["verdict"] == "NEEDS WORK"
    old_save = result["results"][1]
    assert old_save["status"] == "unverified"
    assert old_save["criterion"] == CRITERIA[1]
    assert old_save["next_check"] == next_check


@pytest.mark.parametrize("old_save", [
    [],
    [verified("AC-2", evidence=" ")],
    [verified("AC-2", observation="")],
    [verified("AC-2", candidate=None)],
    [verified("AC-2"), verified("AC-2")],
    [verified("AC-2", id="AC-9")],
])
def test_missing_or_unsupported_evidence_withholds_ship(criteria_file, old_save):
    result = check(criteria_file, [verified("AC-1"), *old_save])
    assert result["verdict"] == "NEEDS WORK"
    assert [row["status"] for row in result["results"]] == ["verified", "unverified"]
    assert result["results"][1]["id"] == "AC-2"
    assert result["results"][1]["next_check"]


def test_fix_requires_current_evidence_for_affected_criterion(criteria_file):
    rows = [
        verified("AC-1", observation="Serializer and round-trip assertions unchanged after fix."),
        verified("AC-2", candidate="working tree sha256:before-fix"),
    ]
    stale = check(criteria_file, rows)
    assert stale["verdict"] == "NEEDS WORK"
    assert stale["results"][0]["evidence"] == "tests.log#AC-1"
    assert stale["results"][1]["status"] == "unverified"
    assert "before-fix" in stale["results"][1]["observation"]
    rows[1] = verified("AC-2", evidence="after-fix.log#AC-2")
    assert check(criteria_file, rows)["verdict"] == "SHIP"


def test_current_failure_keeps_counter_evidence_and_withholds_ship(criteria_file):
    result = check(criteria_file, [verified("AC-1"), verified("AC-2", status="failed")])
    assert result["verdict"] == "NEEDS WORK"
    assert result["results"][1]["status"] == "failed"
    assert result["results"][1]["evidence"] == "tests.log#AC-2"


def test_readiness_also_requires_quality_and_distinguishes_dependency(criteria_file):
    rows = [verified("AC-1"), verified("AC-2")]
    assert check(criteria_file, rows, quality="APPROVED WITH WARNINGS")["verdict"] == "SHIP"
    assert check(criteria_file, rows, quality="BLOCKED")["verdict"] == "NEEDS WORK"
    assert check(criteria_file, rows, quality=None)["verdict"] == "NEEDS WORK"
    assert check(criteria_file, rows, candidate="before-fix")["verdict"] == "NEEDS WORK"
    dependency = "The historical fixture is unavailable until its owner restores it."
    result = check(criteria_file, rows[:1], blocker=dependency)
    assert result["verdict"] == "BLOCKED"
    assert result["blocker"] == dependency


def test_delegated_and_inline_review_use_same_coverage_decision(criteria_file):
    reviews = [
        {"candidate": CANDIDATE, "quality": "APPROVED",
         "results": [verified("AC-1"), verified("AC-2")]},
        {"candidate": CANDIDATE, "quality": "APPROVED", "results": [verified("AC-1")]},
    ]
    for review in reviews:
        reports = []
        for mode in ("delegated", "inline"):
            path = criteria_file.with_name(f"{mode}.json")
            path.write_text(json.dumps(review), encoding="utf-8")
            reports.append(run_tool("check", "--candidate", CANDIDATE, criteria_file, path))
        assert reports[0] == reports[1]
