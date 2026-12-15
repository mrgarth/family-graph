"""SPARQL extension functions backed by ``familykg.kinship``.

OWL 2 RL cannot name an arbitrary relationship ("second cousin twice
removed", "half-great-aunt"): that needs counting generations to a shared
ancestor, which is not a property chain. These two functions expose the
deterministic kinship walker to SPARQL, so a generated query can use them:

    app:kinship(?a, ?b)        -> "first cousin once removed" (what ?a is to ?b;
                                  several links are joined with "; ";
                                  "" when there is no recorded link)
    app:isKin(?a, ?b, "term")  -> true when ?a is ?b's <term>, e.g. "second cousin",
                                  "great-aunt", "half-brother", "any cousin"

They read the graph the store registered with ``bind_graph``.
"""

from __future__ import annotations

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import XSD
from rdflib.plugins.sparql.operators import _CUSTOM_FUNCTIONS, register_custom_function
from rdflib.plugins.sparql.sparql import SPARQLError

from familykg.kinship import classify, index_for, parse_kin_phrase
from familykg.ns import APP

KINSHIP = APP.kinship
IS_KIN = APP.isKin

_graph: Graph | None = None


def bind_graph(graph: Graph) -> None:
    global _graph
    _graph = graph
    index_for(graph)


def _require(value) -> URIRef:
    if not isinstance(value, URIRef):
        raise SPARQLError("app:kinship and app:isKin take two person IRIs")
    return value


def kinship(left, right) -> Literal:
    if _graph is None:
        raise SPARQLError("no graph is bound for app:kinship")
    found = classify(_graph, _require(left), _require(right))
    return Literal("; ".join(item.label for item in found))


def is_kin(left, right, term) -> Literal:
    if _graph is None:
        raise SPARQLError("no graph is bound for app:isKin")
    parsed = parse_kin_phrase(str(term))
    if parsed is None:
        raise SPARQLError(f"app:isKin does not understand the kinship term {str(term)!r}")
    left_iri, right_iri = _require(left), _require(right)
    if left_iri == right_iri:
        return Literal(False, datatype=XSD.boolean)
    for item in classify(_graph, left_iri, right_iri):
        if _matches(item, parsed):
            return Literal(True, datatype=XSD.boolean)
    return Literal(False, datatype=XSD.boolean)


def _matches(item, term) -> bool:
    from familykg.kinship import _shape_matches  # one rule for both APIs

    if not _shape_matches(item, term):
        return False
    if term.half is True and not item.half:
        return False
    if term.half is False and item.half:
        return False
    if term.sex is not None and item.sex != term.sex:
        return False
    return True


def register() -> None:
    for uri, func in ((KINSHIP, kinship), (IS_KIN, is_kin)):
        if uri not in _CUSTOM_FUNCTIONS:
            register_custom_function(uri, func)


register()
