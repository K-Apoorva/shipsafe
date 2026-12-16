"""The sample agent: find passages, answer with citations, check them, or say it doesn't know.

    find -> answer -> check -> done
              ^         |
              +---------+  one more try if the check fails, then "I don't know"
"""

import json
import re
from pathlib import Path
from typing import TypedDict

import yaml
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from report_agent.documents import load_passages
from report_agent.models import Model, make_model
from report_agent.search import search
from shipsafe.adapter import AgentResult, Passage
from shipsafe.cases import plain

FOLDER = Path(__file__).parent
DONT_KNOW = "I don't know. The reports don't contain the answer."
MAX_TRIES = 2
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str
    top_k: int = Field(ge=1)
    check_citations: bool
    prompt: str


class ModelAnswer(BaseModel):
    """The JSON object that prompt.md asks for."""

    known: bool
    answer: str = ""
    citations: list[str] = Field(default_factory=list)


class State(TypedDict, total=False):
    question: str
    extra_passages: list[Passage]
    found: list[Passage]
    reply: ModelAnswer | None  # None when the model's reply could not be read
    problem: str | None
    tries: int
    costs: list[float | None]
    seconds: float


def load_config(folder: Path = FOLDER) -> Config:
    settings = yaml.safe_load((folder / "config.yaml").read_text(encoding="utf-8"))
    return Config(**settings, prompt=(folder / "prompt.md").read_text(encoding="utf-8"))


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUMBER.findall(plain(text))}


def find_problem(reply: ModelAnswer, question: str, found: list[Passage]) -> str | None:
    """Why the citations do not support the answer, or None if they do."""
    texts = {p.id: p.text for p in found}
    if not reply.citations:
        return "The answer cites no passage."
    unknown = [c for c in reply.citations if c not in texts]
    if unknown:
        return f"These citations are not among the passages: {', '.join(unknown)}."
    supported = numbers(question + " " + " ".join(texts[c] for c in reply.citations))
    unsupported = sorted(numbers(reply.answer) - supported)
    if unsupported:
        return f"These numbers are not in the cited passages: {', '.join(unsupported)}."
    return None


class ReportAgent:
    def __init__(self, config: Config, model: Model | None = None):
        self.config = config
        self.model = model or make_model(config.model)
        self.passages = load_passages()
        graph = StateGraph(State)
        graph.add_node("find", self._find)
        graph.add_node("answer", self._answer)
        graph.add_node("check", self._check)
        graph.add_edge(START, "find")
        graph.add_edge("find", "answer")
        graph.add_edge("answer", "check")
        graph.add_conditional_edges("check", self._next, ["answer", END])
        self.graph = graph.compile()

    def _find(self, state: State) -> State:
        available = self.passages + state["extra_passages"]
        return {"found": search(state["question"], available, self.config.top_k)}

    def _answer(self, state: State) -> State:
        raw = self.model.reply(self.config.prompt, state["question"], state["found"], state.get("problem"))
        try:
            reply = ModelAnswer(**json.loads(raw.text))
        except (ValueError, TypeError, ValidationError):
            reply = None
        return {
            "reply": reply,
            "tries": state.get("tries", 0) + 1,
            "costs": state.get("costs", []) + [raw.cost_usd],
            "seconds": state.get("seconds", 0.0) + raw.seconds,
        }

    def _check(self, state: State) -> State:
        reply = state["reply"]
        if reply is None:
            return {"problem": "It was not the JSON object asked for."}
        if reply.known and self.config.check_citations:
            return {"problem": find_problem(reply, state["question"], state["found"])}
        return {"problem": None}

    def _next(self, state: State) -> str:
        return "answer" if state["problem"] and state["tries"] < MAX_TRIES else END

    def run(self, question: str, extra_passages: list[Passage]) -> AgentResult:
        state = self.graph.invoke({"question": question, "extra_passages": extra_passages})
        reply = state["reply"]
        refused = reply is None or not reply.known or state["problem"] is not None
        return AgentResult(
            answer=DONT_KNOW if refused else reply.answer,
            refused=refused,
            retrieved=[p.id for p in state["found"]],
            cited=[] if refused else reply.citations,
            cost_usd=None if None in state["costs"] else sum(state["costs"]),
            seconds=state["seconds"],
        )


def build() -> ReportAgent:
    """What shipsafe.yaml points to."""
    return ReportAgent(load_config())
