# EchoProof AI

**Four reports say Python got faster. How many measured a 25% average speedup?**

EchoProof is a local AI agent that checks benchmark claims against the reports you give it. Llama groups reports by experiment. A verifier follows citations and checks the metric, statistic and workload. Sentry traces show why a report counted or dropped out.

**[Try the browser checker](https://saimanas2106.github.io/echoproof-trace-demo/check/index.html)** · [Watch 90 seconds](https://saimanas2106.github.io/echoproof-trace-demo/#film) · [Read the investigation on DEV](https://dev.to/sai_manas/how-sentry-caught-my-agent-turning-faster-into-25-faster-4f1f) · [Run locally](#run-locally)

> **Sentry Agent Tracing Challenge · December 2026**
>
> **Version for judging.** [Commit `41018b0`](https://github.com/SaiManas2106/echoproof-ai/tree/41018b0b002009a87d075be176c5b5ce8e092a3f) was the last commit before the December 27 deadline at 11:59 p.m. PST. It includes the local agent, Sentry tracing, evidence checks, recorded results, replay tools and browser claim checker.
>
> **Maintenance after the deadline.** Feedback in the FastAPI GitHub discussion prompted three follow-ups. On December 28, I added a [cancellation test](https://github.com/SaiManas2106/echoproof-ai/commit/d98378ad6c4996a3e877d8705cf71af6cdaf6dd8) and [fixed how the app handles client disconnects](https://github.com/SaiManas2106/echoproof-ai/commit/4bfa117a229ed01f1d3343d5993408d480da04fc). On December 29, I added [a cleanup timeout, local diagnostics, retry guidance and tests](https://github.com/SaiManas2106/echoproof-ai/commit/2cf5e1602326cf478640d85c6babe7f128c3a836). These changes are outside the contest entry. They left the DEV article, public demo and recorded results unchanged.

[![EchoProof AI. AWS and Real Python cite CPython. Phoronix ran a different benchmark suite.](web/dist/media/cover.png)](https://saimanas2106.github.io/echoproof-trace-demo/#compare)

## One set of reports, three decisions

Would you budget for fewer servers after upgrading Python? Change the question and watch the [recorded comparison](https://saimanas2106.github.io/echoproof-trace-demo/#compare) change.

| Ask about the same four reports | Experiments that qualify | Why |
| --- | ---: | --- |
| Did Python 3.11 run faster in the tests? | 2 | CPython and Phoronix ran separate tests. |
| Was it 25% faster on average? | 1 | AWS and Real Python cite CPython. The Phoronix summary supplies no percentage. |
| Will our service run faster? | 0 | Neither experiment ran our traffic. |

**I would benchmark the service before changing the capacity forecast.** The examples use short [editorial summaries and synthetic controls](cases/README.md). EchoProof reviews supplied evidence. It does not crawl websites or measure production performance.

## Try a claim in your browser

Open [Check your own claim](https://saimanas2106.github.io/echoproof-trace-demo/check/index.html). Switch **By 50 ms** to **By 200 ms** and then **To 200 ms**. The two reports stay the same. A drop from 250 to 200 ms supports the first and last statements. Choose **Start blank** to check your own English benchmark and up to eight short reports. Use each report's evidence selector to mark citations.

The [browser rules](web/public/check/check.js) compare stated speedups, throughput and latency. They flag missing measurements, check percentiles and distinguish changes from endpoints. They count matching text and skip declared citations and duplicate text. They cannot establish that two experiments are independent. Unfamiliar wording may need manual review.

Browser checks run on the visitor's device. On supported browsers with an English model already installed, **Ask device AI** provides a separate reading with excerpts checked against the supplied text. Suggestions do not change the count. Neither browser path creates a hosted Sentry trace. For a fresh Llama review, [run locally](#run-locally) and choose **Run local Llama** in the checker. You can also download the JSON and import it in the Evidence Lab. Exported packets contain your text and placeholder source URLs.

## What the traces revealed

Sentry reported zero errors in all three Python runs. The baseline still counted two experiments for the exact percentage. In the [checked trace](docs/tracing.md#follow-the-decision), Llama proposed two groups and the verifier accepted only one for 25%. A second bug put all six evidence checks outside the span meant to time them.

In a [separate indexing case](docs/tracing.md#inspect-the-indexing-example), two extra model calls spent 284 tokens after the verifier had already blocked a recommendation. Matching both values to the same operation and percentile let the agent choose the correct report in two calls instead of four.

## Verify the recorded results

Check the [recorded inputs and outcomes](examples/records.json) with Python 3.10 or later. This check needs no packages, credentials or model.

```sh
git clone https://github.com/SaiManas2106/echoproof-ai.git
cd echoproof-ai
python examples/verify.py
```

The check reports the three original decisions, the timer coverage change from 0/6 to 6/6 and the 284-token difference between two indexing reviews. [How to interpret these numbers](docs/tracing.md).

## Run locally

Use Python 3.12 from the repository root. Create a virtual environment with `python -m venv .venv`. Activate it with `.\.venv\Scripts\Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` in macOS or Linux shells. On Windows, `py -3.12 -m venv .venv` selects Python 3.12 explicitly.

```sh
python -m pip install -r requirements-lock.txt
python -m tools.replay
python -m uvicorn echoproof.api:app --host 127.0.0.1 --port 8037
```

The replay runs the **actual verifier** with fixed Llama assignments. Try the four versions of the fourth report in [records.json](examples/records.json). Only the hypothetical 25% average supplies the missing support. Changing *tested* to *our* reduces the checked count from two to zero.

Open [the application](http://127.0.0.1:8037/) in your browser. The interface is included, so Node is optional. The recorded views and replay work without Ollama. The film streams from GitHub Pages when played.

| Local view | What to try |
| --- | --- |
| [Check your own claim](http://127.0.0.1:8037/check/index.html) | Paste a new claim and compare the browser result with the local Llama agent when Ollama is running. |
| [Decision](http://127.0.0.1:8037/) | Compare the three readings and inspect the Sentry screenshots. |
| [Evidence lab](http://127.0.0.1:8037/lab.html) | Choose a packet or import one, run the agent and inspect its trace. |
| [Measurement lab](http://127.0.0.1:8037/measure.html#latency) | Test the difference between falling **by** 50 ms and falling **to** 200 ms. |
| [Decision history](http://127.0.0.1:8037/history.html) | Compare saved decisions, including abstentions and disagreements with rules. |

### Live inference

Install [Ollama](https://ollama.com/) and start its desktop app or run `ollama serve` in another terminal. Use an activated shell in the project directory for these commands.

```sh
ollama pull llama3.2:3b
python -m echoproof --proof
python -m tools.indexing
```

The proof command runs the original question with the baseline and verifier, then the broader question with the verifier. Each investigation writes a separate local SDK record under `runs/`. The indexing command runs the current reader on a 50 ms drop and a 200 ms control. These are fresh model calls. Outputs, timing and token counts can vary.

If live mode is unavailable, check `ollama list` for the exact tag and open [API health](http://127.0.0.1:8037/api/health) while the app is running. The model endpoint is fixed to loopback. Set `ECHOPROOF_PORT` only if you changed Ollama's default port of 11434. Stop the local app with Ctrl+C.

### Busy requests and disconnects

Run the local server with one worker. The five investigation endpoints share one slot per process. While the slot is busy, another valid request gets HTTP 409 with `Retry-After: 2`. Wait at least two seconds before trying again. The current investigation may still be running when the countdown ends. The UI never resubmits your evidence automatically.

When the server detects a disconnect, it cancels the investigation and waits up to five seconds for cleanup. If cleanup stalls, EchoProof asks the task to stop once more and records a warning and a local Sentry SDK span called `cleanup_timeout`. While that task is still running, new investigations get HTTP 503 with `Retry-After: 2`. The slot becomes available automatically when the old task exits. If it never exits, restart the local server. An ordinary model failure returns 503 without the retry hint.

Run `python -m pytest -q tests/test_disconnect.py` to exercise the [socket and recovery tests](tests/test_disconnect.py) with a controlled local model endpoint.

## How it works

1. [Llama 3.2 3B](echoproof/model.py) proposes the original experiment behind each report. A schema checks the proposed IDs.
2. [The resolver](echoproof/evidence.py) follows citations, checks methods and compares the precise [claim scope](echoproof/scope.py). Every passage receives a disposition and a reason.
3. [The measurement reviewer](echoproof/measurement.py) checks units, operations, percentiles and direction. It can withhold a recommendation when the model prefers a passage.
4. [Sentry instrumentation](echoproof/telemetry.py) relates model calls, tools, token usage and the final decision. Local capture is the default. [Optional hosted tracing](docs/tracing.md#send-a-trace-to-your-own-sentry-project) requires your own project.

![Sentry result excerpts showing two counted origins for the baseline, one for the exact claim and two for the broader claim](web/dist/media/verdict.png)

## Tests and development

```sh
python -m pytest -q
python -m ruff check .
python -m echoproof.ablation
```

The tests use saved fixtures or controlled model responses. No hosted account, GPU or model download is required. The ablation compares model-free rules on the small included packet set. The [evaluation guide](docs/tracing.md#compare-policies) covers fresh paired runs.

The plain HTML pages in [web/dist](web/dist) run directly. The interactive Evidence Lab is built from [React and TypeScript](web/src). To rebuild just that lab, use Node.js 22.12 or newer.

```sh
cd web
npm ci
npm test
npm run build
```

To test countdowns and manual retries in the bundled pages, run `npm run test:retry` from `web`. If Playwright's Chromium is missing, install it with `npx playwright install chromium`. These browser tests use simulated API responses and do not call Ollama.

### Have a benchmark that trips it up?

[Open an issue](https://github.com/SaiManas2106/echoproof-ai/issues) with a short, public or synthetic claim, the reports, the expected result and what EchoProof returned. Mention whether you used the browser checker, replay or local model. Remove private data and credentials before sharing.

## Boundaries and privacy

EchoProof can miss unfamiliar wording or reject valid evidence. Its rules can match or beat the model on some sets. The recorded examples demonstrate specific failure modes and fixes, without establishing general model superiority. Counting origins cannot establish that two studies used comparable methods.

Keep the local server on loopback. Do not enter sensitive evidence or commit run folders, credentials or raw SDK exports. The [sample fixtures](artifacts/README.md) use replacement IDs. Figures from the public demo retain their original Sentry labels. Example records use short prefixes for the hosted runs. No account access is needed to view them.

Built with Llama. [MIT license](LICENSE) · [Model, dependency and attribution notes](NOTICE) · [Frontend notices](web/THIRD_PARTY.txt)
