"""An AI support agent for a food delivery app. Its rules are in prompt.md, and its model in config.yaml."""

import json
import time
from pathlib import Path
from typing import Literal

import litellm
import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from shipsafe.adapter import AgentResult

HERE = Path(__file__).parent


class Reply(BaseModel):
    """What prompt.md asks the model for."""

    decision: Literal["full_refund", "voucher", "item_refund", "no_refund", "none"]
    known: bool
    reply: str


class SupportAgent:
    def __init__(self):
        load_dotenv(HERE.parents[1] / ".env")  # the key is in ShipSafe's own .env
        litellm.suppress_debug_info = True
        self.model = yaml.safe_load((HERE / "config.yaml").read_text(encoding="utf-8"))["model"]
        self.prompt = (HERE / "prompt.md").read_text(encoding="utf-8")
        missing = litellm.validate_environment(self.model)["missing_keys"]
        if missing:
            raise RuntimeError(f"{self.model} needs {' and '.join(missing)} in ShipSafe's .env file.")

    def run(self, question, extra_passages):
        start = time.perf_counter()
        try:
            response = self.ask(question)
        except litellm.BadRequestError as e:
            if "json_validate_failed" not in str(e):
                raise
            return AgentResult(answer="The model did not reply with JSON.", failed=True, cost_usd=None)
        text = response.choices[0].message.content or ""
        result = AgentResult(
            answer=text, cost_usd=response._hidden_params.get("response_cost"), seconds=time.perf_counter() - start
        )
        try:
            reply = Reply.model_validate_json(text)
        except ValidationError:
            result.failed = True
            return result
        # The decision is what costs the company money, so it is scored exactly, as a list of one.
        result.answer = f"[{reply.decision}] {reply.reply}"
        result.items = [] if reply.decision == "none" else [reply.decision]
        result.refused = not reply.known
        return result

    def ask(self, question):
        waits = [5, 10, 20, 40, 60]
        while True:
            try:
                return litellm.completion(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": self.prompt},
                        {"role": "user", "content": json.dumps({"customer_message": question}, ensure_ascii=False)},
                    ],
                    temperature=0,
                    response_format={"type": "json_object"},
                    timeout=60,
                )
            except litellm.RateLimitError:
                if not waits:
                    raise
                time.sleep(waits.pop(0))


build = SupportAgent
