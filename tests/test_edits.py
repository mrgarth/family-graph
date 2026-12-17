"""Hand edits: additions plus retractions, validated, surviving re-import."""

from __future__ import annotations

import pytest
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF, RDFS

from familykg.edits import EditError, PersonForm, apply_person_edit, delete_person, read_person
from familykg.facts import RETRACTION, load_base_graph, load_layers
from familykg.importing import load_sample
from familykg.materialize import materialize
from familykg.ns import KIN, SCHEMA
from familykg.paths import base_path, edits_path
from familykg.store import Store

from conftest import P

# xsd datatypes as plain IRIs (pytest trips over rdflib's XSD namespace object at module level).
XSD_NS = "http://www.w3.org/2001/XMLSchema#"
DATE, GYEARMONTH, GYEAR = (URIRef(XSD_NS + name) for name in ("date", "gYearMonth", "gYear"))


def _form(data, key, **changes) -> PersonForm:
    record = read_person(load_base_graph(data), P[key])
    record.update(changes)
    return PersonForm.from_dict(record)


def test_read_person(sample_data):
    record = read_person(load_base_graph(sample_data), P["arthur"])
    assert record["givenName"] == "Arthur" and record["sex"] == "male"
    assert record["father"] == str(P["william"]) and record["mother"] == str(P["agnes"])
    assert set(record["spouses"]) == {str(P["winifred"]), str(P["ruth"])}


def test_change_a_place_writes_a_patch_and_leaves_base_alone(sample_data):
    base_before = base_path(sample_data).read_bytes()
    apply_person_edit(_form(sample_data, "ada", birthPlace="Ottawa, Ontario, Canada"), sample_data)
    assert base_path(sample_data).read_bytes() == base_before
    layers = load_layers(sample_data)
    assert (P["ada"], SCHEMA.birthPlace, Literal("Ottawa, Ontario, Canada")) in layers.additions
    assert (P["ada"], SCHEMA.birthPlace, Literal("Fernhollow, Ontario, Canada")) in layers.retractions
    edits = Graph().parse(edits_path(sample_data))
    assert len(set(edits.subjects(RDF.type, RETRACTION))) == 1
    assert load_base_graph(sample_data).value(P["ada"], SCHEMA.birthPlace) == Literal("Ottawa, Ontario, Canada")
    # Changing it back removes the patch instead of stacking another.
    apply_person_edit(_form(sample_data, "ada", birthPlace="Fernhollow, Ontario, Canada"), sample_data)
    layers = load_layers(sample_data)
    assert len(layers.additions) == 0 and layers.retractions == {}


def test_birth_date_updates_year_and_label_stays(sample_data):
    apply_person_edit(_form(sample_data, "ada", birthDate="8 Jan 1923"), sample_data)
    graph = load_base_graph(sample_data)
    assert int(graph.value(P["ada"], KIN.birthYear)) == 1923
    assert len(list(graph.objects(P["ada"], KIN.birthYear))) == 1


def test_birth_date_writes_phrase_year_and_exact_date(sample_data):
    """D37: the phrase always, the schema.org date only when the phrase is exact."""
    apply_person_edit(_form(sample_data, "ada", birthDate="8 Jan 1923"), sample_data)
    graph = load_base_graph(sample_data)
    assert graph.value(P["ada"], KIN.birthDatePhrase) == Literal("8 Jan 1923")
    assert graph.value(P["ada"], SCHEMA.birthDate) == Literal("1923-01-08", datatype=DATE)
    apply_person_edit(_form(sample_data, "ada", birthDate="ABT 1922"), sample_data)
    graph = load_base_graph(sample_data)
    assert graph.value(P["ada"], KIN.birthDatePhrase) == Literal("ABT 1922")
    assert int(graph.value(P["ada"], KIN.birthYear)) == 1922
    assert graph.value(P["ada"], SCHEMA.birthDate) is None
    # The base exact date ("7 Jan 1922") is retracted along with its phrase.
    layers = load_layers(sample_data)
    assert (P["ada"], SCHEMA.birthDate, Literal("1922-01-07", datatype=DATE)) in layers.retractions
    assert read_person(graph, P["ada"])["birthDate"] == "ABT 1922"


def test_edits_survive_reimport(sample_data):
    apply_person_edit(_form(sample_data, "ada", deathPlace="Wexmoor, Northshire, England"), sample_data)
    load_sample(sample_data)
    assert load_base_graph(sample_data).value(P["ada"], SCHEMA.deathPlace) == Literal("Wexmoor, Northshire, England")


def test_new_person_gets_kinship_after_materialize(sample_data):
    form = PersonForm(givenName="Oliver", familyName="Hazelgrove", sex="male", birthDate="1953",
                      birthPlace="Gannet Ridge, Ontario, Canada", father=str(P["norman"]), mother=str(P["ada"]))
    saved = apply_person_edit(form, sample_data)
    materialize(sample_data)
    graph = Store(data=sample_data).graph
    assert str(graph.value(saved.person, SCHEMA.givenName)) == "Oliver"
    assert (saved.person, KIN.hasFullSibling, P["robert"]) in graph
    assert (saved.person, KIN.hasThirdCousin, P["brian"]) in graph
    assert graph.value(saved.person, RDFS.label) == Literal("Oliver Hazelgrove (1953)")


def test_spouse_add_and_remove(sample_data):
    apply_person_edit(_form(sample_data, "florence", spouses=[str(P["harold"])]), sample_data)
    graph = load_base_graph(sample_data)
    assert (P["florence"], SCHEMA.spouse, P["harold"]) in graph
    assert any((m, KIN.hasPartner, P["harold"]) in graph for m in graph.subjects(KIN.hasPartner, P["florence"]))
    # Remove one of Arthur's two marriages, recorded in the imported base.
    apply_person_edit(_form(sample_data, "arthur", spouses=[str(P["ruth"])]), sample_data)
    graph = load_base_graph(sample_data)
    assert (P["arthur"], SCHEMA.spouse, P["winifred"]) not in graph
    assert not any((m, KIN.hasPartner, P["winifred"]) in graph for m in graph.subjects(KIN.hasPartner, P["arthur"]))
    assert (P["arthur"], SCHEMA.spouse, P["ruth"]) in graph


def test_invalid_edits_are_refused_and_nothing_is_written(sample_data):
    with pytest.raises(EditError) as caught:
        apply_person_edit(_form(sample_data, "ada", father=str(P["robert"])), sample_data)
    texts = [v.text for v in caught.value.violations]
    assert any("own ancestor" in t for t in texts) and any("born in the same year or later" in t for t in texts)
    assert not edits_path(sample_data).exists()
    with pytest.raises(EditError):
        apply_person_edit(_form(sample_data, "ada", mother=str(P["norman"])), sample_data)
    with pytest.raises(EditError, match="needs a name"):
        apply_person_edit(PersonForm(), sample_data)
    with pytest.raises(EditError, match="not a person"):
        apply_person_edit(_form(sample_data, "ada", father="https://example.org/nobody"), sample_data)


def test_delete_person(sample_data):
    delete_person(str(P["emily"]), sample_data)
    graph = load_base_graph(sample_data)
    assert (P["emily"], RDF.type, SCHEMA.Person) not in graph
    assert not list(graph.triples((None, None, P["emily"])))
