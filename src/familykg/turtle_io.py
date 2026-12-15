"""Grouped Turtle writer so data files stay readable by hand."""

from __future__ import annotations

from pathlib import Path

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

from familykg.ns import APP, EDIT, FHKB, PERSON, SCHEMA

_PREFIXES = (
    ("fhkb", FHKB),
    ("person", PERSON),
    ("app", APP),
    ("edit", EDIT),
    ("schema", SCHEMA),
    ("owl", OWL),
    ("rdf", RDF),
    ("rdfs", RDFS),
    ("xsd", XSD),
)


def bind_prefixes(graph: Graph) -> None:
    for prefix, namespace in _PREFIXES:
        graph.namespace_manager.bind(prefix, namespace, override=True, replace=True)


def turtle_text(graph: Graph, header: str = "") -> str:
    bind_prefixes(graph)
    manager = graph.namespace_manager
    subjects = sorted(
        {s for s in graph.subjects() if isinstance(s, URIRef)},
        key=lambda s: s.n3(manager),
    )
    lines = [header.rstrip(), ""] if header.strip() else []
    for prefix, namespace in _PREFIXES:
        lines.append(f"@prefix {prefix}: <{namespace}> .")
    lines.append("")
    priority = {"rdf:type": 0, "rdfs:label": 1}
    for subject in subjects:
        triples = [t for t in graph.triples((subject, None, None)) if not isinstance(t[2], BNode)]
        if not triples:
            continue
        triples.sort(
            key=lambda t: (
                priority.get(t[1].n3(manager), 10),
                t[1].n3(manager),
                t[2].n3(manager),
            )
        )
        chunks = [f"    {p.n3(manager)} {o.n3(manager)}" for _, p, o in triples]
        lines.append(subject.n3(manager))
        lines.append(" ;\n".join(chunks) + " .")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_turtle(graph: Graph, path: Path, header: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(turtle_text(graph, header), encoding="utf-8")
    tmp.replace(path)


def literal(value: str | int) -> Literal:
    if isinstance(value, int):
        return Literal(value, datatype=XSD.integer)
    return Literal(value)
