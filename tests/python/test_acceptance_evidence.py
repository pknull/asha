"""Exercise the coverage decision through the command shared by all harnesses."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


TOOL = Path(__file__).resolve().parents[2] / "plugins/code/tools/acceptance_evidence.py"
COMMAND = TOOL.parents[1] / "commands/orchestrate.md"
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


def command_block(marker):
    """The one bash block of the command that contains marker."""
    blocks = [part.split("```", 1)[0] for part in COMMAND.read_text().split("```bash\n")[1:]]
    [block] = [block for block in blocks if marker in block]
    return block


@pytest.fixture
def criteria_file(tmp_path):
    brief = tmp_path / "brief.json"
    brief.write_text(json.dumps(CRITERIA), encoding="utf-8")
    ledger = tmp_path / "criteria.json"
    ledger.write_text(json.dumps(run_tool("criteria", brief)), encoding="utf-8")
    return ledger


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
        "criterion": CRITERIA[int(criterion_id.removeprefix("AC-")) - 1],
        "status": "verified",
        "observation": observation,
        "evidence": f"tests.log#{criterion_id}",
        "candidate": CANDIDATE,
        **changes,
    }


def test_lists_criteria_in_original_order_and_wording(criteria_file):
    assert json.loads(criteria_file.read_text()) == [
        {"id": f"AC-{number}", "criterion": criterion}
        for number, criterion in enumerate(CRITERIA, 1)
    ]


def test_ledger_step_needs_a_valid_brief_and_never_replaces_a_ledger(tmp_path):
    brief, ledger = tmp_path / "brief.json", tmp_path / "criteria.json"

    def save_ledger():
        return subprocess.run(
            ["bash", "-c", command_block('acceptance_evidence.py" criteria')],
            env={"PATH": os.environ["PATH"], "ASHA_ROOT": str(TOOL.parents[3]), "run_dir": str(tmp_path)},
            capture_output=True, text=True,
        )

    brief.write_text('["No closing bracket"', encoding="utf-8")
    assert save_ledger().returncode != 0
    assert not ledger.exists()

    brief.write_text(json.dumps(CRITERIA), encoding="utf-8")
    assert save_ledger().returncode == 0
    assert json.loads(ledger.read_text()) == run_tool("criteria", brief)

    edited = json.dumps([{"id": "AC-3", "criterion": "Agreed later."}])
    ledger.write_text(edited, encoding="utf-8")
    rerun = save_ledger()
    assert rerun.returncode != 0
    assert f"{ledger} already exists" in rerun.stderr
    assert ledger.read_text() == edited


@pytest.mark.parametrize(("ledger", "reason"), [
    ({"AC-1": CRITERIA[0]}, "nonempty JSON array"),
    ([], "nonempty JSON array"),
    ([CRITERIA[0]], "nonempty JSON array"),
    ([{"criterion": CRITERIA[0]}], "nonempty JSON array"),
    ([{"id": "AC-1", "criterion": " "}], "nonempty JSON array"),
    ([{"id": "AC-1", "criterion": CRITERIA[0]}] * 2, "unique IDs"),
])
def test_check_refuses_a_ledger_it_cannot_rely_on(criteria_file, ledger, reason):
    criteria_file.write_text(json.dumps(ledger), encoding="utf-8")
    with pytest.raises(subprocess.CalledProcessError) as refused:
        check(criteria_file, [verified("AC-1")])
    assert refused.value.returncode == 2
    assert reason in refused.value.stderr


def test_green_suite_reports_unexercised_old_save_check(criteria_file):
    next_check = "Load the historical fixture and assert its progress."
    result = check(criteria_file, [
        verified("AC-1"),
        {
            "id": "AC-2",
            "criterion": CRITERIA[1],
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


@pytest.mark.parametrize(("extra", "criterion_id", "reason"), [
    ({"status": "verified"}, None, "Missing criterion ID."),
    ({"id": " "}, None, "Missing criterion ID."),
    ({"id": "AC-9"}, "AC-9", "Unknown criterion ID."),
    (None, None, "Missing criterion ID."),
])
def test_unmatched_rows_withhold_ship_even_with_complete_coverage(
    criteria_file, extra, criterion_id, reason,
):
    result = check(criteria_file, [verified("AC-1"), verified("AC-2"), extra])
    assert [row["status"] for row in result["results"]] == ["verified", "verified"]
    assert result["verdict"] == "NEEDS WORK"
    assert result["unmatched"] == [{"row": 3, "id": criterion_id, "reason": reason}]


def test_removing_or_reordering_criteria_keeps_evidence_on_its_original_id(criteria_file):
    ledger = json.loads(criteria_file.read_text())
    rows = [verified("AC-1"), verified("AC-2")]
    assert check(criteria_file, rows)["verdict"] == "SHIP"

    criteria_file.write_text(json.dumps(ledger[1:]), encoding="utf-8")
    reduced = check(criteria_file, rows)
    assert reduced["verdict"] == "NEEDS WORK"
    assert reduced["unmatched"] == [{"row": 1, "id": "AC-1", "reason": "Unknown criterion ID."}]
    assert reduced["results"] == [{**ledger[1], **rows[1]}]

    criteria_file.write_text(json.dumps(ledger[::-1]), encoding="utf-8")
    reordered = check(criteria_file, rows)
    assert reordered["verdict"] == "SHIP"
    assert reordered["unmatched"] == []
    assert reordered["results"] == [{**ledger[1], **rows[1]}, {**ledger[0], **rows[0]}]


@pytest.mark.parametrize("edited_brief", [CRITERIA[1:], CRITERIA[::-1]])
def test_rebuilding_a_ledger_cannot_reassign_evidence_by_position(criteria_file, edited_brief):
    brief = criteria_file.with_name("brief.json")
    brief.write_text(json.dumps(edited_brief), encoding="utf-8")
    criteria_file.write_text(json.dumps(run_tool("criteria", brief)), encoding="utf-8")
    result = check(criteria_file, [verified("AC-1"), verified("AC-2")])
    assert result["verdict"] == "NEEDS WORK"
    assert all(row["status"] == "unverified" and "wording" in row["observation"]
               for row in result["results"])


@pytest.mark.skipif(not all(map(shutil.which, ("jj", "jq"))), reason="jj and jq are required")
def test_jj_candidate_excludes_only_its_review_file(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    run_dir = "Work/code-orchestrate/fixture"
    review = repo / run_dir / "review.json"
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "run_dir": run_dir,
        "JJ_CONFIG": str(home / "jj.toml"),
    }
    (home / "jj.toml").write_text(
        '[user]\nname = "Fixture"\nemail = "fixture@example.invalid"\n',
        encoding="utf-8",
    )

    def run(*args, **changes):
        return subprocess.run(
            args, cwd=repo, env={**env, **changes}, capture_output=True, text=True, check=True,
        ).stdout.strip()

    def candidate(run_dir=run_dir):
        # Only what the step prints can reach the shell that runs the check.
        return run("bash", "-c", command_block("jj log -r @-"), run_dir=run_dir)

    run("jj", "git", "init")
    source = repo / "source.bin"
    source.write_bytes(b"\0base")
    run("jj", "commit", "-m", "Initial source")
    source.write_bytes(b"\0candidate")
    review.parent.mkdir(parents=True)
    brief = review.with_name("brief.json")
    brief.write_text(json.dumps(CRITERIA), encoding="utf-8")
    ledger = review.with_name("criteria.json")
    ledger.write_text(json.dumps(run_tool("criteria", brief)), encoding="utf-8")
    reviewed = candidate()
    assert reviewed.startswith("jj:")

    rows = [verified(criterion_id, candidate=reviewed) for criterion_id in ("AC-1", "AC-2")]
    review.write_text(json.dumps({
        "candidate": reviewed, "quality": "APPROVED", "results": rows,
    }), encoding="utf-8")
    current = candidate()
    assert run("jj", "file", "list", str(review.relative_to(repo))) == str(review.relative_to(repo))
    assert current == reviewed
    assert run_tool("check", ledger, review, "--candidate", current)["verdict"] == "SHIP"

    review.write_text(review.read_text() + "\n", encoding="utf-8")
    assert candidate() == reviewed
    for spelling in (f"./{run_dir}", f"{run_dir}/", str(repo / run_dir)):
        assert candidate(spelling) == reviewed
    for name in ("Work/unrelated.txt", "Work/code-orchestrate/other/review.json"):
        unrelated = repo / name
        unrelated.parent.mkdir(exist_ok=True)
        unrelated.write_text("untracked input", encoding="utf-8")
        assert candidate() != reviewed
        unrelated.unlink()
        assert candidate() == reviewed
    source.write_bytes(b"\0changed")
    current = candidate()
    assert current != reviewed
    assert run_tool("check", ledger, review, "--candidate", current)["verdict"] == "NEEDS WORK"

    # The same diff on a different base is another candidate.
    (repo / "base.txt").write_text("landed underneath", encoding="utf-8")
    run("jj", "squash", "base.txt")
    assert candidate() != current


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
