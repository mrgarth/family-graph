"""Where things live.

App files (ontology, sample data) sit in the repository. One user's family
data sits in a separate data folder: ``FAMILYKG_DATA_DIR``, or ``user-data/``
in the repository. Nothing the app writes goes anywhere else, except the model
settings in ``.env`` at the repository root.
"""

from __future__ import annotations

import os
from pathlib import Path


def repo_root() -> Path:
    env = os.environ.get("FAMILYKG_ROOT")
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parents[2]


def _dotenv(name: str, root: Path | None = None) -> str | None:
    """One value from .env at the repository root (the settings module owns writing it)."""
    path = (root or repo_root()) / ".env"
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip().removeprefix("export ").strip()
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1].strip().strip("\"'") or None
    return None


def data_dir(root: Path | None = None) -> Path:
    env = os.environ.get("FAMILYKG_DATA_DIR") or _dotenv("FAMILYKG_DATA_DIR", root)
    if env:
        path = Path(env)
        if not path.is_absolute():
            path = (root or repo_root()) / path
        return path.resolve()
    return (root or repo_root()) / "user-data"


# App files -----------------------------------------------------------------


def ontology_dir(root: Path | None = None) -> Path:
    return (root or repo_root()) / "ontology"


def ontology_path(root: Path | None = None) -> Path:
    """Our own terms (kin:)."""
    return ontology_dir(root) / "kin.ttl"


def alignment_path(root: Path | None = None) -> Path:
    """Axioms about the schema.org terms we reuse, and skos:closeMatch mappings."""
    return ontology_dir(root) / "align.ttl"


def ontology_paths(root: Path | None = None) -> tuple[Path, Path]:
    """The OWL input of the reasoner: kin.ttl and align.ttl."""
    return ontology_path(root), alignment_path(root)


def sibling_rules_path(root: Path | None = None) -> Path:
    """Guarded sibling CONSTRUCT. See ontology/rules/siblings.rq."""
    return ontology_dir(root) / "rules" / "siblings.rq"


def vocabulary_path(root: Path | None = None) -> Path:
    return ontology_dir(root) / "vocabulary.ttl"


def app_vocabulary_path(root: Path | None = None) -> Path:
    return ontology_dir(root) / "app.ttl"


def profile_path(root: Path | None = None) -> Path:
    return ontology_dir(root) / "profile.ttl"


def shapes_path(root: Path | None = None) -> Path:
    return ontology_dir(root) / "shapes.ttl"


def sample_dir(root: Path | None = None) -> Path:
    return (root or repo_root()) / "sample-data"


def sample_gedcom_path(root: Path | None = None) -> Path:
    return sample_dir(root) / "family.ged"


def sample_turtle_path(root: Path | None = None) -> Path:
    return sample_dir(root) / "family.ttl"


def env_path(root: Path | None = None) -> Path:
    return (root or repo_root()) / ".env"


# Data folder ---------------------------------------------------------------


def base_path(data: Path | None = None) -> Path:
    """Imported base facts. Every import replaces this file."""
    return (data or data_dir()) / "base.ttl"


def edits_path(data: Path | None = None) -> Path:
    """Hand edits: added triples and retractions. Imports never touch it."""
    return (data or data_dir()) / "edits.ttl"


def derived_path(data: Path | None = None) -> Path:
    return (data or data_dir()) / "derived.ttl"


def backups_dir(data: Path | None = None) -> Path:
    return (data or data_dir()) / "backups"


def ask_log_path(data: Path | None = None) -> Path:
    return (data or data_dir()) / "ask-log.jsonl"


def last_import_path(data: Path | None, suffix: str) -> Path:
    """A copy of the file most recently imported, kept for reference."""
    return (data or data_dir()) / f"last-import{suffix}"
