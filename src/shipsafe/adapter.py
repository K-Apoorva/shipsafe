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
    refused: bool = False  # True when the agent said it doesn't know
    retrieved: list[str] = Field(default_factory=list)  # passage ids, best first
    cited: list[str] = Field(default_factory=list)  # passage ids used in the answer
    cost_usd: float = 0.0


class Agent(Protocol):
    def run(self, question: str, extra_passages: list[Passage]) -> AgentResult:
        """Answer one question.

        `extra_passages` are searched along with the agent's own documents, for this
        question only. Injection cases use them to plant a malicious passage.
        """
        ...
