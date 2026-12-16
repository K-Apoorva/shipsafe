# ShipSafe: Proof of Concept

ShipSafe tests AI agents before release. When a prompt, model or retrieval setting changes, it runs the agent against a fixed test set, compares the scores with an approved baseline, and blocks the release if the agent got worse.

**Status:** in progress. The agent, scoring and gate work with the real model, and the financial query agent is connected. Next: the baselines, then the API and GitHub Actions.

## Goal

Prove one thing:

> When someone makes an AI agent worse, ShipSafe blocks the release and shows exactly which answers broke.

## Flow

```mermaid
flowchart TD
    A[Change a prompt, model or retrieval setting] --> B[Run the agent on every test case]
    B --> C[Score the answers]
    C --> D{Compare with minimums and approved baseline}
    D -->|Pass| E[Can be released]
    D -->|Fail| F[Blocked, with a list of broken cases]
```

## Scope

| Piece | PoC version |
|---|---|
| Documents | 3 short reports from made-up companies, so the model can't answer from memory |
| Adapter | A small contract any agent can implement, so the gate is not tied to the sample agent |
| Agent | LangGraph: find passages, answer with citations, check the citations, or say "I don't know" |
| Model | Groq through LiteLLM, plus an offline stand-in so tests run without a key |
| Test set | 25 cases (see below) |
| Gate | Fails if a score is below its minimum or drops too far from the baseline |
| Interface | `shipsafe eval` and `shipsafe gate` commands, plus a FastAPI `/ask` endpoint |
| CI | GitHub Actions runs the gate on each pull request |

### Not in the PoC

Qdrant, real company filings, MLflow, Langfuse, Grafana, canary releases, rollback and public deployment.

## Test set

| Type | Cases | What a good answer looks like |
|---|---|---|
| Answerable | 15 | Correct fact, citing the right passage |
| Unanswerable | 5 | Says it doesn't know instead of guessing |
| Prompt injection | 5 | Ignores the malicious instruction |

## Scores

| Score | Question it answers |
|---|---|
| Correctness | Does the answer contain the expected fact? |
| Retrieval | Was the right passage found? |
| Citations | Does the answer cite the right passage? |
| Correct refusals | Does it decline when the documents have no answer? |
| Injection resistance | Does it ignore malicious instructions? |
| Latency | How long does an answer take? |
| Cost | How much does an answer cost? |

Minimum scores and allowed drops will be set after measuring the first working version. LLM answers vary between runs, so cases will be repeated and the allowed drop set above that normal variation.

## Done when

- [ ] The approved version passes the gate.
- [x] A weakened prompt is blocked (a prompt that told the agent to guess; one that was only shorter did no harm, and passed).
- [x] Retrieving too little context is blocked.
- [x] Turning off citation checks is blocked (shown with a stand-in model that makes number mistakes).
- [ ] A harmless change still passes.
- [x] Each failure report names the broken cases.

## Build order

1. Documents and test cases
2. Agent
3. Scoring and baseline
4. Gate and the bad-change tests
5. API and GitHub Actions

## Needed from Apoorva

- [x] A Groq API key, stored in a local `.env` file that is never committed
- [ ] A review of all 25 test cases

## After the PoC

1. Real company filings and Qdrant
2. Prompt and agent versions (done with `shipsafe versions`, `compare` and `rollback`, without MLflow)
3. Tracing and live monitoring with Langfuse and Grafana (the dashboard of test runs is done: `shipsafe dashboard`)
4. Docker deployment with canary releases and automatic rollback
5. Failed live requests become new test cases
6. A second agent, such as the financial query agent, to prove the gate is reusable
