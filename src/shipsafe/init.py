"""Sets ShipSafe up in another project, without overwriting anything that is there."""

from os.path import relpath
from pathlib import Path

TEMPLATES = Path(__file__).with_name("templates")
WORKFLOW = Path(".github/workflows/shipsafe.yml")


def find_repository(folder: Path) -> Path | None:
    """The top folder of the Git repository that holds `folder`, if any."""
    for parent in [folder, *folder.parents]:
        if (parent / ".git").exists():
            return parent
    return None


def plan(folder: Path, workflow: bool) -> dict[Path, str]:
    """Each file to create -> its contents."""
    folder = folder.resolve()
    root = find_repository(folder) or folder
    files = {
        folder / name: (TEMPLATES / name).read_text(encoding="utf-8")
        for name in ("shipsafe.yaml", "shipsafe_adapter.py", "cases.yaml")
    }
    files[folder / "shipsafe.yaml"] = files[folder / "shipsafe.yaml"].replace(
        "__ROOT__", Path(relpath(root, folder)).as_posix()
    )
    if workflow and find_repository(folder):
        config = (folder / "shipsafe.yaml").relative_to(root).as_posix()
        reports = (folder / "reports").relative_to(root).as_posix() + "/"
        text = (TEMPLATES / "workflow.yml").read_text(encoding="utf-8")
        files[root / WORKFLOW] = text.replace("__CONFIG__", config).replace("__REPORTS__", reports)
    return files


def ignore_reports(folder: Path) -> bool:
    """Keep `reports/` out of Git. True if .gitignore was changed."""
    path = folder / ".gitignore"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if any(line.strip() in ("reports/", "reports", "/reports/") for line in text.splitlines()):
        return False
    separator = "\n" if text and not text.endswith("\n") else ""
    path.write_text(f"{text}{separator}# Runs and dashboards from ShipSafe\nreports/\n", encoding="utf-8")
    return True
