"""Check base facts against ontology/shapes.ttl with pySHACL.

Import (Turtle) and the editor call ``validate``. Violations come back as
short sentences that name the person by label, so the UI can show them as
they are.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pyshacl import validate as shacl_validate
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF, RDFS, SH

from familykg.paths import ontology_paths, repo_root, shapes_path


@dataclass(frozen=True)
class Violation:
    focus: str
    focus_label: str
    path: str | None
    value: str | None
    message: str

    @property
    def text(self) -> str:
        return f"{self.focus_label}: {self.message}"

    def as_dict(self) -> dict:
        return {
            "focus": self.focus,
            "focusLabel": self.focus_label,
            "path": self.path,
            "value": self.value,
            "message": self.message,
            "text": self.text,
        }


@lru_cache(maxsize=2)
def _shapes(root: str) -> Graph:
    graph = Graph()
    graph.parse(shapes_path(Path(root)), format="turtle")
    return graph


@lru_cache(maxsize=2)
def _class_tree(root: str) -> Graph:
    """Only the subclass axioms, so sh:class sees a kin:Man as a schema:Person.

    Domain and range axioms are left out on purpose: with them, any object of
    hasFather would be inferred to be a person, and the check that a father
    exists in the file would always pass.
    """
    ontology = Graph()
    for path in ontology_paths(Path(root)):
        ontology.parse(path, format="turtle")
    tree = Graph()
    for triple in ontology.triples((None, RDFS.subClassOf, None)):
        if isinstance(triple[2], URIRef):
            tree.add(triple)
    return tree


def validate(data: Graph, root: Path | None = None, focus: set[URIRef] | None = None) -> list[Violation]:
    """Violations in ``data``. With ``focus``, only those about these nodes."""
    key = str((root or repo_root()).resolve())
    conforms, report, _ = shacl_validate(
        data,
        shacl_graph=_shapes(key),
        ont_graph=_class_tree(key),
        inference="none",
        abort_on_first=False,
        allow_warnings=True,
    )
    if conforms:
        return []
    found: list[Violation] = []
    seen: set[tuple] = set()
    for result in report.subjects(RDF.type, SH.ValidationResult):
        node = report.value(result, SH.focusNode)
        if focus is not None and node not in focus:
            continue
        path = report.value(result, SH.resultPath)
        value = report.value(result, SH.value)
        message = report.value(result, SH.resultMessage)
        text = str(message) if message else "does not conform"
        text = text.replace(str(value), _label(data, value)) if value is not None else text
        key_ = (str(node), str(path), text)
        if key_ in seen:
            continue
        seen.add(key_)
        found.append(
            Violation(
                focus=str(node),
                focus_label=_label(data, node),
                path=_short(path) if path is not None else None,
                value=_label(data, value) if value is not None else None,
                message=text,
            )
        )
    found.sort(key=lambda item: (item.focus_label, item.message))
    return found


def _label(graph: Graph, node) -> str:
    if node is None:
        return ""
    if isinstance(node, Literal):
        return str(node)
    label = graph.value(node, RDFS.label)
    if label:
        return str(label)
    return str(node).rstrip("/").rsplit("/", 1)[-1]


def _short(path) -> str:
    text = str(path)
    for sep in ("#", "/"):
        if sep in text:
            text = text.rsplit(sep, 1)[-1]
    return text
