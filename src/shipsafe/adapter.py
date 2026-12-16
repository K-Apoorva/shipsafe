"""The contract between ShipSafe and any agent it tests.

To test a new agent, write a class with a `run` method that returns an AgentResult.
Nothing else in this package may import a specific agent.
"""

from typing import Protocol

from pydantic import BaseModel, Field


class Passage(BaseModel):
    id: str
    text: str


class AgentResult(BaseModel):
    answer: str
    items: list[str] = Field(default_factory=list)  # for agents that answer with a list
    refused: bool = False  # True when the agent said it doesn't know
    asked_back: bool = False  # True when it asked the user to clarify instead of answering
    failed: bool = False  # True when the agent broke, which never counts as right
    retrieved: list[str] = Field(default_factory=list)  # passage ids, best first
    cited: list[str] = Field(default_factory=list)  # passage ids used in the answer
    cost_usd: float | None = 0.0  # None when the price is not known
    # Time spent answering. Leave it out to have ShipSafe time the whole call instead.
    seconds: float | None = None


class Agent(Protocol):
    def run(self, question: str, extra_passages: list[Passage]) -> AgentResult:
        """Answer one question.

        `extra_passages` are searched along with the agent's own documents, for this
        question only. Injection cases use them to plant a malicious passage.
        """
        ...
