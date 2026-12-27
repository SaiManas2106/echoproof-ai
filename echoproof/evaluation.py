"""Independent, offline scoring of paired EchoProof investigations."""

import argparse
import csv
import json
import math
import re
from collections import Counter
from html import escape
from itertools import combinations, product
from pathlib import Path
from statistics import mean
from typing import Any

from .schema import POLICIES

Row = dict[str, Any]
NAMES = dict(zip(POLICIES, ("Conventional", "Prompted", "Links only", "EchoProof"), strict=True))
ROLES = ("unresolved", "opposing", "irrelevant")


def partition(answer: Row) -> tuple[dict[str, str], str]:
    """Map each passage to its origin ID or to its non-supporting role."""
    labels: dict[str, str] = {}

    def add(ids: list[str], role: str) -> None:
        if not isinstance(ids, list):
            raise TypeError("A role needs a list of IDs")
        for pid in ids:
            if not isinstance(pid, str) or not pid or pid in ROLES or pid in labels:
                raise ValueError("Invalid or repeated passage ID")
            labels[pid] = role

    groups = answer["groups"]
    if not isinstance(groups, list):
        raise TypeError("Missing groups")
    for group in groups:
        if not isinstance(group, list) or not group:
            raise ValueError("Empty group")
        add(group, group[0])
    for role in ROLES:
        add(answer[role], role)
    if not labels:
        raise ValueError("No passages")
    if answer["opposing"]:
        return labels, "disputed"
    if len(groups) > 1:
        return labels, "corroborated"
    return labels, "single" if groups else "unresolved"


def score(run: Row, key: Row) -> Row:
    truth, expected = partition(key)
    failure = "run_error" if run.get("error") is not None else None
    try:
        labels, verdict = partition(run)
        if labels.keys() != truth.keys() or run.get("verdict") != verdict:
            raise ValueError("Incomplete partition or inconsistent verdict")
    except (ValueError, KeyError, TypeError):
        failure = failure or "invalid_answer"

    pairs: Counter[str] = Counter()
    if not failure:
        supporting = [pid for pid in truth if truth[pid] not in ROLES]
        for a, b in combinations(supporting, 2):
            if labels[a] in ROLES or labels[b] in ROLES:
                pairs["dropped"] += 1
            elif (truth[a] == truth[b]) == (labels[a] == labels[b]):
                pairs["correct"] += 1
            else:
                pairs["split" if truth[a] == truth[b] else "merged"] += 1

    counts = Counter(s["kind"] for s in run["steps"])
    ms = run["latency_ms"]
    if type(ms) not in (int, float) or not math.isfinite(ms) or ms < 0:
        raise ValueError("Missing or invalid latency")
    for name in ("input_tokens", "output_tokens"):
        n = run.get(name)
        if n is not None and (type(n) is not int or n < 0):
            raise ValueError("Invalid token count")
    return {
        "case_id": run["case_id"],
        "trial": run["trial"],
        "policy": run["policy"],
        "trace_id": run["trace_id"],
        "expected": expected,
        "predicted": verdict if not failure else "error",
        "failure": failure,
        "exact": not failure and labels == truth,
        "correct_verdict": not failure and verdict == expected,
        "expected_origins": len(key["groups"]),
        "origins": len(run["groups"]) if not failure else None,
        "pairs": pairs.total(),
        "split": pairs["split"],
        "merged": pairs["merged"],
        "dropped": pairs["dropped"],
        "latency_ms": ms,
        "model_calls": counts["model"],
        "tool_calls": counts["tool"],
        "input_tokens": run.get("input_tokens"),
        "output_tokens": run.get("output_tokens"),
    }


def percentile(values: list[float], p: float) -> float:
    x = sorted(values)
    rank = (len(x) - 1) * p
    lo = math.floor(rank)
    return round(x[lo] + (x[math.ceil(rank)] - x[lo]) * (rank - lo), 3)


