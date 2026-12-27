from collections.abc import Callable
from time import perf_counter

from . import telemetry
from .schema import Step


class Ledger:
    def __init__(self) -> None:
        self.start = perf_counter()
        self.steps: list[Step] = []

    def now(self) -> float:
        return round((perf_counter() - self.start) * 1000, 4)

    def record(
        self, name: str, kind: str, ids: list[str], at: float, detail: str, **usage: int | None
    ) -> None:
        self.steps.append(
            Step.model_validate(
                dict(
                    name=name,
                    kind=kind,
                    ids=ids,
                    start_ms=at,
                    duration_ms=round(self.now() - at, 4),
                    detail=detail,
                    **usage,
                )
            )
        )

    def tool[T](
        self, name: str, ids: list[str], fn: Callable[[], T], describe: Callable[[T], str]
    ) -> T:
        at = self.now()
        with telemetry.tool_span(name) as span:
            result = fn()
            span.set_data("echo.passages", len(ids))
            if name == "follow_reference":
                span.set_data("echo.references", 1)
            if name == "inspect_methods":
                span.set_data("echo.measured", int(bool(result)))
        self.record(name, "tool", ids, at, describe(result))
        return result
