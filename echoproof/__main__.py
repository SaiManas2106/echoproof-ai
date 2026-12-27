import argparse
import asyncio
import getpass
import json
import sys
import warnings
from pathlib import Path

from . import model, telemetry
from .runner import investigate
from .schema import MODEL, POLICIES, Case, Policy, load_cases

CONTROLS: tuple[tuple[str, Policy], ...] = (
    ("python-exact", "conventional"),
    ("python-broad", "echoproof"),
)
PROOF: tuple[tuple[str, Policy], ...] = (CONTROLS[0], ("python-exact", "echoproof"), CONTROLS[1])


def prompt_dsn() -> str:
    if not sys.stdin.isatty():
        raise SystemExit("Open an interactive terminal for hidden DSN input.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass("Paste the Sentry DSN URL (hidden) and press Enter: ")
        except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
            raise SystemExit("Hidden input cancelled or unavailable. No trace sent.") from None


def main() -> None:
    cases = load_cases()
    parser = argparse.ArgumentParser(description="Run a local EchoProof evidence investigation")
    parser.add_argument("--case", choices=sorted(cases))
    parser.add_argument("--policy", choices=POLICIES)
    parser.add_argument(
        "--proof",
        action="store_true",
        help="Verify and save the exact baseline, exact audit and broader audit. Local by default.",
    )
    parser.add_argument(
        "--controls",
        action="store_true",
        help="Run conventional python-exact, then EchoProof python-broad. Stop on failure.",
    )
    parser.add_argument(
        "--hosted",
        action="store_true",
        help="Send allowlisted SDK spans to your configured Sentry project",
    )
    parser.add_argument(
        "--prompt-dsn", action="store_true", help="Prompt privately once per hosted command"
    )
    parser.add_argument("--out", type=Path, default=Path("runs"))
    args = parser.parse_args()
    if (args.controls or args.proof) and (
        args.case or args.policy or (args.controls and args.proof)
    ):
        parser.error("Choose one of --controls, --proof, or a single case and policy")
    if args.prompt_dsn and not args.hosted:
        parser.error("--prompt-dsn requires --hosted")
    if args.hosted and args.policy != "links" and not asyncio.run(model.available()):
        raise SystemExit(f"Start Ollama and check that {MODEL} is installed. No trace sent.")
    try:
        telemetry.configure(args.hosted, entered_dsn=prompt_dsn() if args.prompt_dsn else None)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    args.out.mkdir(exist_ok=True, parents=True)
    runs: tuple[tuple[str, Policy], ...] = (
        CONTROLS if args.controls else ((args.case or "python-exact", args.policy or "echoproof"),)
    )
    seen = set()
    for case_id, policy in PROOF if args.proof else runs:
        trace = run_one(cases[case_id], policy, args.hosted, args.out)
        if trace in seen:
            raise SystemExit("Trace identity was reused. Stop and inspect the saved records.")
        seen.add(trace)
    if args.proof:
        print("Three distinct SDK records verified. Check actual decisions against the passages.")


def run_one(case: Case, policy: Policy, hosted: bool, out: Path) -> str:
    from tools.check_traces import verify

    row = asyncio.run(investigate(case, policy, hosted=hosted))
    dropped = telemetry.flush()
    evidence = {"run": row.export(), "sdk": telemetry.get_event(row.trace_id)}
    path = out / f"{row.trace_id}.json"
    with path.open("x", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(evidence, indent=2, allow_nan=False) + "\n")
    print(row.policy, row.case_id, row.verdict, row.groups, row.error or "", path)
    if hosted:
        print("Trace ID:", row.trace_id)
        if dropped:
            raise SystemExit(f"Sentry export incomplete ({dropped}). Inspect before retrying.")
    print(
        "Hosted export requested. Verify receipt in Sentry."
        if hosted
        else "Local SDK capture only."
    )
    if row.error or evidence["sdk"] is None:
        raise SystemExit(1)
    verify(row.export(), evidence["sdk"])
    return row.trace_id


if __name__ == "__main__":
    main()