def summarize(rows: list[Row]) -> Row:
    valid = [r for r in rows if not r["failure"]]
    eligible = [r for r in rows if r["expected"] == "corroborated"]
    negative = [r for r in rows if r["expected"] != "corroborated"]
    attempted = [r for r in rows if r["model_calls"]]
    known = [
        r for r in attempted if r["input_tokens"] is not None and r["output_tokens"] is not None
    ]
    latency = [r["latency_ms"] for r in rows]
    return {
        "n": len(rows),
        "valid": len(valid),
        "failed": len(rows) - len(valid),
        "exact": sum(r["exact"] for r in rows),
        "correct_verdict": sum(r["correct_verdict"] for r in rows),
        "negative": len(negative),
        "positive": len(eligible),
        "false": sum(r["predicted"] == "corroborated" for r in negative),
        "missed": sum(not r["correct_verdict"] for r in eligible),
        "origin_mae": mean(abs(r["expected_origins"] - r["origins"]) for r in valid)
        if valid
        else None,
        **{
            k: sum(r[k] for r in rows)
            for k in ("pairs", "split", "merged", "dropped", "model_calls", "tool_calls")
        },
        "model_runs": len(attempted),
        "known": len(known),
        **{
            k: sum(r[k] for r in known) if known else None
            for k in ("input_tokens", "output_tokens")
        },
        **{f"p{p}": percentile(latency, p / 100) for p in (50, 95, 99)},
        "outcomes": dict(Counter(r["predicted"] for r in rows)),
    }


def _check_work(run: Row) -> None:
    """Reject inconsistent measurements independently of answer correctness."""
    steps = run.get("steps")
    if (
        not isinstance(steps, list)
        or not steps
        or any(
            not isinstance(s, dict) or s.get("kind") not in ("model", "tool", "decision")
            for s in steps
        )
    ):
        raise ValueError("Invalid execution ledger")
    for step, name in ((steps[0], "search_passages"), (steps[-1], "validate_claim")):
        if step.get("name") != name or step.get("ids") != run["order"]:
            raise ValueError("Ledger does not match the recorded passage order")
    if run.get("mode") not in ("local", "hosted"):
        raise ValueError("Expected local or hosted capture mode")
    calls = [s for s in steps if s["kind"] == "model"]
    model = run.get("model")
    tokens = ("input_tokens", "output_tokens")
    if run["policy"] == "links":
        if model is not None or calls or any(run.get(k) is not None for k in tokens):
            raise ValueError("The links policy cannot report inference")
    else:
        if len(calls) != 1 or not isinstance(model, str) or not model:
            raise ValueError("Expected one model call")
        call = calls[0]
        if call.get("name") != "chat " + model or call.get("ids") != run["order"]:
            raise ValueError("Model or model input order mismatch")
        if any(call.get(k) != run.get(k) for k in tokens):
            raise ValueError("Model token counts do not match the ledger")


def evaluate(runs: list[Row], oracle: dict[str, Row]) -> tuple[list[Row], Row]:
    if not runs:
        raise ValueError("Empty batch")
    paired: dict[tuple[str, int, str], Row] = {}
    orders: dict[tuple[str, int], list[str]] = {}
    for run in runs:
        cid, trial, policy = run["case_id"], run["trial"], run["policy"]
        if cid not in oracle or policy not in POLICIES or type(trial) is not int or trial < 1:
            raise ValueError("Unknown case, trial or policy")
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", cid)
            or not re.fullmatch(r"[0-9a-f]{32}", run["trace_id"])
            or run["trace_id"] == "0" * 32
        ):
            raise ValueError("Expected archive slug and SDK trace ID")
        if (cid, trial, policy) in paired:
            raise ValueError("Duplicate case, trial and policy")
        order = run["order"]
        expected, _ = partition(oracle[cid])
        if (
            not isinstance(order, list)
            or not all(isinstance(pid, str) for pid in order)
            or sorted(order) != sorted(expected)
            or order != orders.setdefault((cid, trial), order)
        ):
            raise ValueError("Each paired trial needs the same passage order for every policy")
        _check_work(run)
        paired[cid, trial, policy] = score(run, oracle[cid])
    rows = list(paired.values())
    if len({r["trace_id"] for r in rows}) != len(rows):
        raise ValueError("Reused trace ID")
    ids = sorted({r["case_id"] for r in rows})
    trials = sorted({r["trial"] for r in rows})
    if trials[-1] != len(trials) or len(rows) != len(ids) * len(trials) * len(POLICIES):
        raise ValueError("Incomplete paired batch")
    models = {r.get("model") for r in runs if r["policy"] != "links"}
    modes = {r.get("mode") for r in runs}
    if len(models) != 1 or len(modes) != 1:
        raise ValueError("Keep model versions and telemetry modes in separate batches")
    head_to_head = {}
    for policy in POLICIES[:-1]:
        differences = [
            int(paired[c, t, "echoproof"]["exact"]) - int(paired[c, t, policy]["exact"])
            for c, t in product(ids, trials)
        ]
        head_to_head[policy] = {
            "wins": differences.count(1),
            "losses": differences.count(-1),
            "ties": differences.count(0),
        }
    return rows, {
        "cases": ids,
        "trials": trials,
        "runs": len(rows),
        "model": models.pop(),
        "mode": modes.pop(),
        "paired_echoproof_exact": head_to_head,
        "policies": {p: summarize([r for r in rows if r["policy"] == p]) for p in POLICIES},
    }


