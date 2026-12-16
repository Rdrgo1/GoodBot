"""Create and list user projects, which always live outside the GoodBot source tree.

A project is just a folder. New projects are created under the configured
projects directory (default ~/GoodBotProjects) and get a fresh Git
repository. Existing folders can also be opened as projects.
"""

import re
from pathlib import Path

from . import git

NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,63}$")
SOURCE_ROOT = Path(__file__).resolve().parent.parent


class ProjectError(Exception):
    """A project could not be created or opened."""


def list_projects(projects_dir, external=()) -> list:
    """Return absolute paths of all projects: folders in projects_dir plus opened folders."""
    found = []
    base = Path(projects_dir).expanduser()
    if base.is_dir():
        found = [p.resolve() for p in base.iterdir() if p.is_dir() and not p.name.startswith(".")]
    found += [Path(p) for p in external if Path(p).is_dir()]
    unique = {str(p): p for p in found}
    return sorted(unique.values(), key=lambda p: p.name.lower())


def create(projects_dir, name: str, init_git=True) -> Path:
    """Create an empty project folder (with Git when available) and return its path."""
    name = name.strip()
    if not NAME_PATTERN.match(name) or name in (".", ".."):
        raise ProjectError("Use 1-64 letters, digits, spaces, dots, dashes or underscores.")
    base = Path(projects_dir).expanduser()
    base.mkdir(parents=True, exist_ok=True)
    path = (base / name).resolve()
    if path.exists():
        raise ProjectError(f"A project named {name!r} already exists.")
    check_location(path)
    path.mkdir()
    if init_git and git.available():
        git.init(path)
    return path


def check_location(path) -> Path:
    """Refuse folders that would mix user work with GoodBot's own source or system roots."""
    path = Path(path).expanduser().resolve()
    if path == SOURCE_ROOT or path.is_relative_to(SOURCE_ROOT) or SOURCE_ROOT.is_relative_to(path):
        raise ProjectError("Projects cannot be inside (or contain) the GoodBot source folder.")
    if path in (Path("/"), Path.home().resolve()) or len(path.parts) < 3:
        raise ProjectError("Choose a specific project folder, not your home or a system directory.")
    return path
