"""Replace the base facts of a data folder with an imported file.

Two formats:

- **GEDCOM** (``.ged``, as Ancestry exports it): converted by
  ``familykg.gedcom_import``. Shape violations are reported as warnings; a
  family tree export is taken as it is.
- **Turtle** (``.ttl``): must parse, must hold at least one ``schema:Person``,
  and must conform to ``ontology/shapes.ttl``. Otherwise nothing changes and
  the violations are returned.

An import backs up ``base.ttl`` and ``edits.ttl``, replaces ``base.ttl``,
keeps ``edits.ttl`` (unless asked to clear it), and rematerializes.
Merging two trees is out of scope (docs/build/decisions.md, D6).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from rdflib import Graph
from rdflib.namespace import RDF

from familykg.backup import backup_file
from familykg.gedcom_import import GedcomError, gedcom_to_graph
from familykg.materialize import materialize
from familykg.ns import KIN, SCHEMA
from familykg.paths import (
    base_path,
    data_dir,
    edits_path,
    last_import_path,
    repo_root,
    sample_turtle_path,
)
from familykg.shapes import Violation, validate
from familykg.turtle_io import bind_prefixes, turtle_text

MAX_BYTES = 50 * 1024 * 1024


class ImportRefused(ValueError):
    def __init__(self, message: str, violations: list[Violation] | None = None):
        super().__init__(message)
        self.violations = violations or []


@dataclass
class ImportResult:
    format: str
    people: int
    marriages: int
    triples: int
    derived: int
    warnings: list[Violation] = field(default_factory=list)
    backups: list[str] = field(default_factory=list)
    editsCleared: bool = False

    def as_dict(self) -> dict:
        return {
            "format": self.format,
            "people": self.people,
            "marriages": self.marriages,
            "triples": self.triples,
            "derivedTriples": self.derived,
            "warnings": [w.as_dict() for w in self.warnings],
            "backups": self.backups,
            "editsCleared": self.editsCleared,
        }


def detect_format(filename: str, text: str) -> str:
    name = filename.lower()
    if name.endswith(".ged") or name.endswith(".gedcom"):
        return "gedcom"
    if name.endswith((".ttl", ".turtle")):
        return "turtle"
    if text.lstrip("﻿").lstrip().startswith("0 HEAD"):
        return "gedcom"
    return "turtle"


def parse_import(filename: str, text: str, root: Path | None = None) -> tuple[str, Graph, list[Violation]]:
    """Parse and check a file without writing anything. Raises ImportRefused."""
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ImportRefused("The file is larger than 50 MB.")
    kind = detect_format(filename, text)
    if kind == "gedcom":
        try:
            graph, _ = gedcom_to_graph(text)
        except GedcomError as exc:
            raise ImportRefused(str(exc)) from exc
        if not set(graph.subjects(RDF.type, SCHEMA.Person)):
            raise ImportRefused("The GEDCOM file has no people (no INDI records).")
        return kind, graph, validate(graph, root)
    graph = Graph()
    bind_prefixes(graph)
    try:
        graph.parse(data=text, format="turtle")
    except Exception as exc:  # noqa: BLE001 - rdflib raises several parser error types
        raise ImportRefused(f"The file is not valid Turtle: {exc}") from exc
    if not set(graph.subjects(RDF.type, SCHEMA.Person)):
        raise ImportRefused(
            "The Turtle file has no schema:Person. People must be typed "
            "<https://schema.org/Person>."
        )
    violations = validate(graph, root)
    if violations:
        raise ImportRefused(
            f"The Turtle file does not conform to ontology/shapes.ttl ({len(violations)} problems). Nothing was imported.",
            violations,
        )
    return kind, graph, []


def import_text(
    filename: str,
    text: str,
    data: Path | None = None,
    root: Path | None = None,
    *,
    clear_edits: bool = False,
    time_limit: float | None = None,
    limit_specified: bool = False,
) -> ImportResult:
    root = root or repo_root()
    data = data or data_dir(root)
    kind, graph, warnings = parse_import(filename, text, root)
    data.mkdir(parents=True, exist_ok=True)
    backups = [str(p) for p in (backup_file(base_path(data), data), backup_file(edits_path(data), data)) if p]
    header = (
        f"# Base facts imported from {Path(filename).name} ({kind}).\n"
        "# Every import replaces this file (the previous copy is in backups/).\n"
        "# Hand edits live in edits.ttl, which imports keep."
    )
    tmp = base_path(data).with_suffix(".ttl.tmp")
    tmp.write_text(turtle_text(graph, header), encoding="utf-8")
    tmp.replace(base_path(data))
    suffix = ".ged" if kind == "gedcom" else ".ttl"
    for old in data.glob("last-import.*"):
        old.unlink()
    last_import_path(data, suffix).write_text(text, encoding="utf-8")
    if clear_edits and edits_path(data).exists():
        edits_path(data).unlink()
    # Leave any previous derived.ttl in place until materialize succeeds.
    # A timeout then keeps the old inferred triples, marked out of date.
    if limit_specified:
        derived = materialize(data, root, time_limit=time_limit)
    else:
        derived = materialize(data, root)
    people = len(set(graph.subjects(RDF.type, SCHEMA.Person)))
    marriages = len(set(graph.subjects(RDF.type, KIN.Marriage)))
    return ImportResult(
        format=kind,
        people=people,
        marriages=marriages,
        triples=len(graph),
        derived=derived["derivedTriples"],
        warnings=warnings,
        backups=backups,
        editsCleared=clear_edits,
    )


def import_file(
    path: Path,
    data: Path | None = None,
    root: Path | None = None,
    *,
    clear_edits: bool = False,
    time_limit: float | None = None,
    limit_specified: bool = False,
) -> ImportResult:
    return import_text(
        path.name,
        path.read_text(encoding="utf-8"),
        data,
        root,
        clear_edits=clear_edits,
        time_limit=time_limit,
        limit_specified=limit_specified,
    )


def load_sample(
    data: Path | None = None,
    root: Path | None = None,
    *,
    clear_edits: bool = False,
    time_limit: float | None = None,
    limit_specified: bool = False,
) -> ImportResult:
    """Import the fictional sample family."""
    root = root or repo_root()
    return import_file(
        sample_turtle_path(root),
        data,
        root,
        clear_edits=clear_edits,
        time_limit=time_limit,
        limit_specified=limit_specified,
    )
