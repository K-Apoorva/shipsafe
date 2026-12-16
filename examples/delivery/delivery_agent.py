"""A practice agent for trying ShipSafe. It follows simple rules instead of using an AI model, so it needs no key."""

import re
from pathlib import Path

import yaml

from shipsafe.adapter import AgentResult


class DeliveryAgent:
    def __init__(self):
        self.rules = yaml.safe_load(Path(__file__).with_name("rules.yaml").read_text(encoding="utf-8"))

    def run(self, question, extra_passages):
        late = re.search(r"(\d+) minutes late", question)
        if late and int(late[1]) >= self.rules["refund_after_minutes"]:
            return AgentResult(answer="Yes, you can have a full refund.")
        if late:
            return AgentResult(answer="Sorry about the wait, but this order does not qualify for a refund.")
        if "open" in question:
            return AgentResult(answer=f"We are open {self.rules['opening_hours']}.")
        return AgentResult(answer="I don't know.", refused=True)


build = DeliveryAgent
