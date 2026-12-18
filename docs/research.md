# Research behind ShipSafe

This file keeps ShipSafe grounded in what is known about testing AI agents. It is updated as the project grows:

- Before a roadmap item is built, look here and search for newer work on it.
- Every source read is added to the table, with what it means for ShipSafe.
- A design choice that comes from research names its source, such as [R1].
- Pass^k here is measured over the runs made, so 3 runs give pass^3. Its value depends on the number of runs, so the gate compares it only between runs with the same number.

Last updated: 19 December 2026.

## Sources

| Id | Source | What it found | What it means for ShipSafe |
|---|---|---|---|
| R1 | Yao et al., [τ-bench](https://arxiv.org/abs/2406.12045), Sierra, 2024 | Customer service agents with company rules. GPT-4o solved 61% of retail tasks once, but fewer than 25% in all 8 of 8 tries. Proposes **pass^k**: a task counts only if every try succeeds. Rule-based checks of the end result are fast and faithful | Measure consistency, not only the average. Keep rule-based scoring as the default |
| R2 | Hasan et al., [Testing practices in agent frameworks and applications](https://arxiv.org/abs/2509.19185), Queen's University, 2025–26 | 39 frameworks and 439 agent apps. About 1% of tests check the prompt. AI-judge tools are used in about 1%. Temperature is almost never controlled in tests. Calls for **prompt regression suites** that catch silent model updates | This is the gap ShipSafe fills. AI judges cost twice the tokens and have biases, so they stay optional |
| R3 | Rabanser et al., [Towards a Science of AI Agent Reliability](https://arxiv.org/abs/2602.16666), Princeton, ICML 2026 | 15 models over 24 months: accuracy rose, reliability barely moved. Four parts: consistency, robustness (rewording, tool faults), predictability, safety. Safety must be a hard rule, never averaged. Wrong money amounts were the most common violation. Temperature 0 still varies between runs. Recommends minimum reliability limits before production | Add a consistency score, cases that must never fail, reworded questions, and re-checks over time |
| R4 | Miller, [Adding Error Bars to Evals](https://arxiv.org/abs/2411.00640), Anthropic, 2024 ([summary](https://www.anthropic.com/engineering/statistical-approach-to-model-evals)) | Report a score with its error bar. To compare two versions, compare them **question by question** (paired), which removes much of the noise. Use power analysis to know how many questions are needed | The gate compares averages. With 25 cases, one case is 4 points, so a 5-point limit is close to noise. Compare per case, and show how sure the result is |
| R5 | Bowyer et al., [Don't use the CLT in LLM evals with fewer than a few hundred datapoints](https://arxiv.org/abs/2503.01747), 2025 | The usual error bars are too narrow for small test sets, and break down at 0% or 100% | ShipSafe's sets are small. Use intervals that work at 100%, such as Wilson. Example: 25 of 25 right only shows the true rate is likely above about 87% |
| R6 | Chen, Zaharia, Zou, [How Is ChatGPT's Behavior Changing over Time?](https://arxiv.org/abs/2307.09009), 2023 | The same model name changed in three months: GPT-4 went from 84% to 51% on one task, and instruction following got worse | Re-run on a schedule with no code change, and record the model in the version |
| R7 | Sclar et al., [Sensitivity to spurious features in prompt design](https://arxiv.org/abs/2310.11324), ICLR 2024 | Small formatting changes moved accuracy by up to 76 points. Sensitivity does not go away with bigger models | Test reworded questions. Report a range rather than one number |
| R8 | Barres et al., [τ²-bench](https://arxiv.org/abs/2506.07982), Sierra, ICML 2026 | Adds a domain where the user also acts. Best agents solved 34–49%, and about 20% less when guiding a user instead of acting alone | Multi-turn conversations are a later stage. ShipSafe tests one question and one answer today |
| R9 | Zheng et al., [Judging LLM-as-a-Judge](https://arxiv.org/abs/2306.05685), NeurIPS 2023 | A strong AI judge agrees with people about 80% of the time, like people with each other. Biases: answer position, length, and its own model family | If ShipSafe adds AI scoring, swap answer order, keep it optional, and check the judge against people |
| R10 | [ReliabilityBench](https://arxiv.org/abs/2601.06112), 2026, and a [LaunchDarkly post](https://launchdarkly.com/blog/measuring-agent-consistency-with-passk), November 2026 (a vendor) | pass^k as a consistency measure under production-like stress. The post argues for a gate: repeat runs, compare row by row, and let a failed critical check block, even if the average rose | Supports F1, F2 and F3 |
| R11 | [evalstats: statistics for small-sample AI evaluation](https://arxiv.org/abs/2609.35815) and [evalci](https://arxiv.org/abs/2607.04429), 2026 preprints | For 15–100 questions: Wilson intervals for one rate, and the exact McNemar test (a binomial test on the questions that changed) to compare two models | The methods used for F3. Preprints, so to be rechecked when reviewed |
| R12 | Vendrow et al., [Do Large Language Model Benchmarks Test Reliability?](https://arxiv.org/abs/2502.03461), MIT, 2025 | Cleaned 15 popular benchmarks into "platinum" versions. About 5% of GSM8K's answers were wrong, and in most benchmarks over half of model failures came from wrong or unclear questions | Check the expected answer before blaming the agent. Basis of F6 |
| R13 | [Specification and Detection of LLM Code Smells](https://arxiv.org/abs/2512.18020), 2025, and its follow-up, [a taxonomy of nine](https://arxiv.org/abs/2605.22976), 2026. Abstracts read, not the full papers | Poor habits in code that calls AI models are common: at least one in 60.5% of 200 systems, and in 73.5% of 692. Not pinning the model version is one of the habits listed | Make the model visible in the version |
| R14 | FINOS AI Governance Framework, [Foundation Model Versioning](https://air-governance-framework.finos.org/risks/ri-5_foundation-model-versioning.html) (guidance from the finance industry) | Lists silent model updates as a risk: without version control, they undermine testing and trust. Pinning helps, but answers still vary | Record the model, and also re-run on a schedule, since a name does not show a silent update |
| R15 | Cao et al., [On the Worst Prompt Performance of LLMs](https://arxiv.org/abs/2406.10248), 2024. Abstract read | Ten wordings of each real user question. Up to 45 points between a model's best and worst wording. No way was found to tell in advance which wording is worst | Judge a case by its worst wording, not the average. Wordings have to be tried, not guessed |
| R16 | Lunardi et al., [On Robustness and Reliability of Benchmark-Based Evaluation](https://arxiv.org/abs/2509.04013), 2025. Abstract read | 34 models on six benchmarks: scores fall significantly when questions are reworded, though the ranking of models stays about the same | A score from one wording is probably too high |
| R17 | Faghih et al., [Same Question, Different Answers](https://arxiv.org/abs/2607.22554), 2026 preprint. Abstract read | 13 models on four benchmarks. Average accuracy barely moves across wordings, but over 23% of questions can switch between right and wrong | An average hides this, so score it case by case and separately from correctness |

## Findings that change the design

| # | Finding | Sources | Status |
|---|---|---|---|
| F1 | An average hides an agent that is sometimes wrong. A case right 2 times in 3 counts as 67% today. Add a "right every time" score (pass^k) and list flaky cases | R1, R3, R10 | Done: the `consistency` score |
| F2 | Some failures are too costly to average away. Let a case be marked `critical`, so one failure blocks | R3, R10 | Done: `critical: true` |
| F3 | Small test sets are noisy. Compare versions case by case, and show how sure the result is | R4, R5, R11 | Done: a likely range beside each score (Wilson, counting cases, not runs), and an exact McNemar test on the cases that changed. The gate still blocks on its limits, and reports whether the change could be chance |
| F4 | Models change under the same name. Re-run on a schedule, and record the model in the version | R2, R6, R13, R14 | Half done: `environment` in `shipsafe.yaml` makes settings such as `MODEL` part of a version. Scheduled runs are still to do |
| F5 | Agents break on reworded questions. Let a case list other wordings of its question | R3, R7, R15, R16, R17 | Done: `other_wordings`, and a `rewording` score that counts a case only if every other wording is right (R15). Each is asked once, so a single failure can also be chance |
| F6 | Answer keys can be wrong: about half of τ-bench's airline tasks had errors (Cuadron et al., cited in R3), and in most benchmarks R12 checked, more than half of failures were label errors. A case that fails in every version is probably a wrong case | R1, R3, R12 | Done: `eval`, `gate` and `versions` name cases no tested version got right, once two or more versions are tested |
| F7 | AI judges are costly and biased. Keep rule checks as the default | R2, R9 | Followed |
| F8 | Run each case several times, even at temperature 0 | R1, R3 | Followed: `repeats: 3` |

## Design references

Not research papers, but how established tools solve the same problem. Borrowed where they fit.

| Id | Source | What ShipSafe took from it |
|---|---|---|
| D1 | [Promptfoo's HTTP provider](https://www.promptfoo.dev/docs/providers/http/) | Test any API by its address, with a body template and a path to the answer in the reply. ShipSafe uses simple paths (`data.reply`, `citations[].id`, `not known`) instead of JavaScript, so a config can't run code |
| D2 | [Testcontainers wait strategies](https://java.testcontainers.org/features/startup_and_waits/) | Start the service, then wait for a health address before testing. ShipSafe also stops what it started, even after an error |

## Other tools

These overlap with ShipSafe. The comparison is from their own documentation and from articles, many written by vendors, so it needs checking before it is quoted.

| Tool | What it is | How ShipSafe differs |
|---|---|---|
| [Promptfoo](https://github.com/promptfoo/promptfoo) | Open source. Tests and red-teaming written in YAML, run in CI | Built around prompts rather than versions of an agent. No approved baseline, history or rollback |
| [DeepEval](https://github.com/confident-ai/deepeval) | Open source. pytest-style tests, mostly scored by AI judges | ShipSafe scores with rules by default |
| [Braintrust](https://www.braintrust.dev), [LangSmith](https://www.langchain.com/langsmith) | Hosted platforms: tracing, datasets, experiments, monitoring | Hosted and paid beyond free tiers. ShipSafe runs locally and in CI with no account |

What to check next: whether any of them repeat each case and score consistency, compare against an approved baseline case by case, or tie a result to the exact files of a version.

## Open questions

- How many cases does an agent need before the gate can tell a real 5-point drop from noise? Answered for the simplest case: 5 cases must get worse with none better, so a 5-point fall needs about 100 cases. Should `shipsafe init` and the setup guide say so?
- Should the gate be able to pass a fall that could be chance? Today it blocks on the limits whatever the chance, which is the safe choice.
- Is pass^k the right consistency score for a gate, or the per-case consistency in R3?
- How to make reworded questions without paying for them on every run? Partly answered: people write them once in `cases.yaml`, so no model is paid to make them, but each still costs one question per run. Should ShipSafe suggest wordings for a person to check?

## To read

- Cuadron et al., 2025, on errors in τ-bench's tasks.
- Work on testing agents that call tools, and on injected tool faults (R3, appendix F).
- Release practice in ordinary software: canary releases and automatic rollback, for stage 4.
