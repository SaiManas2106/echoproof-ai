# Reading an EchoProof trace

[Back to the project](../README.md) · [Interactive comparison](https://saimanas2106.github.io/echoproof-trace-demo/) · [Recorded inputs and outcomes](../examples/records.json)

## Follow the decision

The headline experiment uses the [same four summaries](../cases/python-exact.json). The baseline accepts the proposed groups directly. The checked policy asks whether the sources actually measured the claim. Each row below represents an individual recorded run.

| Sentry trace prefix | Policy and claim | Model tokens | Counted origins |
| --- | --- | ---: | ---: |
| `e290b979` | Baseline, 25% average | 383 | 2 |
| `47cab85d` | Checked, 25% average | 450 | 1 |
| `252f381d` | Checked, any gain | 447 | 2 |

The checked percentage case used 67 extra tokens. The model assigned the same origins in all three runs. AWS and Real Python point back to CPython. Phoronix ran a second experiment, but the supplied summary says only that Python got faster. A model call can finish successfully and still feed an unjustified decision.

Open the model span below and look at the proposal count. Then find the decision in the waterfall.

[![Sentry Agent Activity showing the Llama proposal, token counts and tool calls](../web/dist/media/proposal.jpg)](../web/dist/media/proposal.jpg)

| Operation or span | What to read |
| --- | --- |
| `gen_ai.invoke_agent` | The policy, overall duration, outcome and count of qualifying origins |
| `gen_ai.chat` | Ollama input and output tokens and the proposed measurement count in `echo.measured` |
| `gen_ai.execute_tool` | Retrieval, method checks and citation lookups |
| `resolve_origins` | The rejected assignment and citation counts on the checked path |
| `validate_claim` | The verdict and the final count in `echo.origins` |

[![Sentry waterfall for the checked claim, showing two references, one rejected assignment and one counted origin](../web/dist/media/resolve-origins.jpg)](../web/dist/media/resolve-origins.jpg)

The original 0.374 ms decision timer began **after** all six checks. The final tool had already finished 0.131 ms earlier. Moving the span start before resolution covered all six checks in a later 15.145 ms span. That was a correction to measurement coverage. It does not demonstrate a speedup.

Run `python -m tools.replay` to hold model assignments fixed and exercise the current resolver on the original summaries, numerical controls, a denial and a workload change. This isolates what the verifier contributes even when the prompt changes.

## Inspect the indexing example

[Vector query latency](https://www.uber.com/us/en/blog/powering-billion-scale-vector-search-with-opensearch/) and [indexing latency](https://www.uber.com/us/en/blog/making-ubers-experiment-evaluation-engine-100x-faster/) both began at 250 ms. Only the indexing report supports a reduction to 200 ms at p99. Subtracting the two measurements gives a **50 ms drop**.

| Recorded review | Model calls | Tokens | Outcome |
| --- | ---: | ---: | --- |
| Earlier verifier | 4 | 752 | Abstained |
| Revised verifier | 2 | 468 | Inspect passage B |
| Revised verifier, requested drop of 200 ms | 4 | 718 | Abstained |

The first two calls used 232 and 236 tokens. The earlier verifier failed to establish that the values measured the same operation. Two more 142-token comparisons could not repair that failure. Linking both numbers to the operation and percentile removed the extra calls on this example.

Four warm local samples per version gave medians of 4.11 and 1.80 seconds. Individual hosted durations included different model startup times. The numbers describe this example only. Ollama ran locally, and energy cost was not measured.

Use `python examples/verify.py` for the recorded arithmetic and `python -m tools.indexing` for a new local review. The latter runs today's verifier on both requests. It does not install an earlier version of the agent.

## Send a trace to your own Sentry project

This is optional. First confirm that local inference works. From the project root, run the following command in an interactive terminal.

```sh
python -m echoproof --case python-exact --policy echoproof --hosted --prompt-dsn
```

Enter your own Sentry project DSN at the hidden prompt. Keep it out of the command line, source files and issues. To record the full three-run comparison, replace the case and policy arguments with `--proof`. The app uses the Sentry Python SDK with a trace sampling rate of 1.0 for these explicit runs.

Search for the printed trace ID in your Sentry project. Check that the root, chat and tool spans belong to that trace. A local file or successful flush alone cannot confirm hosted ingestion. Run with no hosted flags for local capture only. The web API does not expose a hosted switch.

[Telemetry code](../echoproof/telemetry.py) filters span attributes, omits prompt and response content, and disables SDK log and error export. Hosted spans still disclose timing, usage, model and decision metadata. Local JSON outputs contain more detail. Treat them as private.

## Compare policies

These optional commands run multiple live inferences. Use a new output directory for each experiment. Run from the repository root with Ollama available.

```sh
python -m echoproof.benchmark --trials 1 --out runs/benchmark
python -m tools.check_traces runs/benchmark
python -m echoproof.evaluation --input runs/benchmark/runs.json --out runs/report
```

The benchmark schedules the conventional, prompted, link-only and checked policies against the same packets. One trial is a smoke test. Use three trials for counterbalanced model positions. The scoring key stays outside the model input. See [case definitions](../cases/README.md) for what was supplied and how the labels were chosen.

The included cases are regression examples. Reordering them does not create independent evidence. For an unfamiliar workload, prepare new claims and label the expected origins before examining model output. Record abstentions and incorrect recommendations separately.