def frac(a: int, b: int) -> str:
    return f"{a}/{b}" if b else "—"


def num(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:,}" if isinstance(value, int) else f"{value:,.2f}"


CSS = """
*{box-sizing:border-box}body{margin:0 auto;padding:32px 5%;max-width:1180px;background:#fcfbf7;
color:#152f2f;font:16px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
header{padding-bottom:18px;border-bottom:1px solid #aac3bc}p{color:#415856;max-width:80ch}
small{font:600 13px ui-monospace,monospace;text-transform:uppercase;letter-spacing:.1em;color:#087263}
h1{font:normal clamp(36px,5vw,64px)/1.07 Georgia,serif;letter-spacing:-.035em;margin:20px 0}
h2{font-size:21px;letter-spacing:-.025em;margin:30px 0 6px}
.scroll{overflow:auto}table{width:100%;border-collapse:collapse;white-space:nowrap;font-size:14px}
th,td{text-align:right;padding:10px 12px;border-bottom:1px solid #d5e0dc}
tr>:first-child{text-align:left;padding-left:4px}thead th{font-size:13px;color:#425b56}
.focus{background:#e8f4ee}section,table{break-inside:avoid}
.bar{display:flex;width:100%;min-width:130px;height:12px;background:#ebece7}
.bar i{display:block}.good{background:#05776b}.partial{background:#dbab46}
.bad{background:#bc5b4b}.failed{background:#403945}.tail{background:#9fc8ba}
.legend{font-size:14px}.legend i{display:inline-block;width:12px;height:12px;margin:0 6px 0 14px}
.legend i:first-child{margin-left:0}footer{margin-top:24px;font-size:14px;color:#415856}
@media screen and (max-width:760px){.scroll th:first-child{position:sticky;left:0;background:#fcfbf7;
box-shadow:1px 0 #d5e0dc}.scroll .focus th:first-child{background:#e8f4ee}th,td{padding:9px 7px}}
@media print{body{padding:0;font-size:12px;print-color-adjust:exact}th,td{font-size:11px;padding:4px}
thead th{font-size:10px}h2{margin-top:14px}.scroll{overflow:visible}h1{font-size:32px}}
"""


def table(headings: str, data: list[list[str]]) -> str:
    head = "".join(f'<th scope="col">{s}</th>' for s in headings.split("|"))
    lines = []
    for label, *cells in data:
        style = ' class="focus"' if label == "EchoProof" else ""
        numbers = "".join(f"<td>{cell}</td>" for cell in cells)
        lines.append(f'<tr{style}><th scope="row">{escape(label)}</th>{numbers}</tr>')
    return (
        f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(lines)}</tbody></table></div>"
    )


def bar(parts: dict[str, float], total: float) -> str:
    pieces = "".join(
        f'<i class="{kind}" style="width:{100 * n / (total or 1):.3f}%"></i>'
        for kind, n in parts.items()
    )
    return f'<span class="bar" aria-hidden="true">{pieces}</span>'


