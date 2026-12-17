"""The one-off D37 migration (scripts/migrate_d37.py) and the exact-date rule."""

from __future__ import annotations

import importlib.util

import pytest
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF

from familykg.edits import _retraction_node
from familykg.facts import load_layers
from familykg.gedcom_import import exact_date, gedcom_to_graph
from familykg.ns import KIN, PERSON, SCHEMA
from familykg.paths import repo_root

ROOT = repo_root()
# xsd datatypes as plain IRIs (pytest trips over rdflib's XSD namespace object at module level).
XSD_NS = "http://www.w3.org/2001/XMLSchema#"
DATE, GYEARMONTH, GYEAR = (URIRef(XSD_NS + name) for name in ("date", "gYearMonth", "gYear"))

OLD = "https://w3id.org/family-graph/fhkb/"


def _script():
    spec = importlib.util.spec_from_file_location("migrate_d37", ROOT / "scripts" / "migrate_d37.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("12 MAR 1841", Literal("1841-03-12", datatype=DATE)),
        ("12 Mar 1841", Literal("1841-03-12", datatype=DATE)),
        ("3 nov 1910", Literal("1910-11-03", datatype=DATE)),
        ("MAR 1841", Literal("1841-03", datatype=GYEARMONTH)),
        ("1841", Literal("1841", datatype=GYEAR)),
        ("ABT 1850", None),
        ("EST 1850", None),
        ("CAL 1850", None),
        ("BEF 1850", None),
        ("AFT 1850", None),
        ("BET 1840 AND 1845", None),
        ("FROM 1840 TO 1845", None),
        ("@#DJULIAN@ 1750", None),
        ("1750/51", None),
        ("30 FEB 1850", None),
        ("June 9th, 1920", None),
        ("1920?", None),
        ("Unknown", None),
        ("", None),
    ],
)
def test_exact_date(phrase, expected):
    assert exact_date(phrase) == expected
    if expected is not None:
        assert exact_date(phrase).datatype == expected.datatype


def test_gedcom_import_writes_phrase_year_and_exact_date():
    graph, _ = gedcom_to_graph((ROOT / "sample-data" / "family.ged").read_text())
    thomas = PERSON["I402100000101"]  # born 12 Mar 1841
    mary = PERSON["I402100000103"]  # born ABT 1850
    assert graph.value(thomas, KIN.birthDatePhrase) == Literal("12 Mar 1841")
    assert graph.value(thomas, SCHEMA.birthDate) == Literal("1841-03-12", datatype=DATE)
    assert int(graph.value(mary, KIN.birthYear)) == 1850
    assert graph.value(mary, SCHEMA.birthDate) is None
    assert not any(str(term).startswith(OLD) for triple in graph for term in triple)


def test_mapping_covers_every_old_term():
    mapping = _script().MAPPING
    assert len(mapping) == 72
    assert {name for name, new in mapping.items() if new is None} == {"isSiblingOf", "isHalfSiblingOf", "isFirstCousinOf"}
    for new in mapping.values():
        if new is not None:
            assert str(new).startswith((str(KIN), str(SCHEMA)))


OLD_BASE = f"""@prefix fhkb: <{OLD}> .
@prefix person: <{PERSON}> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
person:a a fhkb:Person, fhkb:Woman ; rdfs:label "Anna Old (1841)" ; fhkb:hasSex fhkb:female ;
    fhkb:givenName "Anna" ; fhkb:birthDate "12 Mar 1841" ; fhkb:birthYear 1841 ; fhkb:hasFather person:b .
person:b a fhkb:Person, fhkb:Man ; rdfs:label "Bert Old (1810)" ; fhkb:hasSex fhkb:male ;
    fhkb:birthDate "ABT 1810" ; fhkb:birthYear 1810 ; fhkb:deathDate "1870" ; fhkb:deathYear 1870 .
person:a fhkb:hasSpouse person:b .
"""


