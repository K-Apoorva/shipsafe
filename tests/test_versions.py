"""Versions, on a small agent that answers with whatever its prompt file says."""

import os

import pytest
from typer.testing import CliRunner

from shipsafe.cli import app
from shipsafe.versions import Version, changed_files, read_version, restore

AGENT = """
from pathlib import Path
from shipsafe.adapter import AgentResult

class Parrot:
    def run(self, question, extra_passages):
        return AgentResult(answer=Path(__file__).with_name("prompt.md").read_text())

build = Parrot
"""


@pytest.fixture
def project(tmp_path):
    name = f"parrot_{tmp_path.name.replace('-', '_')}"  # modules are cached by name
    (tmp_path / f"{name}.py").write_text(AGENT)
    (tmp_path / "prompt.md").write_text("red blue")
    (tmp_path / "cases.yaml").write_text(
        "- {id: c-1, type: answerable, question: 'A?', facts: [[red]]}\n"
        "- {id: c-2, type: answerable, question: 'B?', facts: [[blue]]}\n"
    )
    (tmp_path / "shipsafe.yaml").write_text(
        f"{{agent: '{name}:build', files: ['*.md'], cases: cases.yaml, baseline: b.json, repeats: 1}}"
    )
    return tmp_path


def shipsafe(project, *args, answer=None):
    done = CliRunner().invoke(app, [*args, "--config", str(project / "shipsafe.yaml")], input=answer)
    return done.exit_code, done.output


def test_from_first_version_to_rollback(project):
    prompt = project / "prompt.md"
    assert "have not been tested" in shipsafe(project, "versions")[1]
    assert shipsafe(project, "eval", "--note", "first")[0] == 0
    assert shipsafe(project, "approve")[0] == 0
    prompt.write_text("red")
    (project / "extra.md").write_text("new file")
    code, output = shipsafe(project, "approve")
    assert code == 2 and "changed after that report" in output
    assert shipsafe(project, "gate", "--note", "shorter")[0] == 1

    lines = shipsafe(project, "versions")[1].splitlines()
    assert lines[0].startswith("v1") and "first  [approved]" in lines[0] and "correctness 100%" in lines[1]
    assert lines[2].startswith("v2") and "blocked" in lines[2] and "[current files]" in lines[2]

    for args in (["v1", "v2"], ["v1"]):
        output = shipsafe(project, "compare", *args)[1]
        assert "-red blue" in output and "+red" in output and "extra.md" in output
        assert "Cases that got worse: c-2" in output
    assert "Cases that got better: c-2" in shipsafe(project, "compare", "v2", "v1")[1]
    assert shipsafe(project, "dashboard")[0] == 0
    page = (project / "reports" / "dashboard.html").read_text(encoding="utf-8")
    assert "What changed since the baseline" in page and "extra.md added" in page

    assert shipsafe(project, "rollback", "v1", answer="n\n")[0] == 2
    assert prompt.read_text() == "red"
    code, output = shipsafe(project, "rollback", "v1", answer="y\n")
    assert code == 0 and "delete extra.md" in output and "already the baseline" in output
    assert prompt.read_text() == "red blue" and not (project / "extra.md").exists()
    assert not (project / "reports" / "replaced").exists()  # v2 is in the history


def test_rollback_restores_the_baseline_and_keeps_untested_files(project):
    prompt = project / "prompt.md"
    for text in ("red blue", "blue red"):
        prompt.write_text(text)
        assert [shipsafe(project, "eval")[0], shipsafe(project, "approve")[0]] == [0, 0]
    prompt.write_text("never tested")
    assert "can't be compared" in shipsafe(project, "compare", "v1")[1]
    code, output = shipsafe(project, "rollback", "v1", "--yes")
    assert code == 0 and "v1 is the baseline again" in output
    [saved] = (project / "reports" / "replaced").iterdir()
    assert "never tested" in saved.read_text()
    assert "[approved, current files]" in shipsafe(project, "versions")[1].splitlines()[0]


