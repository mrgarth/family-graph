"""In-memory union of the ontology, the effective base facts, and derived triples."""

from __future__ import annotations

import threading
from pathlib import Path

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import RDF, RDFS

from familykg.facts import load_layers
from familykg.ns import KIN, SCHEMA
from familykg.paths import (
    app_vocabulary_path,
    base_path,
    data_dir,
    derived_path,
    ontology_paths,
    profile_path,
    repo_root,
    vocabulary_path,
)
from familykg.rag import functions
from familykg.rag.guard import Checked, check, run
from familykg.turtle_io import bind_prefixes


def term_json(graph: Graph, term) -> dict:
    if isinstance(term, URIRef):
        label = graph.value(term, RDFS.label)
        short = _short(graph, term)
        return {
            "type": "uri",
            "value": str(term),
            "label": str(label) if label else short,
        }
    if isinstance(term, Literal):
        payload = {"type": "literal", "value": str(term), "label": str(term)}
        if term.datatype:
            payload["datatype"] = str(term.datatype)
        if term.language:
            payload["lang"] = term.language
        return payload
    if isinstance(term, BNode):
        return {"type": "bnode", "value": str(term), "label": "_:" + str(term)}
    return {"type": "literal", "value": str(term), "label": str(term)}


def _short(graph: Graph, term: URIRef) -> str:
    try:
        n3 = term.n3(graph.namespace_manager)
    except Exception:
        n3 = str(term)
    if n3.startswith("<"):
        return str(term).rstrip("/").rsplit("/", 1)[-1]
    return n3.split(":", 1)[-1]


def result_json(graph: Graph, checked: Checked, box: dict) -> dict:
    """Serialize a guarded query result for the API and the answer prompt."""
    result = box["result"]
    payload: dict = {"notes": checked.notes, "limit": checked.limit}
    if checked.kind == "ask":
        return {**payload, "kind": "ask", "boolean": bool(result.askAnswer)}
    if checked.kind in {"construct", "describe"}:
        triples = [
            {"s": term_json(graph, s), "p": term_json(graph, p), "o": term_json(graph, o)}
            for s, p, o in result.graph
        ]
        triples.sort(key=lambda row: (row["s"]["label"], row["p"]["label"], row["o"]["label"]))
        return {**payload, "kind": "construct", "triples": triples}
    variables = [str(var) for var in box["vars"]]
    rows = []
    for row in box["rows"]:
        item = {}
        for var in box["vars"]:
            try:
                term = row[var]
            except KeyError:
                term = None
            if term is None:
                continue
            item[str(var)] = term_json(graph, term)
        rows.append(item)
    return {**payload, "kind": "select", "variables": variables, "rows": rows}


def run_sparql(graph: Graph, query: str) -> dict:
    """Guard, run, and serialize one query. Raises GuardError when it may not run."""
    checked = check(query)
    return result_json(graph, checked, run(graph, checked))


class Store:
    def __init__(self, root: Path | None = None, data: Path | None = None):
        self.root = root or repo_root()
        self.data = data or data_dir(self.root)
        self.graph = Graph()
        self._lock = threading.Lock()
        self.load()

    def ontology_graph(self) -> Graph:
        graph = Graph()
        bind_prefixes(graph)
        for path in ontology_paths(self.root):
            graph.parse(path, format="turtle")
        for extra in (vocabulary_path(self.root), app_vocabulary_path(self.root), profile_path(self.root)):
            if extra.exists():
                graph.parse(extra, format="turtle")
        return graph

    def load(self) -> dict:
        graph = self.ontology_graph()
        layers = load_layers(self.data)
        graph += layers.effective()
        derived = derived_path(self.data)
        if derived.exists():
            graph.parse(derived, format="turtle")
        with self._lock:
            self.graph = graph
            self._layers = layers
        functions.bind_graph(graph)
        return self.stats()

    def query(self, sparql: str) -> dict:
        with self._lock:
            graph = self.graph
        return run_sparql(graph, sparql)

    def stats(self) -> dict:
        with self._lock:
            graph = self.graph
            layers = self._layers
        people = len(set(graph.subjects(RDF.type, SCHEMA.Person)))
        marriages = len(set(graph.subjects(RDF.type, KIN.Marriage)))
        derived = derived_path(self.data)
        derived_count = _count(derived)
        return {
            "people": people,
            "marriages": marriages,
            "baseTriples": len(layers.base),
            "editTriples": len(layers.additions),
            "retractions": len(layers.retractions),
            "derivedTriples": derived_count,
            "triples": len(graph),
            "empty": people == 0,
            "hasBase": base_path(self.data).exists(),
            "dataDir": str(self.data),
        }


def _count(path: Path) -> int:
    if not path.exists():
        return 0
    graph = Graph()
    graph.parse(path, format="turtle")
    return len(graph)
