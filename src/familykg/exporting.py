"""Export the asserted facts of a data folder as one Turtle file.

The export is the effective base: ``(base.ttl − retractions) ∪ additions``.
It holds no derived triples and no ``app:Retraction`` statements, so it can
be imported as a fresh ``base.ttl`` through the existing Turtle import path.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from rdflib import Graph
from rdflib.namespace import RDF

from familykg.facts import RETRACTION, load_base_graph
from familykg.importing import ImportRefused
from familykg.paths import data_dir, repo_root
from familykg.shapes import Violation, validate
from familykg.turtle_io import turtle_text

HEADER = """\
# Asserted family facts exported by familykg.
# Effective base only: (base.ttl - retractions) + additions.
# No derived kinship and no app:Retraction statements.
# Import this file on the Data tab (or: familykg import <file>)."""


class ExportError(ValueError):
    def __init__(self, message: str, violations: list[Violation] | None = None):
        super().__init__(message)
        self.violations = violations or []


def default_export_name(when: date | None = None) -> str:
    return f"family-tree-{(when or date.today()).isoformat()}.ttl"


def asserted_graph(data: Path | None = None) -> Graph:
    """The graph that an export serialises: asserted facts only."""
    return load_base_graph(data)


def export_turtle(
    data: Path | None = None,
    root: Path | None = None,
) -> str:
    """Serialize the asserted facts as Turtle text. Raises ExportError if shapes fail."""
    root = root or repo_root()
    data = data or data_dir(root)
    graph = asserted_graph(data)
    if any(graph.subjects(RDF.type, RETRACTION)):
        raise ExportError("Export unexpectedly contains app:Retraction statements.")
    violations = validate(graph, root)
    if violations:
        raise ExportError(
            f"The asserted facts do not conform to ontology/shapes.ttl ({len(violations)} problems).",
            violations,
        )
    return turtle_text(graph, HEADER)


def export_to_path(
    path: Path | None = None,
    data: Path | None = None,
    root: Path | None = None,
) -> Path:
    """Write the export to ``path`` (default: family-tree-YYYY-MM-DD.ttl in cwd)."""
    out = path or Path(default_export_name())
    text = export_turtle(data, root)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(out)
    return out


def assert_importable(text: str, root: Path | None = None) -> None:
    """Refuse if the Turtle would not import. Used by tests."""
    from familykg.importing import parse_import

    try:
        parse_import(default_export_name(), text, root)
    except ImportRefused as exc:
        raise ExportError(str(exc), exc.violations) from exc
