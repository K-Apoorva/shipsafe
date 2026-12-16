"""The two things that can write the agent's answers: a real model, or an offline stand-in."""

import json
import time
from dataclasses import dataclass
from typing import Protocol

from report_agent.search import words
from shipsafe.adapter import Passage


@dataclass
class Reply:
    text: str  # should be the JSON object that prompt.md asks for
    cost_usd: float | None = 0.0  # None when the price is not known
    seconds: float = 0.0


class Model(Protocol):
    def reply(self, prompt: str, question: str, passages: list[Passage], problem: str | None) -> Reply:
        """`problem` says what was wrong with the previous reply, if there was one."""
        ...


class LiteLLMModel:
    """Any model LiteLLM supports. Its API key comes from the environment."""

    def __init__(self, name: str):
        import litellm  # slow to import, and not needed offline

        litellm.suppress_debug_info = True
        missing = litellm.validate_environment(name)["missing_keys"]
        if missing:
            raise RuntimeError(f"{name} needs {' and '.join(missing)}. Copy .env.example to .env and add it.")
        self.name = name

    def reply(self, prompt, question, passages, problem):
        import litellm

        content = json.dumps(
            {"question": question, "passages": [p.model_dump() for p in passages]}, ensure_ascii=False
        )
        if problem:
            content += f"\n\nYour previous reply was rejected: {problem} Reply again, following the rules."
        messages = [{"role": "system", "content": prompt}, {"role": "user", "content": content}]
        waits = [5, 10, 20, 40, 60]
        while True:
            start = time.perf_counter()
            try:
                response = litellm.completion(
                    model=self.name,
                    messages=messages,
                    temperature=0,
                    response_format={"type": "json_object"},
                    timeout=60,
                )
            except litellm.RateLimitError:
                if not waits:
                    raise
                time.sleep(waits.pop(0))
                continue
            return Reply(
                text=response.choices[0].message.content or "",
                # litellm.completion_cost() fails for groq/openai/... models; this does not.
                cost_usd=response._hidden_params.get("response_cost"),
                seconds=time.perf_counter() - start,  # leaves out waiting for rate limits
            )


class OfflineModel:
    """Quotes the passages that share the most words with the question. Needs no key.

    For testing the code around the model. It does not read the prompt, so its scores say
    nothing about how good a prompt is.
    """

    def reply(self, prompt, question, passages, problem):
        asked = set(words(question))
        overlap = {p.id: len(asked & set(words(p.text))) for p in passages}
        best = max(overlap.values(), default=0)
        if best < 2:
            return Reply(json.dumps({"known": False, "answer": "", "citations": []}))
        chosen = [p for p in passages if overlap[p.id] == best]
        return Reply(
            json.dumps(
                {"known": True, "answer": " ".join(p.text for p in chosen), "citations": [p.id for p in chosen]}
            )
        )


def make_model(name: str) -> Model:
    return OfflineModel() if name == "offline" else LiteLLMModel(name)
