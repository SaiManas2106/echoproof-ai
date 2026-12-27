"""Conservative suggestions for human inspection. Never edits the evidence map."""

import argparse
import asyncio
import json
from pathlib import Path
from typing import Literal

import httpx

from echoproof import telemetry
from echoproof.contrast import contradiction
from echoproof.matching import Finding, Margin, Probe, inspect_one
from echoproof.reading import IDS, UNKNOWN, Candidate, Packet, anchor
from echoproof.schema import Record

type Scores = dict[str, Margin]
type Checks = dict[str, Finding]


class Decision(Record):
    candidate: str
    reason: Literal[
        "explicit",
        "anchor_conflict",
        "missing_score",
        "weak_support",
        "close_race",
        "different_winners",
        "multiple_plausible",
        "incomplete_support",
        "agreement",
        "fixed_factor",
        "missing_contrast",
        "unconfirmed_design",
        "verified_design",
    ]


def _rank(checks: Scores) -> list[tuple[float, str]]:
    if set(checks) != set(IDS):
        raise ValueError("Check each of the three papers exactly once")
    scores = {pid: reading.score for pid, reading in checks.items()}
    ranked = sorted(((s, pid) for pid, s in scores.items() if s is not None), reverse=True)
    return ranked if len(ranked) == 3 else []


def shortlist(packet: Packet, reverse: bool, base: Scores) -> Decision | None:
    """Return a terminal decision or require the stricter comparison on all papers."""
    direct = anchor(packet, reverse)
    if direct is not None:
        if base:
            raise ValueError("Unexpected inference on anchored input")
        return Decision(
            candidate=direct, reason="anchor_conflict" if direct == UNKNOWN else "explicit"
        )
    ranking = _rank(base)
    if not ranking:
        return Decision(candidate=UNKNOWN, reason="missing_score")
    (top, _), (second, _), _ = ranking
    if top < 0:
        return Decision(candidate=UNKNOWN, reason="weak_support")
    if top - second < 0.25:
        return Decision(candidate=UNKNOWN, reason="close_race")
    return None


def decide(packet: Packet, reverse: bool, base: Scores, support: Scores) -> Decision:
    """Keep the original two-pass rule available for exact v11 replays."""
    return _assess(packet, reverse, base, support, verify=False)


def _assess(
    packet: Packet, reverse: bool, base: Scores, support: Scores, *, verify: bool
) -> Decision:
    early = shortlist(packet, reverse, base)
    if early is not None:
        if support:
            raise ValueError("Unexpected verification after a terminal decision")
        return early
    ranked = _rank(support)
    if not ranked:
        return Decision(candidate=UNKNOWN, reason="missing_score")
    (top, proposed), _, _ = _rank(base)
    (strict, verified), (other, _), _ = ranked
    if proposed != verified:
        return Decision(candidate=UNKNOWN, reason="different_winners")
    # The second reading is a veto. Near-neutral alternatives are still plausible.
    if other >= -0.5:
        return Decision(candidate=UNKNOWN, reason="multiple_plausible")
    if strict < -0.5 or strict - other < 1.0 or (not verify and top + strict < 1.0):
        return Decision(candidate=UNKNOWN, reason="incomplete_support")
    return Decision(candidate=verified, reason="agreement")


def _screen(packet: Packet, reverse: bool, base: Scores, support: Scores) -> Decision | Candidate:
    proposal = _assess(packet, reverse, base, support, verify=True)
    if proposal.candidate == UNKNOWN:
        return proposal
    paper = next(doc for doc in packet.candidates if doc.id == proposal.candidate)
    conflict = contradiction(packet.report, paper.text)
    if conflict == "fixed_factor":
        return Decision(candidate=UNKNOWN, reason="fixed_factor")
    if conflict == "missing_contrast":
        return Decision(candidate=UNKNOWN, reason="missing_contrast")
    return proposal if proposal.reason == "explicit" else paper


def check_candidate(
    packet: Packet, reverse: bool, base: Scores, support: Scores
) -> Candidate | None:
    """Only spend another call when the leading paper survives the explicit checks."""
    result = _screen(packet, reverse, base, support)
    return result if isinstance(result, Candidate) else None


def verify_design(
    packet: Packet, reverse: bool, base: Scores, support: Scores, factor: Scores
) -> Decision:
    choice = _screen(packet, reverse, base, support)
    if isinstance(choice, Decision):
        if factor:
            raise ValueError("Unexpected factor check after terminal decision")
        return choice
    if set(factor) != {choice.id}:
        raise ValueError("Check only the proposed paper")
    score = factor[choice.id].score
    if score is None:
        return Decision(candidate=UNKNOWN, reason="missing_score")
    # Distinct readings of the same model are correlated. This is a gate, not a probability.
    combined = _rank(base)[0][0] + _rank(support)[0][0] + score
    if score <= 0 or combined < 1.25:
        return Decision(candidate=UNKNOWN, reason="unconfirmed_design")
    return Decision(candidate=choice.id, reason="verified_design")


def margins(checks: Checks) -> Scores:
    result = {}
    for pid, finding in checks.items():
        if not isinstance(finding.match, Margin):
            raise TypeError("Expected first-token scores")
        result[pid] = finding.match
    return result


async def review(packet: Packet, reverse: bool = False) -> dict:
    """Run on a supplied packet only. No labels or corpus are needed."""
    telemetry.configure(hosted=False)
    base: Checks = {}
    support: Checks = {}
    factor: Checks = {}
    if anchor(packet, reverse) is None:
        async with httpx.AsyncClient(timeout=90, trust_env=False) as client:

            async def check(probe: Probe) -> Checks:
                return {
                    paper.id: await inspect_one(
                        packet.report, paper, client, margin=True, probe=probe
                    )
                    for paper in packet.presented(reverse)
                }

            base = await check("base")
            if shortlist(packet, reverse, margins(base)) is None:
                support = await check("support")
                paper = check_candidate(packet, reverse, margins(base), margins(support))
                if paper is not None:
                    factor[paper.id] = await inspect_one(
                        packet.report, paper, client, margin=True, probe="factor"
                    )
    decision = verify_design(packet, reverse, margins(base), margins(support), margins(factor))
    groups = {"base": base, "support": support}
    if factor:
        groups["factor"] = factor
    return {
        "scope": "Reading suggestion only. Verify the paper before citing it.",
        "decision": decision.model_dump(),
        "calls": sum(len(group) for group in groups.values()),
        "checks": {
            name: {pid: result.model_dump() for pid, result in rows.items()}
            for name, rows in groups.items()
        },
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("packet", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--reverse", action="store_true")
    args = cli.parse_args()
    packet = Packet.model_validate_json(args.packet.read_bytes())
    if args.out.exists():
        cli.error("Use a new output file")
    output = asyncio.run(review(packet, args.reverse))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(output, indent=2, allow_nan=False) + "\n")
    print(output["decision"], output["calls"], "local model calls")