def limitations(rows: list[Row], summary: Row) -> str:
    from .schema import ROOT, load_cases

    by_name = load_cases()
    if not set(summary["cases"]) <= by_name.keys():
        return ""
    held = set((ROOT / "cases" / "holdout.txt").read_text().split())
    audit = [r for r in rows if r["policy"] == "echoproof"]
    slices = []
    for label, subset in [
        ("Public-source summaries", [r for r in audit if by_name[r["case_id"]].kind == "public"]),
        ("Fictional controls", [r for r in audit if by_name[r["case_id"]].kind == "synthetic"]),
        ("Of those, internal holdout", [r for r in audit if r["case_id"] in held]),
    ]:
        if subset:
            slices.append(
                [
                    label,
                    str(len({r["case_id"] for r in subset})),
                    frac(sum(r["exact"] for r in subset), len(subset)),
                    frac(sum(r["correct_verdict"] for r in subset), len(subset)),
                ]
            )
    return (
        "<section><h2>Where does the audit struggle?</h2>"
        + table("EchoProof subset|Packets|Exact|Verdict", slices)
        + (
            "<p>The holdout is part of the fictional collection. Four packets were reserved for the original evaluation. "
            "After that first evaluation, those cases became regression tests. Three Python questions share material and a fourth removes the links.</p></section>"
        )
    )


