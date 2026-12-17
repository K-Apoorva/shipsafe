import subprocess

import pytest
import yaml
from typer.testing import CliRunner

from shipsafe.cases import load_cases
from shipsafe.cli import app
from shipsafe.evaluate import load_settings


@pytest.fixture
def repository(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def shipsafe(*args):
    done = CliRunner().invoke(app, list(args))
    return done.exit_code, done.output


def test_a_new_project(repository):
    code, output = shipsafe("init")
    assert code == 0 and "Connect your agent in evals/shipsafe_adapter.py" in output

    settings = load_settings(repository / "evals" / "shipsafe.yaml")
    assert settings.agent == "shipsafe_adapter:build" and settings.root.resolve() == (repository / "evals").resolve()
    assert len(load_cases(settings.cases)) == 5  # the examples are valid cases
    assert "# root: .." in (repository / "evals" / "shipsafe.yaml").read_text()
    assert "reports/" in (repository / "evals" / ".gitignore").read_text()

    workflow = (repository / ".github" / "workflows" / "shipsafe.yml").read_text()
    assert "--config evals/shipsafe.yaml" in workflow and "path: evals/reports/" in workflow
    assert "${{ secrets.GROQ_API_KEY }}" in workflow
    yaml.safe_load(workflow)

    # The adapter is not filled in yet, so a run stops and says what to do.
    code, output = shipsafe("eval", "--config", "evals/shipsafe.yaml")
    assert code == 2 and "Connect your agent in shipsafe_adapter.py" in output


def test_nothing_is_overwritten(repository):
    (repository / "evals").mkdir()
    (repository / "evals" / "cases.yaml").write_text("mine")
    (repository / "evals" / ".gitignore").write_text("*.log\nreports/\n")
    code, output = shipsafe("init")
    assert code == 0 and "kept     evals" in output and "cases.yaml, which already exists" in output
    assert (repository / "evals" / "cases.yaml").read_text() == "mine"
    assert (repository / "evals" / ".gitignore").read_text() == "*.log\nreports/\n"
    assert "kept" in shipsafe("init")[1].split("shipsafe.yml")[0].splitlines()[-1]  # the workflow, second time


def test_another_folder_and_no_workflow(repository):
    assert shipsafe("init", "agents/support", "--no-workflow")[0] == 0
    assert (repository / "agents" / "support" / "shipsafe.yaml").exists()
    assert not (repository / ".github").exists()
    assert "# root: ../.." in (repository / "agents" / "support" / "shipsafe.yaml").read_text()


def test_outside_git(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code, output = shipsafe("init", ".")
    assert code == 0 and "not in a Git repository" in output
    assert (tmp_path / "shipsafe.yaml").exists() and not (tmp_path / ".github").exists()
