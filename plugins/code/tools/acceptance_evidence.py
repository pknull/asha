#!/usr/bin/env python3
"""Normalize code-orchestrate review results against the agreed criteria."""

import argparse
from collections import defaultdict
import json
from pathlib import Path


def has_text(value):
    return isinstance(value, str) and bool(value.strip())


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def criteria(path):
    items = read_json(path)
    if not isinstance(items, list) or not items or not all(map(has_text, items)):
        raise ValueError("criteria must be a nonempty JSON array of criterion strings")
    return [
        {"id": f"AC-{number}", "criterion": text}
        for number, text in enumerate(items, 1)
    ]


def read_ledger(path):
    ledger = read_json(path)
    if not isinstance(ledger, list) or not ledger or not all(
        isinstance(item, dict) and has_text(item.get("id")) and has_text(item.get("criterion"))
        for item in ledger
    ):
        raise ValueError("criteria ledger must be a nonempty JSON array of records with IDs and wording")
    if len({item["id"] for item in ledger}) != len(ledger):
        raise ValueError("criteria ledger must use unique IDs")
    return ledger


def normalize(criterion, matches, candidate):
    next_check = "Run a direct check of this criterion and record its result on the current candidate."
    if len(matches) == 1:
        row = matches[0]
        status = row.get("status")
        observation = row.get("observation")
        evidence = row.get("evidence")
        reviewed_candidate = row.get("candidate")
        same_criterion = row.get("criterion") == criterion["criterion"]
        if same_criterion and has_text(row.get("next_check")):
            next_check = row["next_check"]
        if not same_criterion:
            missing = "The review does not match the wording saved for this criterion ID."
        elif status == "unverified" and has_text(observation):
            missing = observation
        elif status not in ("verified", "failed", "unverified"):
            missing = "The reviewer returned an invalid criterion status."
        elif status == "unverified":
            missing = "The reviewer did not identify the missing observation."
        elif not all(map(has_text, (observation, evidence, reviewed_candidate))):
            missing = "The review lacks a specific observation, evidence location, or candidate."
        elif reviewed_candidate != candidate:
            missing = f"The evidence covers {reviewed_candidate}, which differs from the current candidate."
        else:
            return {
                **criterion, "status": status, "observation": observation,
                "evidence": evidence, "candidate": reviewed_candidate,
            }
    elif matches:
        missing = "The reviewer returned multiple results for this criterion."
    else:
        missing = "The reviewer did not return a result for this criterion."

    return {
        **criterion, "status": "unverified", "observation": missing, "next_check": next_check,
    }


def check(ledger, review, candidate):
    if not has_text(candidate):
        raise ValueError("the current candidate must be identified")
    if not isinstance(review, dict):
        raise ValueError("review must be a JSON object")
    rows = review.get("results", [])
    if not isinstance(rows, list):
        raise ValueError("review results must be a JSON array")

    criterion_ids = {item["id"] for item in ledger}
    by_id = defaultdict(list)
    unmatched = []
    for position, row in enumerate(rows, 1):
        criterion_id = row.get("id") if isinstance(row, dict) else None
        if not has_text(criterion_id):
            unmatched.append({"row": position, "id": None, "reason": "Missing criterion ID."})
        elif criterion_id not in criterion_ids:
            unmatched.append({"row": position, "id": criterion_id, "reason": "Unknown criterion ID."})
        else:
            by_id[criterion_id].append(row)
    results = [normalize(item, by_id[item["id"]], candidate) for item in ledger]

    current_review = review.get("candidate") == candidate
    quality = review.get("quality") if current_review else None
    blocker = review.get("blocker") if current_review else None
    if has_text(blocker):
        verdict = "BLOCKED"
    elif not unmatched and quality in ("APPROVED", "APPROVED WITH WARNINGS") and all(
        row["status"] == "verified" for row in results
    ):
        verdict = "SHIP"
    else:
        verdict = "NEEDS WORK"

    return {
        "candidate": candidate,
        "quality": quality,
        "blocker": blocker if has_text(blocker) else None,
        "verdict": verdict,
        "results": results,
        "unmatched": unmatched,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    list_parser = commands.add_parser("criteria", help="list the stable criterion IDs and wording")
    list_parser.add_argument("criteria", type=Path)
    check_parser = commands.add_parser("check", help="decide readiness from current review evidence")
    check_parser.add_argument("criteria", type=Path)
    check_parser.add_argument("review", type=Path)
    check_parser.add_argument("--candidate", required=True)
    args = parser.parse_args()

    try:
        if args.command == "check":
            result = check(read_ledger(args.criteria), read_json(args.review), args.candidate)
        else:
            result = criteria(args.criteria)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
