"""Grouped Turtle writer so data files stay readable by hand."""

from __future__ import annotations

from pathlib import Path

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

from familykg.ns import APP, EDIT, KIN, PERSON, SCHEMA

_PREFIXES = (
    ("schema", SCHEMA),
    ("kin", KIN),
    ("person", PERSON),
    ("app", APP),
    ("edit", EDIT),
    ("owl", OWL),
    ("rdf", RDF),
    ("rdfs", RDFS),
    ("xsd", XSD),
)


def bind_prefixes(graph: Graph) -> None:
    for prefix, namespace in _PREFIXES:
        graph.namespace_manager.bind(prefix, namespace, override=True, replace=True)


def turtle_text(graph: Graph, header: str = "") -> str:
    """Grouped, sorted Turtle: one block per subject, the same text for the same graph.

    Blank nodes are kept. One used as the object of exactly one triple is
    written inline as ``[ ... ]`` (nested as deep as it goes); any other blank
    node (a subject only, shared, or on a cycle) gets a ``_:bN`` label,
    numbered in a content-based order so the output stays deterministic.
    """
    bind_prefixes(graph)
    manager = graph.namespace_manager
    priority = {"rdf:type": 0, "rdfs:label": 1}
    used: set[str] = set()

    refs: dict[BNode, int] = {}
    for obj in graph.objects():
        if isinstance(obj, BNode):
            refs[obj] = refs.get(obj, 0) + 1
    bnodes = {s for s in graph.subjects() if isinstance(s, BNode)} | set(refs)
    inline = {node for node in bnodes if refs.get(node) == 1}

    def reach(roots) -> set[BNode]:
        seen: set[BNode] = set()
        stack = list(roots)
        while stack:
            node = stack.pop()
            for obj in graph.objects(node, None):
                if isinstance(obj, BNode) and obj in inline and obj not in seen:
                    seen.add(obj)
                    stack.append(obj)
        return seen

    # An inline candidate that no labelled subject reaches sits on a cycle of
    # inline nodes; label one and try again until every blank node is reached.
    while True:
        roots = {s for s in graph.subjects() if isinstance(s, URIRef)} | (bnodes - inline)
        orphans = inline - reach(roots)
        if not orphans:
            break
        inline.discard(min(orphans, key=lambda node: _shape(graph, node, manager)))

    labelled = sorted(bnodes - inline, key=lambda node: _shape(graph, node, manager))
    labels = {node: f"_:b{n}" for n, node in enumerate(labelled)}

    def term(node, depth: int) -> str:
        if isinstance(node, BNode):
            if node in labels:
                return labels[node]
            body = body_of(node, depth + 1)
            if not body:
                return "[]"
            return "[\n" + body + "\n" + "    " * depth + "]"
        if isinstance(node, URIRef):
            used.add(node.n3(manager).split(":", 1)[0])
        if isinstance(node, Literal) and node.datatype:
            used.add(node.datatype.n3(manager).split(":", 1)[0])
        return node.n3(manager)

    def body_of(subject, depth: int) -> str:
        rows = [(p, o, term(p, depth), term(o, depth)) for _, p, o in graph.triples((subject, None, None))]
        rows.sort(key=lambda r: (priority.get(r[2], 10), r[2], r[3]))
        return " ;\n".join(f"{'    ' * depth}{p} {o}" for _, _, p, o in rows)

    lines = [header.rstrip(), ""] if header.strip() else []
    for prefix, namespace in _PREFIXES:
        lines.append(f"@prefix {prefix}: <{namespace}> .")
    prefix_at = len(lines)
    lines.append("")
    subjects = sorted({s for s in graph.subjects() if isinstance(s, URIRef)}, key=lambda s: s.n3(manager))
    for subject in [*subjects, *labelled]:
        body = body_of(subject, 1)
        if not body:
            continue
        lines.append(term(subject, 0))
        lines.append(body + " .")
        lines.append("")
    # Terms outside the fixed prefixes (dcterms:identifier, inferred from
    # kin:gedcomId) are written with whatever prefix rdflib bound for them.
    ours = {prefix for prefix, _ in _PREFIXES}
    extra = [f"@prefix {prefix}: <{namespace}> ." for prefix, namespace in sorted(manager.namespaces()) if prefix in used and prefix not in ours]
    lines[prefix_at:prefix_at] = extra
    return "\n".join(lines).rstrip() + "\n"


def _shape(graph: Graph, node: BNode, manager) -> tuple:
    """A sort key for a blank node from its own triples, ignoring blank-node ids."""
    def show(term) -> str:
        return "_" if isinstance(term, BNode) else term.n3(manager)

    return (
        tuple(sorted((show(p), show(o)) for _, p, o in graph.triples((node, None, None)))),
        tuple(sorted((show(s), show(p)) for s, p, _ in graph.triples((None, None, node)))),
    )


def write_turtle(graph: Graph, path: Path, header: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(turtle_text(graph, header), encoding="utf-8")
    tmp.replace(path)


def literal(value: str | int) -> Literal:
    if isinstance(value, int):
        return Literal(value, datatype=XSD.integer)
    return Literal(value)
