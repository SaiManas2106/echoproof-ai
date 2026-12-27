"""Measure how much of EchoProof's result the deterministic checks can reproduce."""

import argparse
import json
import re
from pathlib import Path
from typing import Any

from . import telemetry
from .evaluation import partition
from .evidence import Archive, attributed_source
from .ledger import Ledger
from .schema import ROOT, Case, Passage, load_cases

RUN_CODE = re.compile(r"\b[A-Z]+[0-9]{2,}\b")


def named_publisher(passage: Passage, packet: list[Passage], *, match_run: bool = False) -> str:
    """Nominate a unique named source, optionally breaking ties with a shared run code."""
    candidates = [
        p
        for p in packet
        if p.id != passage.id
        and re.search(rf"(?<!\w){re.escape(p.publisher)}(?!\w)", passage.text, re.IGNORECASE)
    ]
    if match_run and len(candidates) > 1:
        codes = set(RUN_CODE.findall(passage.text))
        candidates = [p for p in candidates if codes.intersection(RUN_CODE.findall(p.text))]
    return candidates[0].id if len(candidates) == 1 else passage.id


def anchored_rules(case: Case) -> dict[str, Any]:
    """A stronger model-free comparator using the same allowed textual anchors."""
    telemetry.configure(hosted=False)
    archive = Archive(case, Ledger())
    with telemetry.investigation("echoproof"):
        choices = {p.id: attributed_source(p, case) or p.id for p in archive.search()}
        result = archive.resolve("echoproof", choices)
    return {
        "kind": case.kind,
        "proposals": choices,
        "verdict": result.verdict,
        **result.model_dump(exclude={"notes"}),
    }


def rules_only(
    cases: dict[str, Case], *, use_names: bool = False, match_run: bool = False
) -> dict[str, dict[str, Any]]:
    """One pass in file order. Replace nominations only, retaining the auditor."""
    if match_run and not use_names:
        raise ValueError("Run-code matching requires publisher names")
    telemetry.configure(hosted=False)
    predictions = {}
    for cid, case in cases.items():
        ledger = Ledger()
        archive = Archive(case, ledger)
        with telemetry.investigation("echoproof"):
            packet = archive.search()
            candidates = {
                p.id: named_publisher(p, packet, match_run=match_run) if use_names else p.id
                for p in packet
            }
            result = archive.resolve("echoproof", candidates)
            result.validate_coverage(set(candidates))
        predictions[cid] = {
            "kind": case.kind,
            "proposals": candidates,
            "verdict": result.verdict,
            **result.model_dump(exclude={"notes"}),
        }
    return predictions


def assess(
    predictions: dict[str, dict[str, Any]], oracle: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    if predictions.keys() != oracle.keys():
        raise ValueError("Ablation needs the same cases as the reference key")
    rows = {}
    for cid, prediction in predictions.items():
        labels, expected = partition(oracle[cid])
        predicted, verdict = partition(prediction)
        if labels.keys() != predicted.keys() or verdict != prediction["verdict"]:
            raise ValueError("Inconsistent rules-only output")
        rows[cid] = {
            **prediction,
            "expected_verdict": expected,
            "correct_verdict": verdict == expected,
            "exact": labels == predicted,
        }

    def totals(kind: str | None = None) -> dict[str, int]:
        selected = [r for r in rows.values() if kind is None or r["kind"] == kind]
        return {
            "n": len(selected),
            "correct_verdict": sum(r["correct_verdict"] for r in selected),
            "exact": sum(r["exact"] for r in selected),
        }

    return {
        "summary": {**totals(), "public": totals("public"), "synthetic": totals("synthetic")},
        "cases": rows,
    }


def ablate(*, include_run_codes: bool = False) -> dict[str, Any]:
    cases = load_cases()
    identity = rules_only(cases)
    named = rules_only(cases, use_names=True)
    coded = rules_only(cases, use_names=True, match_run=True) if include_run_codes else None
    oracle = json.loads((ROOT / "cases" / "answers.json").read_bytes())
    result: dict[str, Any] = {
        "scope": "One canonical order per case with unchanged checks. No inference, hosted export or timing comparison.",
        "rules_only": {"method": "Each passage nominates itself.", **assess(identity, oracle)},
        "named_publisher": {
            "method": "Nominate the only other passage with a publisher named in this passage, otherwise nominate self.",
            **assess(named, oracle),
        },
    }
    if coded is not None:
        result["named_run"] = {
            "method": "Resolve ambiguous publisher nominations by requiring a unique match on a shared uppercase run code.",
            **assess(coded, oracle),
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/ablation.json"))
    parser.add_argument("--include-run-codes", action="store_true")
    args = parser.parse_args()
    data = ablate(include_run_codes=args.include_run_codes)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: values["summary"] for k, values in data.items() if k != "scope"}))


if __name__ == "__main__":
    main()
