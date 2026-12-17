# ShipSafe

A release check for AI agents. Connect an agent, give it test cases, and ShipSafe will block any new version that performs worse than the approved one.

**Status:** in progress. The gate has been shown to block a harmful prompt with a real model. The first full baseline is being measured. See [PROJECT.md](PROJECT.md) for what is done and the roadmap.

## Try it without a key

`examples/delivery` has a small practice agent that answers food delivery questions with simple rules.

```
uv sync
cd examples/delivery
uv run shipsafe eval --note "First version"
uv run shipsafe approve
```

Now change `refund_after_minutes` from 45 to 5 in `rules.yaml`, and see it blocked:

```
uv run shipsafe gate --note "Keep customers happy"
uv run shipsafe compare v1 v2
uv run shipsafe dashboard --open
uv run shipsafe rollback v1
```

With a Groq key, [`examples/delivery_ai`](examples/delivery_ai) does the same with a real AI model.

## Score the agent

Needs [uv](https://docs.astral.sh/uv/) and a Groq API key. Copy `.env.example` to `.env` and add the key, then:

```
uv sync
uv run shipsafe eval
```

This runs the agent on every case, three times by default, and shows its scores and the cases it got wrong. Each score is the share of runs that passed. `consistency` is stricter: the share of cases right in every run, because an agent that is right on average can still be wrong for some users ([why](docs/research.md)). Cases right in some runs only are listed. Beside each score is its likely range: test sets are small, so 25 of 25 right only shows the true rate is probably above 87%. Use `--repeats 1` for a quicker, less reliable run.

## Block a worse version

```
uv run shipsafe approve   # make the last eval the baseline
uv run shipsafe gate      # after a change: run again and compare
```

`gate` blocks the release if a score is below its minimum or has fallen too far below the baseline, and names the cases that got worse. The limits are in `shipsafe.yaml`. Add `critical: true` to a case that must never be wrong, such as a payment amount: one failed run then blocks the release, whatever the other scores are. Consistency is compared only when both runs asked each case the same number of times.

`gate` and `compare` also count the cases that got worse and better, and say whether that could be chance. With 25 cases, only a fall of 20 points or more can be told from chance, so a blocked version may only be unlucky, and a small real fall can pass. More cases make the gate surer. The gate still blocks on the limits: it would rather stop a good version than release a bad one. Its exit code is 0 if the version passed, 1 if it was blocked and 2 if it could not be checked.

To change how the agent behaves, edit `prompt.md` or `config.yaml` in `src/report_agent/`.

## Versions

Every run saves the files that the agent is made of, as listed under `files` in `shipsafe.yaml`. A version is a set of those files, so a changed prompt, model or setting is a new version.

```
uv run shipsafe versions          # every version tested, with its scores
uv run shipsafe compare v1 v2     # what changed, and how the scores moved
uv run shipsafe rollback v1       # put the files back, and make v1 the baseline
```

Once two or more versions are tested, `eval`, `gate` and `versions` point out cases that no version got right, even once. Their expected answer may be wrong: in many public benchmarks, more than half of the failures turned out to be mistakes in the answers ([why](docs/research.md)).

The numbers count the versions tested on your computer. The longer id, such as `9a979512`, is the same everywhere. Settings that come from environment variables are not part of a version.

## See the history

```
uv run shipsafe dashboard --open
```

This makes one web page, `reports/dashboard.html`, with each score over time, the limit that would block a release, the cases the latest run got wrong, and every finished run. Add `--note "shorter prompt"` to `eval` or `gate` to record what you changed.

## On pull requests

`.github/workflows/gate.yml` runs the gate on each pull request that changes the agent. It needs a repository secret named `GROQ_API_KEY`, and an approved baseline in `baselines/`.

## Ask the sample agent

```
uv run uvicorn report_agent.api:app
```

Then open http://localhost:8000/docs, or:

```
curl -X POST localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Who supplies lidar sensors to Veltrane?"}'
```

The reply has the answer, whether it was known, and the passages it cites.

## Test your own agent

Install ShipSafe, then run `init` from your project's folder:

```
pip install git+https://github.com/K-Apoorva/shipsafe
shipsafe init
```

This installs only what ShipSafe needs, without the sample agent's packages.

This creates `evals/` with a config, example test cases and an adapter to fill in, plus a GitHub workflow that gates pull requests. It never overwrites a file. Connect your agent in `evals/shipsafe_adapter.py`, write your own questions in `evals/cases.yaml`, then pass `--config evals/shipsafe.yaml` to the other commands. The adapter's contract is in `src/shipsafe/adapter.py`. The [financial query agent](https://github.com/K-Apoorva/financial-query-agent/tree/master/evals) is an example.

Free API plans can run out during a run. Add `--resume` to continue one that stopped, `--restart` to start again, or `--only una` to run only the cases whose id starts with `una`.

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
| `src/shipsafe/stats.py` | How sure a result is: likely ranges, and whether a change could be chance |
| `src/shipsafe/init.py`, `src/shipsafe/templates/` | What `shipsafe init` creates |
| `src/shipsafe/versions.py` | What a version is, and how to bring one back |
| `src/shipsafe/history.py` | Keeps finished runs |
| `src/shipsafe/dashboard.py` | Makes the web page |
| `shipsafe.yaml` | Which agent and test cases to run, and the limits |
| `docs/test-case-review.md` | Every test case beside its evidence, for review |
