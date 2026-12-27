"""Exercise the actual resolver with recorded proposals and no model calls."""

import json

from echoproof import telemetry
from echoproof.evidence import Archive
from echoproof.ledger import Ledger
from echoproof.schema import ROOT, Case, Policy, load_cases


def resolve(case: Case, policy: Policy, proposals: dict[str, str]):
    with telemetry.investigation(policy, hosted=False):
        result = Archive(case.model_copy(deep=True), Ledger()).resolve(policy, proposals.copy())
    result.validate_coverage({p.id for p in case.passages})
    return result


def replay() -> None:
    telemetry.configure(hosted=False)
    data = json.loads((ROOT / "examples/records.json").read_bytes())["python"]
    cases = load_cases()
    exact, broad = cases["python-exact"], cases["python-broad"]
    if (
        exact.passages != broad.passages
        or [p.model_dump() for p in exact.passages] != data["reports"]
    ):
        raise ValueError("The evidence packets differ from the recorded inputs")
    fixed = data["model_groups"]
    policies: tuple[Policy, Policy] = ("conventional", "echoproof")
    print("Fixed Llama assignments. Running the verifier locally, without inference.")
    print("Report variant       | 25% raw | 25% checked | any gain raw | any gain checked")
    for row in data["frozen_replay"]:
        counts = []
        for original in (exact, broad):
            packet = original.model_copy(deep=True)
            next(p for p in packet.passages if p.id == "p4").text = row["p4"]
            for policy in policies:
                result = resolve(packet, policy, fixed)
                counts.append(len(result.groups))
        print(
            f"{row['variant']:<20} | {counts[0]:7} | {counts[1]:11} | "
            f"{counts[2]:12} | {counts[3]:16}"
        )
        if counts != row["counts"]:
            raise ValueError(f"Unexpected result for {row['variant']}")
    for control in data["wording_control_local"]:
        packet = broad.model_copy(update={"claim": control["claim"]})
        result = resolve(packet, "echoproof", fixed)
        print(packet.claim, len(result.groups), "qualifying experiments")
        if len(result.groups) != control["counted"]:
            raise ValueError("Unexpected workload count")


if __name__ == "__main__":
    replay()
