"""Run the two indexing claims with the local reader and current verifier."""

import asyncio
import json

from echoproof import measurement, model, telemetry
from echoproof.schema import MODEL, ROOT


def packets() -> list[measurement.Pair]:
    data = json.loads((ROOT / "examples/records.json").read_bytes())
    return [
        measurement.Pair(claim=row["claim"], a=row["a"], b=row["b"])
        for row in data["indexing"]["recorded"][1:]
    ]


async def main() -> None:
    if not await model.available():
        raise SystemExit(f"Start Ollama with {MODEL} installed.")
    telemetry.configure(hosted=False)
    for packet in packets():
        review = measurement.response(await measurement.run(packet))
        print(packet.claim)
        print(
            f"Passage: {review['choice']} | {review['calls']} model calls | "
            f"{review['tokens']} tokens | {review['ms']} ms | local capture"
        )


if __name__ == "__main__":
    asyncio.run(main())
