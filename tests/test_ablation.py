import json
from typing import Never

import pytest

from echoproof import telemetry
from echoproof.ablation import ablate, assess, named_publisher, rules_only
from echoproof.schema import ROOT, load_cases


def test_ablation_runs_the_real_audit_without_model_or_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object) -> Never:
        raise AssertionError("Unexpected external dependency")

    monkeypatch.setattr(telemetry, "model_span", forbidden)
    monkeypatch.setattr(telemetry, "_dsn", forbidden)
    controls = ablate()
    assert controls["rules_only"]["cases"]["python"]["proposals"]["p2"] == "p2"
    assert controls["named_publisher"]["cases"]["python"]["proposals"]["p2"] == "p1"
    cases = load_cases()
    rows = rules_only(cases)
    oracle = json.loads((ROOT / "cases" / "answers.json").read_bytes())
    report = assess(rows, oracle)
    totals = report["summary"]
    assert totals["n"] == len(cases) == totals["public"]["n"] + totals["synthetic"]["n"]
    assert rows["python"]["groups"] == [["p1", "p2", "p3"]]
    assert rows["cycle"]["groups"] == []
    # Swapping the reference origin changes the score but leaves the prediction intact.
    oracle["python"]["groups"] = [["p2", "p1", "p3"]]
    altered = assess(rows, oracle)
    assert altered["cases"]["python"]["correct_verdict"]
    assert not altered["cases"]["python"]["exact"]
    assert altered["summary"]["exact"] == totals["exact"] - 1
    assert rows["python"]["groups"][0][0] == "p1"
    with pytest.raises(ValueError):
        assess({"python": rows["python"]}, oracle)


def test_name_matching_requires_a_unique_other_passage() -> None:
    a, b, c = load_cases()["python"].passages
    mention = b.model_copy(
        update={"text": "According to PYTHON DOCUMENTATION, the speedup was 25%."}
    )
    assert named_publisher(mention, [a, mention, c]) == a.id
    ambiguous = c.model_copy(update={"publisher": a.publisher})
    assert named_publisher(mention, [a, mention, ambiguous]) == b.id
    substring = b.model_copy(update={"text": "The CPython documentation repeats the result."})
    assert named_publisher(substring, [a, substring, c]) == b.id


def test_run_code_control_requires_a_unique_shared_code_and_a_named_publisher() -> None:
    a, b, c = load_cases()["python"].passages
    r1 = a.model_copy(update={"publisher": "Nova Lab", "text": "Trial R17 on Ubuntu."})
    r2 = c.model_copy(update={"publisher": "Nova Lab", "text": "Trial R170 on Ubuntu."})
    mention = b.model_copy(update={"text": "According to Nova Lab, trial R17."})
    packet = [r2, mention, r1]
    assert named_publisher(mention, packet) == mention.id
    assert named_publisher(mention, packet, match_run=True) == r1.id
    for text in ("Nova Lab R17 and R170", "Nova Lab R22", "According to R17", "Nova Lab"):
        ref = mention.model_copy(update={"text": text})
        assert named_publisher(ref, packet, match_run=True) == ref.id
    with pytest.raises(ValueError, match="requires publisher"):
        rules_only({}, match_run=True)
