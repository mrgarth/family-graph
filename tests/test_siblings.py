"""The sibling rule against a brute-force reference on a small graph."""

from __future__ import annotations

from collections import defaultdict

from rdflib import Graph, URIRef
from rdflib.namespace import RDF

from familykg.materialize import _sex, guarded_siblings, siblings_from_rule
from familykg.ns import KIN, PERSON, SCHEMA


def _person(graph: Graph, key: str) -> URIRef:
    iri = PERSON[key]
    graph.add((iri, RDF.type, SCHEMA.Person))
    return iri


def _brute_force(abox: Graph) -> Graph:
    """Old O(n^2) sibling pass: every pair of people who have a parent."""
    fathers: dict[URIRef, set[URIRef]] = defaultdict(set)
    mothers: dict[URIRef, set[URIRef]] = defaultdict(set)
    for child, _, parent in abox.triples((None, KIN.hasFather, None)):
        if isinstance(child, URIRef) and isinstance(parent, URIRef):
            fathers[child].add(parent)
    for child, _, parent in abox.triples((None, KIN.hasMother, None)):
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
                derived.add((left, KIN.hasFullSibling, right))
                if sex == "male":
                    derived.add((left, KIN.hasFullBrother, right))
                elif sex == "female":
                    derived.add((left, KIN.hasFullSister, right))
            else:
                derived.add((left, KIN.hasHalfSibling, right))
                if sex == "male":
                    derived.add((left, KIN.hasHalfBrother, right))
                elif sex == "female":
                    derived.add((left, KIN.hasHalfSister, right))
    return derived


def _family() -> Graph:
    """Full siblings, half siblings, one recorded parent, and no recorded sex."""
    graph = Graph()
    dad = _person(graph, "dad")
    mum = _person(graph, "mum")
    other_mum = _person(graph, "other-mum")
    ada = _person(graph, "ada")
    ben = _person(graph, "ben")
    cara = _person(graph, "cara")
    dan = _person(graph, "dan")
    eve = _person(graph, "eve")
    _person(graph, "loner")

    graph.add((ada, KIN.hasFather, dad))
    graph.add((ada, KIN.hasMother, mum))
    graph.add((ada, KIN.hasSex, KIN.female))
    graph.add((ada, RDF.type, KIN.Woman))

    graph.add((ben, KIN.hasFather, dad))
    graph.add((ben, KIN.hasMother, mum))
    graph.add((ben, KIN.hasSex, KIN.male))
    graph.add((ben, RDF.type, KIN.Man))

    # No sex recorded: siblings still get hasFullSibling / hasHalfSibling.
    graph.add((cara, KIN.hasFather, dad))
    graph.add((cara, KIN.hasMother, mum))

    # One recorded parent: half sibling of the full-sibling group through dad.
    graph.add((dan, KIN.hasFather, dad))
    graph.add((dan, KIN.hasSex, KIN.male))

    graph.add((eve, KIN.hasMother, other_mum))
    graph.add((eve, KIN.hasSex, KIN.female))
    return graph


def test_sibling_rule_matches_brute_force_on_a_small_family():
    abox = _family()
    expected = set(_brute_force(abox))
    from_file = set(siblings_from_rule(abox))
    from_index = set(guarded_siblings(abox))
    assert from_file == expected
    assert from_index == expected

    ada, ben, cara, dan, eve = (PERSON[k] for k in ("ada", "ben", "cara", "dan", "eve"))
    assert (ada, KIN.hasFullSibling, ben) in expected
    assert (ada, KIN.hasFullBrother, ben) in expected
    assert (ben, KIN.hasFullSister, ada) in expected
    assert (ada, KIN.hasFullSibling, cara) in expected
    assert (ada, KIN.hasFullSister, cara) not in expected
    assert (ada, KIN.hasFullBrother, cara) not in expected
    assert (ada, KIN.hasHalfSibling, dan) in expected
    assert (ada, KIN.hasHalfBrother, dan) in expected
    assert (dan, KIN.hasHalfSister, ada) in expected
    assert (dan, KIN.hasHalfSibling, cara) in expected
    assert (dan, KIN.hasHalfBrother, cara) not in expected
    assert (eve, KIN.hasHalfSibling, ada) not in expected
    assert (ada, KIN.hasFullSibling, ada) not in expected
    assert (PERSON["loner"], KIN.hasFullSibling, ada) not in expected
