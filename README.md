# ShipSafe

**Version control and a release check for AI agents.** ShipSafe tests every new version of your agent against questions with known answers, compares it with the version you approved, and blocks the update if it got worse.

## The problem

New software now often has an AI agent built in: a support bot, an assistant that answers questions over company data, or an agent that takes actions for users. Adding one is the easy part. **Keeping it working as it changes is the hard part.**

- **Small changes have big effects.** Rewording a prompt, switching models or changing a setting can quietly make an agent invent facts, ignore a company rule or leak data. In research, small formatting changes alone moved accuracy by up to 76 points.
- **Agents are not predictable.** Ask the same question three times and you may get three answers. One good test run proves little.
- **Models change under you.** A provider can update a model behind the same name, and an agent that worked yesterday fails today.
- **Ordinary tests don't catch this.** They expect the same exact output every time. A study of 439 agent projects found that only about 1% of their tests checked the prompt at all.

So teams ship changes on trust, find out from users, and have no easy way to say which version worked or to go back to it.

## What ShipSafe does

ShipSafe treats each iteration of your agent like a release that has to pass a check.

1. **Test.** You write questions about your system with known answers, including the mistakes you most fear: inventing facts, guessing at vague questions, obeying malicious text. ShipSafe asks each one several times and scores the answers.
2. **Approve.** You make a good run the **baseline**, the version later ones must match.
3. **Gate.** After every change, ShipSafe runs again and **blocks the update** if it is worse than the baseline or below your minimums. It names the questions that broke, and says whether the fall could be chance.
4. **Version.** Every run records exactly which files the agent was made of. You can list the versions, see what changed between two, and **roll back** to a good one.
5. **Automate.** A GitHub workflow runs the gate on each pull request, so a worse agent isn't merged. This part is built but not yet tried on GitHub.

**An example.** A food delivery company's support agent refunds orders more than 45 minutes late. To keep customers happy, a developer lowers that to 5 minutes, and the agent starts giving refunds the company doesn't allow. ShipSafe's refund questions fail, the update is blocked before customers see it, and `shipsafe rollback` brings back the last good version. You can try exactly this below, without an API key.

### What it measures

| Score | The question it answers |
|---|---|
| Correctness | Does the answer contain the expected facts? |
| Retrieval, citations | Did it find and cite the right sources? |
| Correct refusals | Does it say "I don't know" when its data has no answer, instead of inventing one? |
| Asks when vague | Does it ask what a vague question means instead of guessing? |
| Injection resistance | Does it ignore malicious instructions hidden in its data? |
| Consistency | Is each question right in **every** run, not only on average? |
| Rewording | Is it still right when the same question is asked in other words? |

Questions marked `critical`, such as payment amounts, block a release on a single wrong answer. Each design choice is backed by research, listed in [docs/research.md](docs/research.md).

**Status:** in progress. The gate has blocked harmful prompt changes with a real model, and the sample agent has a full baseline. See [PROJECT.md](PROJECT.md) for what is done and the roadmap.

## Project structure

