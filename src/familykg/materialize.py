"""Materialize kinship.

1. Guarded sibling rules (Python). OWL cannot say "someone else" without the
   reflexivity that made the published FHKB call people their own cousins.
2. OWL 2 RL via reasonable: inverses, subproperties, transitive ancestors,
   symmetric spouses, domain and range.
3. Property chains declared in the ontology. reasonable 0.4 loads
   owl:propertyChainAxiom but does not apply it, so this pass reads the lists.
4. Drop any kinship triple that still points a person at themselves.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF
from reasonable import PyReasoner

from familykg.facts import load_base_graph
from familykg.ns import FHKB, PERSON
from familykg.paths import data_dir, derived_path, ontology_path, repo_root
from familykg.turtle_io import bind_prefixes, write_turtle

ID_NS = str(PERSON)


def _sex(graph: Graph, person: URIRef) -> str | None:
    if (person, FHKB.hasSex, FHKB.male) in graph or (person, RDF.type, FHKB.Man) in graph:
        return "male"
    if (person, FHKB.hasSex, FHKB.female) in graph or (person, RDF.type, FHKB.Woman) in graph:
        return "female"
    return None


def guarded_siblings(abox: Graph) -> Graph:
    """Full siblings share both recorded parents. One shared parent is a half sibling."""
    fathers: dict[URIRef, set[URIRef]] = defaultdict(set)
    mothers: dict[URIRef, set[URIRef]] = defaultdict(set)
    for child, _, parent in abox.triples((None, FHKB.hasFather, None)):
        if isinstance(child, URIRef) and isinstance(parent, URIRef):
            fathers[child].add(parent)
    for child, _, parent in abox.triples((None, FHKB.hasMother, None)):
        if isinstance(child, URIRef) and isinstance(parent, URIRef):
            mothers[child].add(parent)

    derived = Graph()
    children = list(set(fathers) | set(mothers))
    for left in children:
        parents_left = fathers[left] | mothers[left]
        if not parents_left:
            continue
        for right in children:
            if left == right:
                continue
            parents_right = fathers[right] | mothers[right]
            shared = parents_left & parents_right
            if not shared:
                continue
            full = parents_left == parents_right and len(parents_left) == 2
            half = (not full) and len(shared) == 1
            if not full and not half:
                continue
            sex = _sex(abox, right)
            if full:
                derived.add((left, FHKB.hasSibling, right))
                if sex == "male":
                    derived.add((left, FHKB.hasBrother, right))
                elif sex == "female":
                    derived.add((left, FHKB.hasSister, right))
            else:
                derived.add((left, FHKB.hasHalfSibling, right))
                if sex == "male":
                    derived.add((left, FHKB.hasHalfBrother, right))
                elif sex == "female":
                    derived.add((left, FHKB.hasHalfSister, right))
    return derived


def _rdf_list(graph: Graph, node) -> list[URIRef] | None:
    items: list[URIRef] = []
    seen: set[str] = set()
    current = node
    while current is not None and current != RDF.nil:
        key = str(current)
        if key in seen:
            return None
        seen.add(key)
        first = graph.value(current, RDF.first)
        rest = graph.value(current, RDF.rest)
        if not isinstance(first, URIRef):
            return None
        items.append(first)
        current = rest
    return items


def apply_property_chains(graph: Graph) -> list[tuple]:
    """Evaluate owl:propertyChainAxiom lists against the current graph."""
    chains: list[tuple[URIRef, list[URIRef]]] = []
    for prop in graph.subjects(OWL.propertyChainAxiom, None):
        if not isinstance(prop, URIRef):
            continue
        for node in graph.objects(prop, OWL.propertyChainAxiom):
            sequence = _rdf_list(graph, node)
            if sequence:
                chains.append((prop, sequence))
    if not chains:
        return []

    index: dict[URIRef, dict[URIRef, set[URIRef]]] = defaultdict(lambda: defaultdict(set))
    for subject, predicate, obj in graph:
        if isinstance(predicate, URIRef) and isinstance(subject, URIRef) and isinstance(obj, URIRef):
            index[predicate][subject].add(obj)

    fresh: list[tuple] = []
    for prop, sequence in chains:
        current: dict[URIRef, set[URIRef]] = {
            start: set(ends) for start, ends in index[sequence[0]].items()
        }
        for predicate in sequence[1:]:
            step = index[predicate]
            nxt: dict[URIRef, set[URIRef]] = {}
            for start, nodes in current.items():
                reached: set[URIRef] = set()
                for node in nodes:
                    reached.update(step.get(node, ()))
                if reached:
                    nxt[start] = reached
            current = nxt
            if not current:
                break
        for start, ends in current.items():
            for end in ends:
                if start == end:
                    continue
                triple = (start, prop, end)
                if triple not in graph:
                    fresh.append(triple)
    return fresh


def _keep_derived(triple: tuple, base: Graph) -> bool:
    subject, predicate, obj = triple
    if triple in base:
        return False
    if isinstance(subject, BNode) or isinstance(obj, BNode) or isinstance(predicate, BNode):
        return False
    if not (isinstance(subject, URIRef) and str(subject).startswith(ID_NS)):
        return False
    if predicate == RDF.type and obj in (OWL.Thing, OWL.NamedIndividual):
        return False
    if predicate == OWL.sameAs:
        return False
    if subject == obj and isinstance(predicate, URIRef) and str(predicate).startswith(str(FHKB)):
        return False
    if isinstance(obj, Literal) and _same_lexical(base, subject, predicate, obj):
        return False
    return True


def _same_lexical(graph: Graph, subject, predicate, obj: Literal) -> bool:
    """Skip xsd:string copies of literals the base file already records."""
    for existing in graph.objects(subject, predicate):
        if isinstance(existing, Literal) and str(existing) == str(obj):
            return True
    return False


def materialize(data: Path | None = None, root: Path | None = None) -> dict[str, int]:
    """Rebuild derived.ttl in the data folder from its effective base facts."""
    root = root or repo_root()
    data = data or data_dir(root)
    ontology = Graph()
    ontology.parse(ontology_path(root), format="turtle")
    abox = load_base_graph(data)
    siblings = guarded_siblings(abox)

    base = Graph()
    base += ontology
    base += abox

    working = Graph()
    working += base
    working += siblings
    bind_prefixes(working)

    iterations = 0
    for iterations in range(1, 8):
        reasoner = PyReasoner()
        reasoner.from_graph(working)
        reasoned = reasoner.reason()
        added = 0
        for triple in reasoned:
            subject, predicate, obj = triple
            if isinstance(subject, BNode) or isinstance(predicate, BNode) or isinstance(obj, BNode):
                continue
            if triple not in working:
                working.add(triple)
                added += 1
        for triple in apply_property_chains(working):
            if triple not in working:
                working.add(triple)
                added += 1
        if added == 0:
            break

    derived = Graph()
    bind_prefixes(derived)
    for triple in working:
        if _keep_derived(triple, base):
            derived.add(triple)

    header = (
        "# Derived kinship triples. Generated by `familykg materialize`.\n"
        "# Do not edit. Guarded siblings are written here, then reasonable\n"
        "# (OWL 2 RL) and the ontology's property chains add the rest.\n"
        "# Reflexive kinship triples are discarded."
    )
    write_turtle(derived, derived_path(data), header)
    return {
        "siblingTriples": len(siblings),
        "derivedTriples": len(derived),
        "iterations": iterations,
    }
