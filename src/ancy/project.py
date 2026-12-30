"""Where ancy keeps what it knows about a project: ~/.ancy/projects/<name>-<hash>/.

Nothing is written into the project itself.
"""

import hashlib
import json
import os
import re
import tempfile
from datetime import date
from pathlib import Path


class ProjectError(Exception):
    pass


def ancy_home() -> Path:
    return Path(os.environ.get("ANCY_HOME") or Path.home() / ".ancy").resolve()


def project_root(start: str | Path) -> Path:
    """The nearest folder holding .git, else start itself.

    This way a subfolder belongs to the same project. A repository at the home
    folder (for dotfiles) is ignored, or everything would be one project.
    """
    start = Path(start).resolve()
    for folder in (start, *start.parents):
        if folder == Path.home().resolve():
            break
        if (folder / ".git").exists():
            return folder
    return start


def project_dir(root: Path) -> Path:
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", root.name).strip("-.")[:40] or "project"
    digest = hashlib.sha256(os.fsencode(root)).hexdigest()[:12]
    return ancy_home() / "projects" / f"{name}-{digest}"


def write_atomic(path: Path, text: str) -> None:
    """Write aside and move into place, so the file is never half written."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)  # already gone if it was moved


def open_project(start: str | Path) -> Path:
    """Return the project's data folder, creating it and meta.json if needed."""
    root = project_root(start)
    folder = project_dir(root)
    meta = folder / "meta.json"
    # What ancy remembers about a project is private to the user.
    for part in (folder.parent.parent, folder.parent, folder):
        part.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        saved = json.loads(meta.read_text(encoding="utf-8"))["path"]
    except FileNotFoundError:
        saved = None
    except (ValueError, KeyError, TypeError):
        saved = None  # damaged: it holds nothing that cannot be written again
    if saved == str(root):
        return folder
    if saved is not None:
        raise ProjectError(f"{folder} belongs to {saved}, not {root}")

    data = {"version": 1, "path": str(root), "created": date.today().isoformat()}
    write_atomic(meta, json.dumps(data, indent=2))
    return folder
