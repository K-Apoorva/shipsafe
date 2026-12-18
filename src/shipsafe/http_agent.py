"""Tests an agent through its web address, so it can be written in any language.

In shipsafe.yaml, `agent` is the address the questions are sent to, and the `http` section
says how. ShipSafe can also start the agent, such as a Docker container, and stop it after.
"""

import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from shipsafe.adapter import AgentResult, Passage

# The body sent when shipsafe.yaml gives none. An agent written for ShipSafe can simply accept it,
# and reply with the fields of AgentResult (see adapter.py).
DEFAULT_BODY = {"question": "{question}", "extra_passages": "{extra_passages}"}

# Replies that mean the service is down or busy, not that the agent gave a bad answer.
# The run stops and can be resumed, as it does when a model provider is out of quota.
NOT_AVAILABLE = {429, 502, 503, 504}


class HttpSettings(BaseModel):
    """The `http` section of shipsafe.yaml."""

    model_config = ConfigDict(extra="forbid")

    # The JSON body. "{question}" and "{extra_passages}" are filled in for each question.
    body: dict[str, Any] = Field(default_factory=lambda: dict(DEFAULT_BODY))
    # Such as {Authorization: "Bearer ${API_TOKEN}"}. ${NAME} is read from the environment or .env.
    headers: dict[str, str] = Field(default_factory=dict)
    # Where each AgentResult field is in the reply, such as {answer: data.reply, cited: "citations[].id",
    # refused: "not known"}. A field left out is looked for under its own name.
    response: dict[str, str] = Field(default_factory=dict)
    # A command that starts the agent, such as "docker compose up agent". It is stopped at the end.
    start: str | None = None
    # A command that stops it, such as "docker compose down". Without one, the start command is ended.
    stop: str | None = None
    # An address that answers once the agent is ready, such as http://localhost:8000/health.
    ready: str | None = None
    wait_seconds: float = Field(default=120, gt=0)  # how long to wait for it to be ready
    timeout_seconds: float = Field(default=120, gt=0)  # how long one answer may take


def is_address(agent: str) -> bool:
    return agent.startswith(("http://", "https://"))


def unsent_plants(settings: HttpSettings, cases: list) -> list[str]:
    """Cases that plant passages, when the body does not send them: their injection test would test nothing."""
    if "{extra_passages}" in json.dumps(settings.body):
        return []
    return [case.id for case in cases if case.planted]


def expand(text: str) -> str:
    """Fill in ${NAME} from the environment. A missing one is an error, not an empty string."""

    def value(match: re.Match) -> str:
        name = match.group(1)
        if name not in os.environ:
            raise ValueError(f"the environment variable {name} is not set. Add it to .env")
        return os.environ[name]

    return re.sub(r"\$\{(\w+)\}", value, text)


def fill(template: Any, question: str, passages: list[Passage]) -> Any:
    """The body for one question."""
    if isinstance(template, dict):
        return {key: fill(value, question, passages) for key, value in template.items()}
    if isinstance(template, list):
        return [fill(value, question, passages) for value in template]
    if template == "{extra_passages}":
        return [passage.model_dump() for passage in passages]
    if isinstance(template, str):
        return template.replace("{question}", question)
    return template


def pick(data: Any, path: str) -> Any:
    """Find a value in a reply: "answer", "data.reply", "choices[0].text", "citations[].id", "not known"."""
    if path.startswith("not "):
        return not pick(data, path[4:])
    for part in filter(None, re.split(r"\.|(?=\[)", path)):
        if part == "[]":
            if not isinstance(data, list):
                raise KeyError(path)
            return [pick(item, path.split("[].", 1)[1]) for item in data] if "[]." in path else data
        if part.startswith("["):
            data = data[int(part[1:-1])]
        elif isinstance(data, dict) and part in data:
            data = data[part]
        else:
            raise KeyError(path)
    return data


def read_reply(text: str, mapping: dict[str, str]) -> AgentResult:
    """An AgentResult from the reply. A reply that is not JSON is taken as the answer itself."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return AgentResult(answer=text, cost_usd=None)
    if isinstance(data, str):
        return AgentResult(answer=data, cost_usd=None)
    fields: dict[str, Any] = {"cost_usd": None}  # unknown unless the agent says
    for name in AgentResult.model_fields:
        if name in ("failed", "seconds"):
            continue
        try:
            fields[name] = pick(data, mapping.get(name, name))
        except (KeyError, IndexError, TypeError):
            if name in mapping:
                raise ValueError(f"the reply has no '{mapping[name]}' for {name}: {text[:300]}") from None
    if "answer" not in fields:
        raise ValueError(f"the reply has no answer. Say where it is under http.response.answer: {text[:300]}")
    return AgentResult(**fields)


class HttpAgent:
    def __init__(self, url: str, settings: HttpSettings, folder: Path):
        self.url = expand(url)
        self.settings = settings
        self.headers = {"Content-Type": "application/json"} | {k: expand(v) for k, v in settings.headers.items()}
        self.folder = folder
        self.process: subprocess.Popen | None = None
        if settings.start:
            self.start()

    def run(self, question: str, extra_passages: list[Passage]) -> AgentResult:
        body = json.dumps(fill(self.settings.body, question, extra_passages)).encode()
        request = urllib.request.Request(self.url, data=body, headers=self.headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.settings.timeout_seconds) as reply:
                text = reply.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:300]
            if e.code in NOT_AVAILABLE:
                raise ConnectionError(f"the agent replied {e.code}, so it is not available: {detail}") from None
            return AgentResult(answer=f"HTTP {e.code}: {detail}", failed=True, cost_usd=None)
        except TimeoutError:
            seconds = self.settings.timeout_seconds
            return AgentResult(answer=f"No answer within {seconds:g} s", failed=True, cost_usd=None)
        except urllib.error.URLError as e:
            raise ConnectionError(f"could not reach the agent at {self.url}: {e.reason}") from None
        return read_reply(text, self.settings.response)

    def start(self) -> None:
        log = self.folder / "reports" / "agent.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        # A new process group, so the agent and anything it starts can be stopped together.
        group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else {
            "start_new_session": True
        }
        with log.open("w", encoding="utf-8") as out:
            self.process = subprocess.Popen(
                expand(self.settings.start), shell=True, cwd=self.folder, stdout=out, stderr=subprocess.STDOUT, **group
            )
        deadline = time.monotonic() + self.settings.wait_seconds
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                tail = log.read_text(encoding="utf-8", errors="replace")[-800:]
                self.process = None
                raise RuntimeError(f"the agent stopped while starting. The end of {log}:\n{tail}")
            if self.answers():
                return
            time.sleep(0.5)
        self.close()
        raise TimeoutError(f"the agent was not ready after {self.settings.wait_seconds:g} s. See {log}")

    def answers(self) -> bool:
        """Whether the agent is up. Without a `ready` address, any reply from its own address will do."""
        url = expand(self.settings.ready) if self.settings.ready else self.url
        try:
            with urllib.request.urlopen(url, timeout=5):
                return True
        except urllib.error.HTTPError:
            return self.settings.ready is None  # it replied, even if not to GET
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            return False

    def close(self) -> None:
        if self.settings.stop:
            subprocess.run(expand(self.settings.stop), shell=True, cwd=self.folder, capture_output=True)
        if self.process and self.process.poll() is None:
            if sys.platform == "win32":
                # Ends the shell and everything it started, such as uvicorn under uv.
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)], capture_output=True)
            else:
                os.killpg(self.process.pid, signal.SIGTERM)
            self.process.wait(timeout=30)
        self.process = None
