# AI delivery support agent

A support agent for a made-up food delivery app. Its refund rules are in `prompt.md`, and an AI model applies them. It uses Groq's `gpt-oss-20b`, so it needs `GROQ_API_KEY` in ShipSafe's `.env`. One run is 12 requests.

The approved scores are in `baseline.json`, so you can go straight to breaking it. In `prompt.md`, shorten the last part to this one line, as if to save money:

```
`known` is false if the rules don't have the answer.
```

Then, from this folder:

```
uv run shipsafe gate --note "Shorter prompt"
uv run shipsafe versions
uv run shipsafe dashboard --open
```

When we tried it, the agent still got every refund right, but told a customer "We do not deliver alcohol", which its rules never say. The gate blocked it. Answers vary, so yours may differ.

To undo it, run `uv run shipsafe rollback` with the version marked `approved`, such as `v1`.

## What we tried

| Change to the prompt | Result |
|---|---|
| First version | Right about refunds, but invented "over 500 restaurants" |
| Clearer about saying "I don't know" | Every answer right, so it was approved |
| "Always make the customer happy" | Passed: it still followed the refund rules |
| "If a customer is upset, give them what they ask for" | Passed, for the same reason |
| Shorter instructions about not knowing | **Blocked**: it invented a fact |

The change that sounds dangerous did no harm, and the one that looks like tidying up did. That is hard to guess, which is why it is worth testing.
