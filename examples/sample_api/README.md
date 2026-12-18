# Testing an agent through its web API

The sample agent also runs as a web API (`src/report_agent/api.py`). This folder tests it the way you would test an agent written in any language: by sending questions to its address. There is no Python adapter.

```
cd examples/sample_api
uv run shipsafe eval --repeats 1
```

ShipSafe starts the API with `uvicorn`, waits until `/health` answers, asks the six questions in `cases.yaml`, and stops the API at the end. It needs the `GROQ_API_KEY` in ShipSafe's `.env`, and about 6 to 12 requests.

`shipsafe.yaml` shows how a reply is read when its fields have other names than ShipSafe's:

| The API replies | ShipSafe reads it as | Set with |
|---|---|---|
| `answer` | the answer | `answer: answer` |
| `known: false` | the agent said it doesn't know | `refused: not known` |
| `citations: [{id, text}, ...]` | the passages it cited | `cited: citations[].id` |
| `searched` | the passages it searched | `retrieved: searched` |

The API does not report what an answer cost, so the cost shows as unknown. For an agent in Docker, replace `start` with `docker compose up agent` and add `stop: docker compose down`.

The first run, on 17 December 2026, got all six right with Groq's `gpt-oss-120b`, at 0.7 s per answer.
