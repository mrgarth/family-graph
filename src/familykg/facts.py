"""Load the effective base facts of a data folder.

    effective base = (base.ttl − retractions) ∪ additions

``edits.ttl`` holds hand edits as plain added triples plus retractions:
standard RDF reifications typed ``app:Retraction`` that name one base triple
to drop. See ``familykg.edits``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rdflib import Graph, URIRef
from rdflib.namespace import RDF

from familykg.ns import APP
from familykg.paths import base_path, data_dir, edits_path
from familykg.turtle_io import bind_prefixes

RETRACTION = APP.Retraction


@dataclass
class Layers:
    base: Graph
    additions: Graph
    retractions: dict[tuple, URIRef]  # retracted triple -> retraction node

    def effective(self) -> Graph:
        graph = Graph()
        bind_prefixes(graph)
        for triple in self.base:
            if triple not in self.retractions:
                graph.add(triple)
        graph += self.additions
        return graph


def _parse(path: Path) -> Graph:
    graph = Graph()
    bind_prefixes(graph)
    if path.exists() and path.stat().st_size > 0:
        graph.parse(path, format="turtle")
    return graph


def split_edits(edits: Graph) -> tuple[Graph, dict[tuple, URIRef]]:
    """Separate added triples from retraction statements."""
    retractions: dict[tuple, URIRef] = {}
    nodes = set(edits.subjects(RDF.type, RETRACTION))
    for node in nodes:
        triple = (
            edits.value(node, RDF.subject),
            edits.value(node, RDF.predicate),
            edits.value(node, RDF.object),
        )
        if None not in triple:
            retractions[triple] = node
    additions = Graph()
    bind_prefixes(additions)
    for triple in edits:
        if triple[0] not in nodes:
            additions.add(triple)
    return additions, retractions


def load_layers(data: Path | None = None) -> Layers:
    data = data or data_dir()
    additions, retractions = split_edits(_parse(edits_path(data)))
    return Layers(_parse(base_path(data)), additions, retractions)


def load_base_graph(data: Path | None = None) -> Graph:
    return load_layers(data).effective()
