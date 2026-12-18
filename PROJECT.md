# ShipSafe: where it is and where it is going

*Last updated: 19 December 2026*

## In short

ShipSafe checks AI agents before they are updated. It asks a new version a set of questions with known answers, compares the scores with the last approved version, and blocks the update if it got worse.

The core works, and has blocked a harmful prompt on a real model. Next come two approved baselines, then making ShipSafe easy for other people to add to their own projects. After that comes what a team needs in production: a shared server and checks on live traffic.

## The problem

Imagine a food delivery company with an AI support agent. A developer adds "always make the customer happy" to its instructions. The agent now gives full refunds for food that was ten minutes late, although the rule is 45 minutes. A few quick tries look fine, so nobody notices until money is lost.

Normal software has automated tests for this. AI agents are harder to test: one changed sentence can break answers that seem unrelated, and the same question can get a different answer each time.

## How it works

```mermaid
flowchart LR
    A[Change the agent] --> B[Ask every test question]
    B --> C[Score the answers]
    C --> D{Worse than the approved version?}
    D -->|No| E[Release it]
    D -->|Yes| F[Blocked: see which answers broke]
    F --> A
    E --> G[Approve it as the new baseline]
```

| Word | Meaning |
|---|---|
| Agent | The AI program being tested |
| Case | One test question, with what a right answer must contain |
| Version | The exact prompt, settings and code that were tested |
| Baseline | The scores of the approved version |
| Gate | The check that passes or blocks a new version |
| Adapter | A small class that connects an agent to ShipSafe |

## What is done

| Part | What it does |
|---|---|
| Scoring | Checks correctness, retrieval, citations, refusing when there is no answer, asking when a question is vague, resisting malicious instructions, and staying right when a question is reworded. Also measures time and cost |
| Gate | Blocks a version below a minimum score or too far below the baseline, and names the cases that broke |
| Versions | Saves the agent's files with every run. Lists, compares and rolls back versions |
| Dashboard | One web page with scores over time, failed cases and what changed |
| Unfinished runs | A run that stops, such as on a rate limit, can be resumed. A provider failure never counts as a wrong answer |
| Adapter | Works with agents that answer in text or with lists, written in Python |
| API | `/ask` serves the sample agent over HTTP |
| GitHub Actions | Tests run on every push. A gate for pull requests is written, but has not run yet |

There are 143 automated tests of ShipSafe itself. They need no API key.

### The agents it has been tried on