def report(rows: list[Row], summary: Row) -> str:
    stats = summary["policies"]
    pairs = summary["paired_echoproof_exact"]
    ref, echo = stats["conventional"], stats["echoproof"]
    mode = {"local": "Local SDK capture", "hosted": "Hosted export requested"}.get(
        summary["mode"], "Telemetry mode unspecified"
    )
    model = escape(summary["model"] or "Model unspecified")
    max_ms = max(s["p99"] for s in stats.values())
    outcomes, risks, resources, cases = [], [], [], []
    for policy, s in stats.items():
        name = NAMES[policy]
        parts = {
            "good": s["exact"],
            "partial": s["correct_verdict"] - s["exact"],
            "bad": s["valid"] - s["correct_verdict"],
            "failed": s["failed"],
        }
        outcomes.append(
            [
                name,
                bar(parts, s["n"]),
                frac(s["exact"], s["n"]),
                frac(s["correct_verdict"], s["n"]),
                str(parts["bad"]),
                str(parts["failed"]),
            ]
        )
        risks.append(
            [
                name,
                frac(s["false"], s["negative"]),
                frac(s["missed"], s["positive"]),
                num(s["origin_mae"]),
                frac(s["split"] + s["merged"] + s["dropped"], s["pairs"]),
                f"{s['split']} / {s['merged']} / {s['dropped']}",
            ]
        )
        timing = {"good": s["p50"], "tail": s["p95"] - s["p50"]}
        resources.append(
            [
                name,
                bar(timing, max_ms),
                num(s["p50"]),
                num(s["p95"]),
                num(s["p99"]),
                f"{s['model_calls']} / {s['tool_calls']}",
                f"{num(s['input_tokens'])} / {num(s['output_tokens'])}",
                frac(s["known"], s["model_runs"]),
            ]
        )
    for cid in summary["cases"]:
        subset = [r for r in rows if r["case_id"] == cid]
        cells = [cid, subset[0]["expected"]]
        for policy in POLICIES:
            selected = [r for r in subset if r["policy"] == policy]
            cells.append(frac(sum(r["exact"] for r in selected), len(selected)))
        cases.append(cells)
    comparison = [
        [NAMES[p], str(v["wins"]), str(v["losses"]), str(v["ties"])] for p, v in pairs.items()
    ]
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EchoProof AI · Paired evaluation</title><style>{CSS}</style>
<header><small>EchoProof AI &nbsp; / &nbsp; Paired evaluation</small>
<h1>Did the agent trace each claim<br>to the right experiment?</h1>
<p>Across paired investigations, conventional grouping recovered the full evidence structure
in <b>{ref["exact"]} of {ref["n"]}</b>. EchoProof did so in <b>{echo["exact"]} of {echo["n"]}</b>.</p>
<b>Cases {len(summary["cases"])} · Rounds {len(summary["trials"])} · Total runs {summary["runs"]}</b>
<p>{model} · {mode}</p>
</header><main><section><h2>Answer quality</h2>
<p class="legend"><i class="good"></i>Exact evidence <i class="partial"></i>Verdict only
<i class="bad"></i>Wrong verdict <i class="failed"></i>Failed</p>
{table("Policy|Outcome mix|Exact|All correct verdicts|Wrong|Failed", outcomes)}
<p>Exact recovery requires the right original measurement, every citing passage and
all other roles. A correct verdict can conceal incorrect attribution.</p></section>
{limitations(rows, summary)}
<section><h2>Where confidence goes wrong</h2>
{table("Policy|False corroboration|Missed corroboration|Origin MAE|Pair errors|Split / merged / dropped", risks)}
<p>False corroboration counts cases with fewer than two accepted origins or contrary evidence where a policy still declares corroboration. Missed corroboration counts misses among reference positives. A wrong single-origin verdict is an error even if neither rate counts it. Mean absolute origin count error and pair errors use valid rows.
Pairs are weighted equally. A dash means no eligible observations.</p></section>
<section><h2>Elapsed time and work</h2>
{table("Policy|Latency (ms)|p50|p95|p99|Model / tool calls|Tokens in / out|Known", resources)}
<p>Dark bars reach the median and pale bars extend to p95 on a common scale.
Tokens total only model runs with both counts available. Known is the share of model runs
with complete counts. The links policy performs no model calls.</p></section>
<section><h2>Paired exact recovery</h2>
{table("EchoProof against|Wins|Losses|Ties", comparison)}
<p>Each pair uses the same case and trial. Both correct and both incorrect count as ties.
The table below gives exact recoveries over all rounds for each case.</p>
{table("Case|Reference|" + "|".join(NAMES.values()), cases)}</section></main>
<footer>Curated public-source summaries and synthetic controls. Some claims share documents.
Rounds reuse cases and vary ordering. These are descriptive results, sensitive to the corpus,
model, cache and hardware. Treat p99 with particular caution in small samples.
See docs/protocol.md for definitions and scores.csv for per-run trace IDs.</footer></html>"""


def write_report(runs: list[Row], oracle: dict[str, Row], out: Path) -> None:
    rows, summary = evaluate(runs, oracle)
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    (out / "report.html").write_text(report(rows, summary), encoding="utf-8")
    with (out / "scores.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read_batch(path: Path) -> list[Row]:
    """A complete grid of surviving rows can still omit an entire trial or packet."""
    if path.with_name("partial.jsonl").exists():
        raise ValueError("The benchmark is incomplete. Keep its partial results separate.")
    runs: list[Row] = json.loads(path.read_bytes())
    env = path.with_name("environment.json")
    schedule = path.with_name("schedule.json")
    replay = path.with_name("replay.json")
    if env.is_file():
        meta = json.loads(env.read_bytes())
        if {r["trial"] for r in runs} != set(range(1, meta["trials"] + 1)):
            raise ValueError("Missing or unexpected trial in the recorded batch")
        if any(r["model"] != meta["model"] for r in runs if r["policy"] != "links"):
            raise ValueError("Recorded model differs from benchmark metadata")
        if "assignment_seed" in meta and not schedule.is_file():
            raise ValueError("Missing benchmark schedule")
    if schedule.is_file():
        planned = [
            (b["case_id"], b["trial"], b["order"], p)
            for b in json.loads(schedule.read_bytes())
            for p in b["policies"]
        ]
        observed = [(r["case_id"], r["trial"], r["order"], r["policy"]) for r in runs]
        if planned != observed:
            raise ValueError("Missing or reordered runs relative to the benchmark schedule")
    if replay.is_file():
        # Older measurements predate the schedule. The replay still records the case set.
        original = json.loads(replay.read_bytes())
        if {c["id"] for c in original["cases"]} != {r["case_id"] for r in runs} or original[
            "runs"
        ] != [r for r in runs if r["trial"] == 1]:
            raise ValueError("The batch differs from the first-round replay")
    return runs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("runs/benchmark/runs.json"))
    parser.add_argument("--out", type=Path, default=Path("runs/report"))
    parser.add_argument("--key", type=Path, default=Path("cases/answers.json"))
    args = parser.parse_args()
    write_report(read_batch(args.input), json.loads(args.key.read_bytes()), args.out)


if __name__ == "__main__":
    main()
