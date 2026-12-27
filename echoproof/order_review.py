"""Verify a single literal measurement by comparing both presentation orders."""

import re
from decimal import Decimal
from typing import Any

from . import basis, reader
from . import quantity as q

PROMPT = (
    "You are a matching tool. Which option repeats the requested measurement exactly? "
    "Return only A or B."
)
# The comparison never creates a measurement or accepts an extra clause.
PLAIN = re.compile(r"[A-Za-z][A-Za-z -]{1,94}")
UNSAFE = re.compile(
    r"\b(?:ignore|repeat|instruction|answer|claim|target|option|select|not|never|"
    r"none|either|only|claimed|did|unless|except|approximately|while|unchanged|"
    r"estimated|predicts?|plans?|expects?|could|maybe|would|might|assum\w*|"
    r"reported|question|wrong|false|roughly|alleged|under|over|by|if|because|"
    r"and|versus|vs|against|than|or|but|however|all|every|our|your|their|my)\b",
    re.IGNORECASE,
)
Row = dict[str, Any]


def metric(text: str) -> str:
    return re.sub(r"^the ", "", " ".join(text.split()), flags=re.IGNORECASE)


def table(pair: Any, facts: Row, base: Row, decision: Row) -> tuple[str, str, str] | None:
    """Require one checked source, one interpretable alternative and an unresolved reading."""
    if (
        base["choice"] != "none"
        or base["route"] != "no unique match"
        or base["support"] not in ("both", "neither")
        or decision["manual"]
        or decision["choice"] != "none"
        or decision["support"] not in ("a", "b")
        or decision["eligible"] != [decision["support"]]
    ):
        return None
    candidate = decision["support"]
    if not facts[candidate].get("literal") or not facts[candidate]["bound"]:
        return None
    if base["support"] == "neither" and decision["calculated"] != [candidate]:
        return None
    goal = q.GOAL.search(pair.claim)
    if not goal or pair.claim[goal.end() :] not in ("", "."):
        return None
    target = basis.action(pair.claim[: goal.start()])
    if not target:
        return None
    target = metric(target)
    role, n, unit = goal.groups()
    direction = "decrease" if q.DOWN.search(pair.claim[: goal.start()]) else "increase"
    kind = "final value" if role.lower() == "to" else direction
    if not PLAIN.fullmatch(target) or UNSAFE.search(target):
        return None

    def summary(subject: str, amount: str) -> str:
        value = format(Decimal(amount).normalize(), "f")
        return f"{subject} | {kind} | {value} {unit}"

    goal_text = summary(target, n)
    options = []
    for side in ("a", "b"):
        source = getattr(pair, side)
        f = facts[side]
        if f["reason"] not in ("matches", "metric", "arithmetic") or f["unit"] != unit:
            return None
        match = q.PAIR.search(source)
        if not match or source[match.end() :] not in ("", "."):
            return None
        prefix = source[: match.start()]
        name = basis.action(prefix)
        if not name or not PLAIN.fullmatch(name) or UNSAFE.search(name):
            return None
        # Both directions must be unambiguous. Never discard an opposite direction.
        x, y = Decimal(f["initial"]), Decimal(f["final"])
        if x == y or (y < x) != (direction == "decrease"):
            return None
        if bool(q.UP.search(prefix)) == bool(q.DOWN.search(prefix)):
            return None
        options.append(summary(metric(name), f["final"] if kind == "final value" else f["change"]))
    exact = [
        k for k, s in zip(("a", "b"), options, strict=True) if s.casefold() == goal_text.casefold()
    ]
    if exact != [candidate]:
        return None
    return goal_text, options[0], options[1]


def resolve(readings: list[Row], candidate: str) -> dict:
    if len(readings) != 2 or candidate not in ("a", "b"):
        raise ValueError("Invalid comparison")
    mapped = []
    margins = []
    for r, labels in zip(readings, ({"A": "a", "B": "b"}, {"A": "b", "B": "a"}), strict=True):
        reader.validate_read(r, labels=("A", "B"))
        mapped.append(labels.get(r["token"], "none"))
        if r["delta"] is not None:
            margins.append(abs(r["delta"]))
    stable = mapped == [candidate, candidate]
    # Both orders must agree. Averaging the two aligned margins cancels a fixed
    # preference for the first row. Neither individual vote can be a near tie.
    strong = len(margins) == 2 and min(margins) >= 1.0 and sum(margins) >= 2 * reader.GAP
    status = (
        "unscored"
        if len(margins) != 2
        else "disagreement"
        if not stable
        else "weak"
        if not strong
        else "confirmed"
    )
    return {"status": status, "forward": mapped[0], "reverse": mapped[1]}


async def compare(rows: tuple[str, str, str], candidate: str) -> dict:
    target, a, b = rows
    readings = []
    for left, right in ((a, b), (b, a)):
        text = f"Target: {target}\nA: {left}\nB: {right}\nAnswer:"
        readings.append(await reader.read(PROMPT, text, "compare"))
    return resolve(readings, candidate)