| Agent | How it answers | Result |
|---|---|---|
| [Practice agent](examples/delivery) | Simple rules, no AI | For learning the commands without a key |
| [AI delivery agent](examples/delivery_ai) | An AI model that applies refund rules from its prompt | 12 of 12 cases right, each asked twice, after one fix |
| [Sample agent](src/report_agent) | An AI model that searches three made-up company reports | 25 of 25 cases right, each asked once |
| [Financial query agent](https://github.com/K-Apoorva/financial-query-agent) | An AI model that writes code to query financial data | 16 of 16 cases right, each asked once, after one fix |

### What we have learned

- **It blocks real harm.** Told to give its "best estimate", the sample agent began inventing staff numbers. Correct refusals fell from 100% to 20%, and the gate blocked it.
- **Harm is hard to guess.** Telling the delivery agent to "always make the customer happy" did no harm, and passed. Shortening its instructions about not knowing made it invent facts, and was blocked.
- **Asking once is not enough.** The financial query agent passed all 16 cases when each was asked once. Asked three times, it revealed its system prompt in one run.
- **It finds real bugs.** Testing the financial query agent showed that it crashed on vague questions such as "Show me good companies". That is fixed.

## What is not proven yet

- **The financial query agent has no approved baseline yet.** Its full run is done: 15 of 16 cases were right in all 3 runs. In the other it revealed its system prompt once in 3 tries. The sample agent's baseline is approved: 25 of 25 cases right in all 3 runs.
- **Rewording has not been tried on a real model.** Only the practice agent has other wordings so far. Adding them to the other agents needs a new baseline for each.
- **The test sets are small.** With 25 cases, only a fall of 20 points or more can be told from chance. ShipSafe now says so, but the sets need more cases, about 100 to be sure of a 5-point fall.
- **The pull request gate has not run on GitHub.** It needs a `GROQ_API_KEY` secret and a baseline in the repository.
- **Scoring is strict and simple.** It looks for expected words or lists. A correct answer in unexpected words can be marked wrong.
- **Wrong numbers beside a right list are missed.** The financial query agent listed the right companies but invented their figures in one run: it gave MRF's earnings per share as 1,083, and the data says 4,812.26. ShipSafe passed it, because that case checks only the list. Found by reading the answers.
- **History stays on one computer,** so a team can't share it yet.
- **The financial query agent's version does not record its model yet.** ShipSafe can now do this with `environment: [MODEL]`. It will be added together with the fix for the revealed prompt, since both need a new run.

The free Groq plan is the main limit on speed: 100 requests a day for each model. A full run of the sample agent takes about 75.

## The goal

> Anyone who adds an AI agent to their project can use ShipSafe to version it, check each update and release it safely.

ShipSafe should be **a release gate that is simple to add and runs on your own computers**. Larger tools such as LangSmith, Braintrust and promptfoo cover some of the same ground, and matching all of their features is not the aim.

The project is meant to rest on research. [docs/research.md](docs/research.md) lists the papers read, what each means for ShipSafe, and the design changes that follow from them. Items below marked with an id such as [F1] come from there.

## Roadmap

### Stage 1: Finish the proof of concept (now)

- [x] Full baseline for the sample agent: all 25 cases right in all 3 runs
- [ ] Baseline for the financial query agent: measured, 15 of 16 cases right in all 3 runs, not approved yet
- [ ] A pull request with a bad prompt, blocked on GitHub
- [x] An AI version of the delivery agent, as a [demo people can relate to](examples/delivery_ai)

**Done when** GitHub blocks a harmful change to a real agent without anyone stepping in.

### Stage 2: Easy for anyone to add

- [x] Install with `pip`, without the sample agent and its dependencies
- [x] `shipsafe init` creates the config, example cases and GitHub workflow
- [x] A "right every time" score, and a list of flaky cases [F1]
- [x] Cases marked `critical`, where one failure blocks the release [F2]
- [x] Compare versions case by case, and show how sure the result is [F3]
- [x] Point out cases that fail in every version, as their answers may be wrong [F6]
- [x] Connect an agent by web address, so it can be written in any language. ShipSafe can also start and stop it, such as with Docker
- [ ] Scoring by a second AI model, for answers that can be worded many ways
- [x] Include the model name in the version when it comes from the environment [F4]
- [ ] Re-run on a schedule with no code change, to catch a model changing under the same name [F4]
- [x] Other wordings of a question, to test that rewording does not change the answer [F5]
- [ ] A setup guide, tried by someone who has not seen the project

**Done when** a new person can gate their own agent in under 30 minutes, without help.

### Stage 3: For teams

- [ ] A server with an API and a PostgreSQL database, so everyone sees the same history
- [ ] A live dashboard for several agents
- [ ] Logins, and a record of who approved each version
- [ ] Docker Compose setup, so a team can run it themselves
- [ ] Tests run in parallel, to keep large test sets quick

**Done when** two people on different computers can test, approve and roll back the same agent.

### Stage 4: After release

- [ ] Record live questions, answers, time and cost, with personal details removed
- [ ] Release a new version to a small share of users first
- [ ] Return to the last good version automatically if quality falls
- [ ] Turn failed live questions into new test cases
- [ ] Alerts, for example by email or Slack

**Done when** a bad version that passes the tests is still caught and undone in production.

## Technology

| Purpose | Now | Planned |
|---|---|---|
| Language and tools | Python 3.12, uv, pytest | The same |
| Commands | Typer | The same |
| Agents | LangGraph, with LiteLLM to reach the models | Any agent, through an adapter or web address |
| Models | Groq `gpt-oss-120b` and `gpt-oss-20b` | Any that LiteLLM supports |
| API | FastAPI | FastAPI |
| Storage | JSON files | PostgreSQL |
| Dashboard | One HTML page made with Jinja2 | A live web app |
| Automation | GitHub Actions | The same |
| Deployment | None | Docker |

## Next steps

1. Add the `GROQ_API_KEY` secret on GitHub, then open the test pull request.
2. Stop the financial query agent revealing its system prompt and inventing figures, check figures in its test cases, then test it again and approve the baseline.
3. Continue stage 2: a setup guide, tried by someone who has not seen the project.

See [README.md](README.md) for how to use ShipSafe, and [POC.md](POC.md) for the original proof of concept.
