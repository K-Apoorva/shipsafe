# ShipSafe

A release check for AI agents. Connect an agent, give it test cases, and ShipSafe will block any new version that performs worse than the approved one.

**Status:** in progress. The sample agent, its 25 test cases, the scoring and the gate are built. The first baseline has not been measured yet, and the gate does not run on pull requests yet. See [POC.md](POC.md) for the plan.

## Score the agent

Needs [uv](https://docs.astral.sh/uv/) and a Groq API key. Copy `.env.example` to `.env` and add the key, then:

```
uv sync
uv run shipsafe eval
```

This runs the agent on every case and shows its scores and the cases it got wrong. Use `--repeats 1` for a quicker, less reliable run.

## Block a worse version

```
uv run shipsafe approve   # make the last eval the baseline
uv run shipsafe gate      # after a change: run again and compare
```

`gate` blocks the release if a score is below its minimum or has fallen too far below the baseline, and names the cases that got worse. The limits are in `shipsafe.yaml`. Its exit code is 0 if the version passed, 1 if it was blocked and 2 if it could not be checked.

To change how the agent behaves, edit `prompt.md` or `config.yaml` in `src/report_agent/`.

## Test another agent

Give it a folder with a `shipsafe.yaml`, its test cases, and an adapter: a class with a `run` method, described in `src/shipsafe/adapter.py`. Then pass `--config path/to/shipsafe.yaml`. The [financial query agent](https://github.com/K-Apoorva/financial-query-agent/tree/master/evals) is an example.

Free API plans can run out during a run. Add `--resume` to continue one that stopped, or `--only una` to run only the cases whose id starts with `una`.

## Run the tests

No API key needed.

```
uv run pytest
```

## Layout

| Path | What it holds |
|---|---|
| `src/shipsafe/` | The reusable part. It knows nothing about any specific agent |
| `src/shipsafe/adapter.py` | The contract an agent implements to be tested |
| `src/shipsafe/scoring.py` | What each score means |
| `src/report_agent/` | The sample agent, its documents and its test cases, about three made-up companies |
| `src/shipsafe/gate.py` | The rules for blocking a release |
| `shipsafe.yaml` | Which agent and test cases to run, and the limits |
| `docs/test-case-review.md` | Every test case beside its evidence, for review |
