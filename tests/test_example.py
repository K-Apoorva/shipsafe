from pathlib import Path
from shutil import copytree, ignore_patterns

from typer.testing import CliRunner

from shipsafe.cli import app


def test_the_practice_agent(tmp_path):
    folder = tmp_path / "delivery"
    copytree(Path(__file__).parents[1] / "examples" / "delivery", folder, ignore=ignore_patterns("reports"))

    def shipsafe(*args):
        return CliRunner().invoke(app, [*args, "--config", str(folder / "shipsafe.yaml")]).exit_code

    assert [shipsafe("eval"), shipsafe("approve"), shipsafe("gate")] == [0, 0, 0]
    rules = folder / "rules.yaml"
    rules.write_text(rules.read_text().replace("45", "5"))
    assert shipsafe("gate") == 1
    assert shipsafe("rollback", "v1", "--yes") == 0
    assert "45" in rules.read_text()