def test_rollback_does_not_approve_a_version_below_the_minimum(project):
    (project / "prompt.md").write_text("red")
    shipsafe(project, "eval")
    (project / "prompt.md").write_text("red blue")
    shipsafe(project, "eval")
    shipsafe(project, "approve")
    config = project / "shipsafe.yaml"
    config.write_text(config.read_text().replace("repeats: 1", "repeats: 1, gate: {minimum: {correctness: 0.9}}"))
    before = (project / "b.json").read_text()
    assert "below the current minimum" in shipsafe(project, "rollback", "v1", "--yes")[1]
    assert (project / "b.json").read_text() == before


def test_a_changed_agent_cannot_resume(project):
    agent = next(project.glob("parrot_*.py"))
    agent.write_text(AGENT.replace("return", "if question == 'B?': raise RuntimeError('down')\n        return"))
    assert shipsafe(project, "eval")[0] == 2
    code, output = shipsafe(project, "eval")
    assert code == 2 and "--resume to continue" in output  # the saved cases are not thrown away
    (project / "prompt.md").write_text("changed")
    code, output = shipsafe(project, "eval", "--resume")
    assert code == 2 and "agent has changed since" in output


def test_an_unfinished_run_is_not_approved_as_the_one_before_it(project):
    assert shipsafe(project, "eval")[0] == 0
    unfinished = project / "reports" / "unfinished.json"
    unfinished.write_text("{}")
    later = (project / "reports" / "latest.json").stat().st_mtime + 5
    os.utime(unfinished, (later, later))
    code, output = shipsafe(project, "approve")
    assert code == 2 and "did not finish" in output
    assert shipsafe(project, "eval", "--restart")[0] == 0
    assert shipsafe(project, "approve")[0] == 0


def test_unknown_version_and_missing_files(project):
    assert shipsafe(project, "rollback", "v9")[0] == 2
    config = project / "shipsafe.yaml"
    config.write_text(config.read_text().replace("*.md", "*.txt"))
    code, output = shipsafe(project, "versions")
    assert code == 2 and "no file matches" in output
    config.write_text(config.read_text().replace("files: ['*.txt'], ", ""))
    code, output = shipsafe(project, "versions")
    assert code == 2 and "under `files`" in output
    assert shipsafe(project, "eval")[0] == 0  # versions are optional
    (project / "cases.yaml").write_text("- {id: c-1")
    code, output = shipsafe(project, "dashboard")
    assert code == 2 and "Could not read" in output and "cases.yaml" in output


def test_the_id_ignores_line_endings_but_not_text(tmp_path):
    def id_of(content):
        (tmp_path / "p.md").write_bytes(content)
        return read_version(tmp_path, ["*.md"]).id

    assert id_of(b"a\nb\n") == id_of(b"a\r\nb\r\n") != id_of(b"a\nc\n")


def test_secrets_and_files_outside_the_root_are_refused(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / ".env").write_text("KEY=1")
    (tmp_path / "other.md").write_text("x")
    for pattern in (".env*", "../*.md"):
        with pytest.raises(ValueError, match="can't be part"):
            read_version(root, [pattern])
    with pytest.raises(ValueError, match="outside"):
        restore(root, Version(id="a", files={}), Version(id="b", files={"../evil.md": "x"}))
    assert not (tmp_path / "evil.md").exists()


def test_restore_keeps_windows_line_endings(tmp_path):
    (tmp_path / "p.md").write_bytes(b"a\r\nb\r\n")
    now = read_version(tmp_path, ["*.md"])
    target = Version(id="x", files={"p.md": "c\nd\n", "sub/q.md": "q"})
    assert changed_files(now, target) == {"p.md": "changed", "sub/q.md": "added"}
    restore(tmp_path, now, target)
    assert (tmp_path / "p.md").read_bytes() == b"c\r\nd\r\n" and (tmp_path / "sub" / "q.md").read_text() == "q"


def test_a_case_no_version_gets_right_is_pointed_out(project):
    # c-3 expects "green", which the parrot never says: its expected answer is the likely mistake
    with (project / "cases.yaml").open("a") as cases:
        cases.write("- {id: c-3, type: answerable, question: 'C?', facts: [[green]]}\n")
    prompt = project / "prompt.md"
    output = shipsafe(project, "eval")[1]
    assert "No version" not in output  # one version says nothing yet
    prompt.write_text("red")
    output = shipsafe(project, "eval")[1]
    assert "No version of the 2 tested got these right, even once: c-3" in output  # not c-2: v1 got it
    assert "c-3" in shipsafe(project, "versions")[1].split("No version")[1]
