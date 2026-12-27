from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ROOT = Path(__file__).resolve().parents[1]
MODEL = "llama3.2:3b"
Policy = Literal["conventional", "prompted", "links", "echoproof"]
POLICIES: tuple[Policy, ...] = ("conventional", "prompted", "links", "echoproof")
Pid = Annotated[str, Field(pattern=r"^p[1-9][0-9]?$")]
CaseId = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,47}$")]
Verdict = Literal["corroborated", "single", "unresolved", "disputed"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Passage(Record):
    id: Pid
    publisher: str = Field(min_length=1, max_length=90)
    url: str = Field(max_length=400)
    text: str = Field(min_length=1, max_length=420)
    links: list[Pid] = Field(max_length=99)

    @field_validator("publisher", "text", "url")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Blank passage fields are not evidence")
        return value.strip()

    @model_validator(mode="after")
    def check_url(self) -> Self:
        url = urlparse(self.url)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username is not None
            or url.password is not None
            or url.port == 0
            or any(c.isspace() for c in self.url)
        ):
            raise ValueError("Only public HTTPS source links are allowed")
        return self


class Case(Record):
    id: CaseId
    title: str = Field(min_length=1, max_length=120)
    claim: str = Field(min_length=1, max_length=240)
    kind: Literal["public", "synthetic"]
    scope: Literal["exact", "direction"]
    passages: list[Passage] = Field(min_length=1, max_length=8)

    @field_validator("title", "claim")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A claim needs a title and text")
        return value.strip()

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len({p.id for p in self.passages}) != len(self.passages):
            raise ValueError("Duplicate passage")
        if any(len(set(p.links)) != len(p.links) for p in self.passages):
            raise ValueError("Duplicate link")
        return self


def load_cases() -> dict[str, Case]:
    result = {}
    for path in sorted((ROOT / "cases").glob("*.json")):
        if path.name == "answers.json":
            continue
        case = Case.model_validate_json(path.read_bytes())
        if case.id != path.stem:
            raise ValueError("Case ID must match filename")
        result[case.id] = case
    return result


class Step(Record):
    name: str
    kind: Literal["model", "tool", "decision"]
    ids: list[str]
    start_ms: float
    duration_ms: float
    detail: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class Result(Record):
    groups: list[list[str]]
    unresolved: list[str]
    opposing: list[str]
    irrelevant: list[str]
    notes: dict[str, str]

    @property
    def verdict(self) -> Verdict:
        if self.opposing:
            return "disputed"
        if len(self.groups) > 1:
            return "corroborated"
        return "single" if self.groups else "unresolved"

    def validate_coverage(self, ids: set[str]) -> None:
        assignments = (
            [i for g in self.groups for i in g] + self.unresolved + self.opposing + self.irrelevant
        )
        if (
            not all(self.groups)
            or len(assignments) != len(ids)
            or set(assignments) != ids
            or set(self.notes) != ids
            or not all(reason.strip() for reason in self.notes.values())
        ):
            raise ValueError("Each passage requires one disposition and one reason")


class Run(Result):
    case_id: CaseId
    policy: Policy
    trial: int
    trace_id: str
    latency_ms: float
    input_tokens: int | None
    output_tokens: int | None
    steps: list[Step]
    mode: Literal["local", "hosted"]
    model: str | None
    error: str | None = None
    order: list[str]
    proposals: dict[str, str]

    # Emit the computed verdict without accepting a contradictory input field.
    def export(self) -> dict:
        return {**self.model_dump(), "verdict": self.verdict}
