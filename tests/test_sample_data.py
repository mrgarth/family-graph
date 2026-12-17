"""The fictional sample family: shape, conformance, and GEDCOM = Turtle."""

from __future__ import annotations

from rdflib import Graph
from rdflib.compare import graph_diff, isomorphic, to_isomorphic
from rdflib.namespace import RDF

from familykg.gedcom_import import gedcom_to_graph
from familykg.ns import KIN, SCHEMA
from familykg.paths import sample_gedcom_path, sample_turtle_path
from familykg.shapes import validate

from conftest import P


def _turtle() -> Graph:
    return Graph().parse(sample_turtle_path(), format="turtle")


def test_gedcom_import_yields_the_same_graph_as_the_turtle():
    imported, stats = gedcom_to_graph(sample_gedcom_path().read_text(encoding="utf-8"))
    turtle = _turtle()
    if not isomorphic(imported, turtle):
        _, only_ged, only_ttl = graph_diff(to_isomorphic(imported), to_isomorphic(turtle))
        raise AssertionError(f"only in GEDCOM: {sorted(only_ged)[:5]}; only in Turtle: {sorted(only_ttl)[:5]}")
    assert stats == {"people": 40, "marriages": 16, "triples": len(turtle)}


def test_gedcom_looks_like_an_ancestry_export():
    text = sample_gedcom_path().read_text(encoding="utf-8")
    assert text.startswith("0 HEAD\n1 CHAR UTF-8\n1 SOUR Ancestry.com Family Trees")
    assert "2 VERS 5.5.1" in text and "2 FORM LINEAGE-LINKED" in text
    assert text.rstrip().endswith("0 TRLR")


def test_turtle_conforms_to_the_shapes():
    assert validate(_turtle()) == []


def test_size_and_shape(sample_store):
    graph = sample_store.graph
    people = set(graph.subjects(RDF.type, SCHEMA.Person))
    assert 35 <= len(people) <= 45
    # Five generations from Thomas (1841) to his great-great-grandchildren.
    assert (P["thomas_sr"], KIN.isAncestorOf, P["robert"]) in graph
    assert (P["robert"], KIN.hasGreatGrandparent, P["william"]) in graph
    marriages = {}
    for marriage, _, person in graph.triples((None, KIN.hasPartner, None)):
        marriages.setdefault(person, set()).add(marriage)
    assert {p for p, m in marriages.items() if len(m) > 1} == {P["thomas_sr"], P["arthur"]}
    assert (P["peter"], KIN.hasHalfSibling, P["ada"]) in graph
    assert (P["ada"], KIN.hasSecondCousin, P["stanley"]) in graph
    assert (P["robert"], KIN.hasFirstCousinOnceRemoved, P["margaret"]) in graph
    assert (P["robert"], KIN.hasThirdCousin, P["brian"]) in graph
    for person in people:
        assert graph.value(person, KIN.birthYear) is not None
        assert graph.value(person, SCHEMA.birthPlace) is not None


def test_surnames_are_invented():
    graph = _turtle()
    surnames = {str(o) for o in graph.objects(None, SCHEMA.familyName)}
    assert surnames == {
        "Quillfeather", "Brackenridge", "Ottercombe", "Marchbank", "Thistlewood", "Pennywhistle",
        "Hollowmere", "Gorsewick", "Ashcombe", "Tamberlane", "Larkworthy", "Crumbleholme",
        "Wrenfield", "Hazelgrove", "Pumphrey", "Bramblecote", "Fernsby",
    }
