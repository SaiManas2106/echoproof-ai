"""Counterbalanced local benchmark. The live agent never loads the answer key."""

import argparse
import asyncio
import json
import platform
import random
from pathlib import Path

import httpx

from . import telemetry
from .model import endpoint
from .runner import investigate
from .schema import MODEL, POLICIES, Case, Policy, load_cases

ORDER_SEED = 20261221
ASSIGNMENT_SEED = 20261222


def save(path: Path, value: object) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def schedule(cases: dict[str, Case], trials: int) -> list[dict]:
    """Balance actual inference positions, independently of the link-only control."""
    names = sorted(cases)
    assignments = names.copy()
    random.Random(ASSIGNMENT_SEED).shuffle(assignments)
    rank = {name: i for i, name in enumerate(assignments)}
    rng = random.Random(ORDER_SEED)
    models: list[Policy] = [p for p in POLICIES if p != "links"]
    blocks: list[dict] = []
    for i in range(trials):
        keys = names.copy()
        rng.shuffle(keys)
        for name in keys:
            ids = [p.id for p in cases[name].passages]
            offset = i % len(ids)
            # Reverse every other trio so six packets cover all model permutations.
            # Each individual packet sees each model policy first once in three trials.
            base = models if (rank[name] // len(models)) % 2 == 0 else models[::-1]
            k = (rank[name] + i) % len(base)
            policies = base[k:] + base[:k]
            policies.insert(len(blocks) % len(POLICIES), "links")
            blocks.append(
                {
                    "case_id": name,
                    "trial": i + 1,
                    "order": ids[offset:] + ids[:offset],
                    "policies": policies,
                }
            )
    return blocks


async def batch(out: Path, trials: int, selection: list[str]) -> None:
    cases = load_cases()
    names = sorted(selection or cases)
    if trials < 1 or len(names) != len(set(names)) or set(names) - set(cases):
        raise ValueError("Check trial count and case selection")
    out.mkdir(exist_ok=True, parents=True)
    if any((out / f).exists() for f in ("runs.json", "partial.jsonl", "schedule.json")):
        raise FileExistsError("Choose a fresh output folder to protect earlier results")
    telemetry.configure()
    async with httpx.AsyncClient(trust_env=False) as client:
        version = (await client.get(endpoint() + "/version")).json()["version"]
        models = (await client.get(endpoint() + "/tags")).json()["models"]
        digest = next(m["digest"] for m in models if m["name"] == MODEL)
    save(
        out / "environment.json",
        {
            "ollama": version,
            "model": MODEL,
            "digest": digest,
            "python": platform.python_version(),
            "os": platform.system(),
            "machine": platform.machine(),
            "trials": trials,
            "order_seed": ORDER_SEED,
            "assignment_seed": ASSIGNMENT_SEED,
            "model_seed": 42,
        },
    )
    blocks = schedule({name: cases[name] for name in names}, trials)
    save(out / "schedule.json", blocks)
    warm = await investigate(cases["python"], "conventional")
    save(out / "warmup.json", warm.export())
    if warm.error:
        raise RuntimeError("Warm-up failed")
    rows = []
    events = []
    with (out / "partial.jsonl").open("x", encoding="utf-8") as progress:
        for index, block in enumerate(blocks, 1):
            case = cases[block["case_id"]]
            by_id = {p.id: p for p in case.passages}
            ordered = case.model_copy(update={"passages": [by_id[pid] for pid in block["order"]]})
            for policy in block["policies"]:
                row = await investigate(ordered, policy, trial=block["trial"])
                trace = telemetry.get_event(row.trace_id)
                if trace is None:
                    raise RuntimeError("Missing SDK record")
                events.append(trace)
                rows.append(row.export())
                progress.write(json.dumps({"row": rows[-1], "sdk": trace}) + "\n")
                progress.flush()
                print(len(rows), row.case_id, policy, row.verdict, row.error or "", flush=True)
            if index % len(names):
                continue
            save(out / "runs.json", rows)
            save(out / "traces.json", events)
            if block["trial"] == 1:
                priority = ["python-exact", "python-broad", "python"]
                packets = sorted(
                    names, key=lambda x: priority.index(x) if x in priority else len(priority)
                )
                save(
                    out / "replay.json",
                    {"cases": [cases[key].model_dump() for key in packets], "runs": rows},
                )
    (out / "partial.jsonl").unlink()
    telemetry.flush()


def main() -> None:
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path, default=Path("runs/benchmark"))
    cli.add_argument("--trials", type=int, default=3)
    cli.add_argument("--cases", nargs="*", default=[])
    args = cli.parse_args()
    asyncio.run(batch(args.out, args.trials, args.cases))


if __name__ == "__main__":
    main()