def test_migrate_folder_maps_terms_splits_dates_and_rehashes_retractions(tmp_path):
    module = _script()
    data = tmp_path / "data"
    data.mkdir()
    (data / "base.ttl").write_text("# Old base.\n" + OLD_BASE)
    a, b = PERSON["a"], PERSON["b"]
    old_date = (a, URIRef(OLD + "birthDate"), Literal("12 Mar 1841"))
    old_spouse = (a, URIRef(OLD + "hasSpouse"), b)
    node_date, node_spouse = _retraction_node(old_date), _retraction_node(old_spouse)
    (data / "edits.ttl").write_text(
        f"""@prefix fhkb: <{OLD}> .
@prefix app: <https://w3id.org/family-graph/app/> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
<{node_date}> a app:Retraction ; rdf:subject <{a}> ; rdf:predicate fhkb:birthDate ; rdf:object "12 Mar 1841" .
<{node_spouse}> a app:Retraction ; rdf:subject <{a}> ; rdf:predicate fhkb:hasSpouse ; rdf:object <{b}> .
<{a}> fhkb:birthDate "MAR 1841" ; fhkb:familyName "Old" .
"""
    )
    assert module.main([str(data)]) == 0

    base = Graph().parse(data / "base.ttl")
    assert (data / "base.ttl").read_text().startswith("# Old base.\n")
    assert not any(str(term).startswith(OLD) for triple in base for term in triple)
    assert (a, RDF.type, SCHEMA.Person) in base and (a, RDF.type, KIN.Woman) in base
    assert (a, SCHEMA.givenName, Literal("Anna")) in base
    assert (a, KIN.birthDatePhrase, Literal("12 Mar 1841")) in base
    assert (a, SCHEMA.birthDate, Literal("1841-03-12", datatype=DATE)) in base
    assert (b, KIN.birthDatePhrase, Literal("ABT 1810")) in base
    assert base.value(b, SCHEMA.birthDate) is None
    assert (b, SCHEMA.deathDate, Literal("1870", datatype=GYEAR)) in base
    assert (a, SCHEMA.spouse, b) in base

    layers = load_layers(data)
    retracted = {
        (a, KIN.birthDatePhrase, Literal("12 Mar 1841")),
        (a, SCHEMA.birthDate, Literal("1841-03-12", datatype=DATE)),
        (a, SCHEMA.spouse, b),
    }
    assert set(layers.retractions) == retracted
    for triple, node in layers.retractions.items():
        assert node == _retraction_node(triple)
    assert (a, SCHEMA.birthDate, Literal("1841-03", datatype=GYEARMONTH)) in layers.additions
    assert (a, SCHEMA.familyName, Literal("Old")) in layers.additions
    effective = layers.effective()
    assert effective.value(a, KIN.birthDatePhrase) == Literal("MAR 1841")
    assert (a, SCHEMA.spouse, b) not in effective

    derived = Graph().parse(data / "derived.ttl")
    assert (a, SCHEMA.parent, b) in derived and (b, SCHEMA.children, a) in derived
    assert (a, KIN.hasAncestor, b) in derived

    # Running it again changes nothing.
    before = {name: (data / name).read_text() for name in ("base.ttl", "edits.ttl")}
    assert module.main([str(data)]) == 0
    assert {name: (data / name).read_text() for name in before} == before


def test_migrate_keeps_a_retraction_whose_object_is_a_blank_node(tmp_path):
    module = _script()
    data = tmp_path / "data"
    data.mkdir()
    (data / "base.ttl").write_text(OLD_BASE)
    (data / "edits.ttl").write_text(
        f"""@prefix fhkb: <{OLD}> .
@prefix app: <https://w3id.org/family-graph/app/> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
<https://w3id.org/family-graph/edit/retraction-note> a app:Retraction ;
    rdf:subject <{PERSON["a"]}> ; rdf:predicate fhkb:assertedFrom ;
    rdf:object [ rdfs:comment "a note" ; fhkb:birthDate "1841" ] .
"""
    )
    assert module.main([str(data)]) == 0
    edits = Graph().parse(data / "edits.ttl")
    node = URIRef("https://w3id.org/family-graph/edit/retraction-note")
    assert (node, RDF.type, URIRef("https://w3id.org/family-graph/app/Retraction")) in edits
    assert edits.value(node, RDF.predicate) == KIN.assertedFrom
    note = edits.value(node, RDF.object)
    assert note is not None and not isinstance(note, URIRef)
    assert str(edits.value(note, URIRef("http://www.w3.org/2000/01/rdf-schema#comment"))) == "a note"
    assert edits.value(note, KIN.birthDatePhrase) == Literal("1841")
    assert edits.value(note, SCHEMA.birthDate) == Literal("1841", datatype=GYEAR)
    assert not any(str(term).startswith(OLD) for triple in edits for term in triple)
    # A second run keeps it (the node IRI is not a hash of a blank node).
    text = (data / "edits.ttl").read_text()
    assert module.main([str(data)]) == 0
    assert (data / "edits.ttl").read_text() == text


def test_migrate_refuses_unknown_and_dropped_terms(tmp_path):
    module = _script()
    path = tmp_path / "x.ttl"
    path.write_text(f'@prefix fhkb: <{OLD}> .\n<urn:a> fhkb:hasNemesis <urn:b> .\n')
    assert module.main([str(path)]) == 1
    path.write_text(f'@prefix fhkb: <{OLD}> .\n<urn:a> fhkb:isSiblingOf <urn:b> .\n')
    assert module.main([str(path)]) == 1
    assert "fhkb" in path.read_text()


def test_old_namespace_turtle_is_refused_on_import():
    """No import support for fhkb: (D37): a file with no schema:Person is refused."""
    from familykg.importing import ImportRefused, parse_import

    with pytest.raises(ImportRefused, match="schema:Person"):
        parse_import("old.ttl", OLD_BASE)
