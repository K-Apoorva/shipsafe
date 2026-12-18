"""Ask the sample agent over HTTP: uv run uvicorn report_agent.api:app"""

import logging
from functools import lru_cache
from typing import Annotated

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from report_agent.agent import ReportAgent, build
from shipsafe.adapter import Passage

app = FastAPI(title="ShipSafe sample agent", description="Answers questions about three made-up companies.")
log = logging.getLogger(__name__)


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class Answer(BaseModel):
    answer: str
    known: bool  # False when the reports don't contain the answer
    citations: list[Passage]
    searched: list[str]  # ids of the passages it searched, best first


@lru_cache
def get_agent() -> ReportAgent:
    load_dotenv()
    return build()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/ask")
def ask(body: Question, agent: Annotated[ReportAgent, Depends(get_agent)]) -> Answer:
    try:
        result = agent.run(body.question, [])
    except Exception:
        # The details can include the provider's account information, so they stay in the log.
        log.exception("The agent could not answer")
        raise HTTPException(503, "The model is not available right now. Try again later.")
    texts = {p.id: p for p in agent.passages}
    cited = [texts[c] for c in result.cited if c in texts]
    return Answer(answer=result.answer, known=not result.refused, citations=cited, searched=result.retrieved)
