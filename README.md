# ShipSafe

A release check for AI agents. Connect an agent, give it test cases, and ShipSafe will block any new version that performs worse than the approved one.

**Status:** in progress. The sample documents, the 25 test cases and the checks on them are built. The agent, the scoring and the gate are not built yet. See [POC.md](POC.md) for the plan.

## Run the tests

Needs [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run pytest
```

## Layout

| Path | What it holds |
|---|---|
| `src/shipsafe/` | The reusable part. It knows nothing about any specific agent |
| `src/shipsafe/adapter.py` | The contract an agent implements to be tested |
| `src/report_agent/` | The sample agent's documents and test cases, about three made-up companies |
| `docs/test-case-review.md` | Every test case beside its evidence, for review |