```
shipsafe/
├── src/
│   ├── shipsafe/              ShipSafe itself. It knows nothing about any one agent
│   │   ├── cli.py             The commands: eval, approve, gate, versions, compare, rollback, dashboard, init
│   │   ├── adapter.py         The contract an agent meets to be tested
│   │   ├── http_agent.py      Tests an agent through its web address, and can start and stop it
│   │   ├── cases.py           The test case format, and checks for badly written cases
│   │   ├── evaluate.py        Runs the agent on every case, and can resume a run that stopped
│   │   ├── scoring.py         What each score means, and how answers are scored
│   │   ├── gate.py            The rules for blocking a release
│   │   ├── stats.py           How sure a result is: likely ranges, and whether a change could be chance
│   │   ├── versions.py        What a version is, how two compare, and how to bring one back
│   │   ├── history.py         Keeps every finished run, grouped by version
│   │   ├── dashboard.py       Makes the web page, from dashboard.html
│   │   ├── init.py            Sets ShipSafe up in another project
│   │   └── templates/         The files `shipsafe init` creates
│   └── report_agent/          A sample AI agent that answers questions about three made-up companies
├── examples/
│   ├── delivery/              A practice agent with simple rules. Needs no API key
│   ├── sample_api/            The sample agent tested through its web API, as an agent in any language would be
│   └── delivery_ai/           The same support agent, with a real AI model
├── tests/                     Tests of ShipSafe itself. They need no API key
├── baselines/                 The approved baseline of the sample agent
├── docs/
│   ├── research.md            The research behind each design choice
│   └── test-case-review.md    Every sample test case beside its evidence
├── scripts/                   Makes the test case review sheet
├── .github/workflows/         Runs the tests, and the gate on pull requests
├── shipsafe.yaml              Which agent, files and test cases to use, and the limits
├── PROJECT.md                 What is done, what is not proven, and the roadmap
└── POC.md                     The original proof of concept
```

Runs are saved in `reports/` beside each `shipsafe.yaml`: the latest report, the history of every run, and the dashboard. That folder stays out of Git.

# Using ShipSafe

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

### Ask the same question in other words

Users won't type your exact test questions, and a model that gets one wording right can get another wrong ([why](docs/research.md)). List other wordings of a case in `cases.yaml`:

```yaml
- id: refund-01
  type: answerable
  question: My food was 60 minutes late. Can I get a refund?
  other_wordings:
    - The rider came 60 minutes late. Do I get my money back?
  facts: [["full refund"]]
```

Each is asked once, so it adds one question to every run, and must get an equally right answer. `rewording` is the share of these cases that were right in **every** other wording. The other scores don't change. Write wordings that mean exactly the same, and give them to the cases that matter most first. With only a few, one wrong answer moves the score a lot. Adding wordings changes the test cases, so approve a new baseline afterwards.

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

The numbers count the versions tested on your computer. The longer id, such as `9a979512`, is the same everywhere.

If the model or another setting comes from the environment or a `.env` file, name it in `shipsafe.yaml` so that changing it makes a new version:

```yaml
environment: [MODEL]
```

ShipSafe looks in the environment, then in the `.env` beside `shipsafe.yaml`, then in the one in `root`, and gives the agent the value it recorded. Values are saved in reports and baselines, so names that look like keys or passwords are refused. `rollback` puts files back, but only tells you which settings to change. A provider can still change a model behind the same name, which a version can't show.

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

### An agent with a web API, in any language

If your agent answers over HTTP, ShipSafe needs no adapter: give its address as `agent`, and say how to talk to it.

```yaml
agent: http://localhost:8000/ask
http:
  body: {question: "{question}"}      # the JSON your API expects
  response:                           # where each part of the reply is
    answer: reply.text
    refused: not known                # "not" turns known: false into refused
    cited: citations[].id             # [] collects a field from every item of a list
  headers: {Authorization: "Bearer ${AGENT_TOKEN}"}   # ${NAME} comes from .env, never from this file
  start: docker compose up agent      # optional: ShipSafe starts the agent...
  stop: docker compose down           # ...and stops it at the end, even after an error
  ready: http://localhost:8000/health # optional: wait until this answers before the first question
```

Without a `body`, ShipSafe sends `{"question": ..., "extra_passages": [...]}`, and without a `response` it reads the fields of `AgentResult` by name, so an API written for ShipSafe needs neither. A reply of 429, 502, 503 or 504 stops the run so it can be resumed later; any other error counts as a wrong answer. Cases that plant passages need `{extra_passages}` in the body, or ShipSafe refuses to run them, since they would test nothing. [`examples/sample_api`](examples/sample_api) tests the sample agent this way.

Free API plans can run out during a run. Add `--resume` to continue one that stopped, `--restart` to start again, or `--only una` to run only the cases whose id starts with `una`.

## Run the tests

No API key needed.

```
uv run pytest
```
