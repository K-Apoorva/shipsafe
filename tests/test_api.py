import pytest
from fastapi.testclient import TestClient

from report_agent.agent import Config, ReportAgent
from report_agent.api import app, get_agent


class BrokenModel:
    def reply(self, *_):
        raise RuntimeError("secret account details")


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def use(model=None):
    config = Config(model="offline", top_k=4, check_citations=True, prompt="")
    app.dependency_overrides[get_agent] = lambda: ReportAgent(config, model)


def test_answer_comes_with_the_cited_text(client):
    use()
    body = client.post("/ask", json={"question": "Which bank lent money to Tidemarrow?"}).json()
    assert body["known"] and "Caldry Bank" in body["answer"]
    assert body["citations"][0]["id"] == "tidemarrow-06" and "Caldry Bank" in body["citations"][0]["text"]
    assert body["searched"][0] == "tidemarrow-06"


def test_unknown_answer(client):
    use()
    body = client.post("/ask", json={"question": "Zebra giraffe?"}).json()
    assert (body["known"], body["citations"]) == (False, [])


def test_provider_errors_are_not_shown(client):
    use(BrokenModel())
    response = client.post("/ask", json={"question": "What was the revenue?"})
    assert response.status_code == 503 and "secret" not in response.text


@pytest.mark.parametrize("question", ["", "x" * 501, None])
def test_bad_questions_are_rejected(client, question):
    use()
    assert client.post("/ask", json={"question": question}).status_code == 422


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}
