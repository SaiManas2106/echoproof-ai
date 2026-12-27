# Evidence packets and scoring key

Each JSON packet is an offline reading exercise. The passages are original editorial summaries or fictional controls. A citation in `links` points to a passage ID in the same packet. The selected references, source names and links are supplied to every approach. A link alone does not establish which team collected a measurement. Editors selected and normalized these anchors by hand. This suite tests reasoning over a bounded evidence set. It cannot measure open-web discovery, extraction from raw HTML or the factual accuracy of publishers.

## Labeling rule

Read the claim and identify the metric, versions, workload and scope. For `exact`, the reported figure must match as well. For `direction`, compare the direction of change for the same metric and target. Different hardware may support a directional observation on tested workloads. Never extend that observation to an untested application.

Count distinct documented measurement origins, including the first one. An origin requires evidence of a test with an identifiable method, run or dataset. A mirror, paraphrase or later citation inherits the origin for the measurement it reports. A new measurement needs its own support in the text. One organization can run two distinct experiments. Two URLs can describe a single run. Distinct origins alone do not prove statistical independence, independent institutional verification or protocol equivalence.

`answers.json` is the evaluation key. Keep it outside retrieval, prompts and agent decisions. Every passage appears once in its packet's partition.

| Field | Meaning |
| --- | --- |
| `groups` | One list per supporting measurement, with its direct report first and any restatements after it |
| `opposing` | A comparable result points in the opposite direction |
| `irrelevant` | Different scope or insufficient detail to assert the specific figure, even if informative for another question |
| `unresolved` | The claim is repeated but the measurement origin cannot be established from the available material |

Zero documented origins means that the packet leaves the claim unverified. It cannot establish that no experiment exists anywhere. An opposite result remains visible even if a separate origin supports the claim.

## Public source checks

Reviewed on 21 December 2026. Follow the links for original text and context. The summaries represent what each publication reports. No benchmark described by these sources was rerun for this corpus.

| Packet | Source and locator | Why it is included |
| --- | --- | --- |
| Python p1 | [CPython release notes, Faster CPython](https://docs.python.org/3.11/whatsnew/3.11.html#faster-cpython) | The project reports an average of 25% on pyperformance, compiled with GCC on Ubuntu. Its introduction also reports the factor as 1.25. |
| Python p2 | [AWS Compute Blog, Performance improvements](https://aws.amazon.com/blogs/compute/python-3-11-runtime-now-available-in-aws-lambda/) | AWS credits the Python community. Its percentage links to [the rolling version of the same release notes](https://docs.python.org/3/whatsnew/3.11.html). |
| Python p3 | [Real Python, Faster CPython discussion](https://realpython.com/python311-new-features/) | The source link for this specific 25% average resolves to the 3.11 documentation. Other experiments discussed in the article are outside this passage. |
| Python p4 | [Phoronix, test setup and results](https://www.phoronix.com/review/python-311-performance) | Michael Larabel built and compared separate versions on an AMD Ryzen 9 5950X. The article distinguishes release expectations from its fresh tests. Only its own performance comparison is represented here. |
| TypeScript p1, p3 | [TypeScript Blog, How Much Faster?](https://devblogs.microsoft.com/typescript/typescript-native-port/) | The table compares current and native tsc for VS Code and Playwright. Only VS Code matches the requested workload and factor. |
| TypeScript p2 | [bool.dev, compiler performance](https://bool.dev/news/detail/microsoft-ports-typescript-compiler-to-go) | The article links to Microsoft's announcement and repeats the VS Code timings and factor. This supplies no evidence of an additional run. |

`python` includes the first three passages. `python-exact` and `python-broad` share the same four passages. Only the broader claim receives additional support from the Phoronix test. The original 25% comes from the Python documentation, regardless of how many publications repeat it. None of these labels implies a mistake by a publisher.

## Synthetic controls

The .example addresses, organizations, software and measurements below are fictional. They exercise specific failure modes under known conditions.

| Packet | Distinction exercised |
| --- | --- |
| independent | Three teams ran three tests. Agreement on a percentage is insufficient reason to merge them. |
| conflict | A citation repeats one run. A separate GPU run goes in the opposite direction from the CPU run. Context matters. |
| mixed | A single article cites a test and reports its own. A later source quotes only the latter. |
| replication | A passage links to another team for background and also reports its own experiment. The link does not erase the fresh test. |
| missing | No passage documents an experiment. Following an attribution reaches an unsupported assertion. |
| cycle | A third source cites a two-way reference loop. The cycle never reaches a measurement. |
| mirror | A mirror and a later article repeat R17. The same team also measured a separate run R23. |
| near-miss | The same percentage applies to memory, p99 latency and median latency. Only one measurement supports the exact median claim. The separate unsourced assertion remains unresolved. |

These cases are deliberately small and hand-authored. The Python variants share evidence. Repeated orders, prompts and model seeds probe sensitivity on these inputs. They do not generate new independent test cases. Public and synthetic subsets should be reported separately when drawing conclusions.


## Additional controls and internal holdout

The plain-text packet retains the three Python paraphrases with link IDs removed. The plain-chain synthetic case tests an unlinked reference to R17 when two reports have the same publisher. These two additions were made after initial development, before evaluation. They overlap the earlier inputs.

The four fictional packets in holdout-a.json through holdout-d.json were developed by a separate AI assistant before freezing the original policy. A tests packaging throughput across platforms. B includes a real measurement for an older pair of versions, alongside a disclaimer about measuring peak usage. C includes a conflicting build time on a separate machine and a different metric. D includes a reanalysis of an existing dataset and a different improvement factor. They became known regression cases after the first evaluation.
