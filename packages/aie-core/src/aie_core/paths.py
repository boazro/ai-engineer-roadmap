"""Locate shared repository data (e.g. ``data/documents``) from any project or working directory."""

import os
from functools import cache
from pathlib import Path

DATA_DIR_ENV = "AIE_DATA_DIR"


@cache
def repo_root() -> Path:
    """Return the monorepo root: the nearest parent with ``uv.lock`` and a ``data/`` folder."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "uv.lock").is_file() and (parent / "data").is_dir():
            return parent
    raise RuntimeError(
        f"Could not find the repository root from {__file__}. "
        f"Set {DATA_DIR_ENV} to the data folder when running outside the repo (e.g. in Docker)."
    )


def data_dir() -> Path:
    """Shared data folder. ``AIE_DATA_DIR`` overrides it, e.g. inside a container image."""
    override = os.environ.get(DATA_DIR_ENV)
    return Path(override) if override else repo_root() / "data"


def documents_dir() -> Path:
    """Committed source documents shared by all projects."""
    return data_dir() / "documents"


def document_path(name: str) -> Path:
    """Path to a shared document, with a helpful error if it is missing."""
    path = documents_dir() / name
    if not path.is_file():
        available = sorted(
            p.name for p in documents_dir().glob("*") if p.is_file() and p.name != "README.md"
        )
        raise FileNotFoundError(
            f"Document {name!r} not found in {documents_dir()}. "
            f"Available: {', '.join(available) or 'none'}."
        )
    return path
