"""SHACL shapes, Turtle and GEDCOM import, backups, and load sample."""

from __future__ import annotations

import pytest
from rdflib import Graph

from familykg.importing import ImportRefused, import_text, load_sample, parse_import
from familykg.paths import backups_dir, base_path, derived_path, edits_path, sample_gedcom_path, sample_turtle_path
from familykg.shapes import validate

HEAD = """@prefix schema: <https://schema.org/> .
@prefix kin: <https://w3id.org/family-graph/kin/> .
@prefix person: <https://w3id.org/family-graph/id/> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
"""
OK = HEAD + """
person:a a schema:Person ; rdfs:label "Anna Testcase (1900)" ; kin:hasSex kin:female ; kin:birthYear 1900 .
person:b a schema:Person ; rdfs:label "Bert Testcase (1870)" ; kin:hasSex kin:male ; kin:birthYear 1870 .
person:a kin:hasFather person:b .
"""


def _violations(text: str) -> list[str]:
    with pytest.raises(ImportRefused) as caught:
        parse_import("bad.ttl", text)
    return [v.text for v in caught.value.violations] or [str(caught.value)]


def test_valid_turtle_passes():
    kind, graph, warnings = parse_import("ok.ttl", OK)
    assert kind == "turtle" and warnings == [] and len(graph) == 9


def test_two_fathers_is_refused_with_a_readable_message():
    text = OK + 'person:c a schema:Person ; rdfs:label "Carl Testcase (1871)" ; kin:hasSex kin:male .\nperson:a kin:hasFather person:c .\n'
    found = _violations(text)
    assert any(v.startswith("Anna Testcase (1900): may have at most one father") for v in found), found


def test_own_ancestor_female_father_and_dates_are_refused():
    text = HEAD + """
person:a a schema:Person ; rdfs:label "Anna" ; kin:hasFather person:b ; kin:birthYear 1900 ; kin:deathYear 1890 .
person:b a schema:Person ; rdfs:label "Beth" ; kin:hasSex kin:female ; kin:hasMother person:a ; kin:birthYear 1950 .
"""
    found = " | ".join(_violations(text))
    assert "cannot be their own ancestor" in found
    assert "has a father recorded as female: Beth" in found
    assert "has a parent born in the same year or later: Beth" in found
    assert "death year before the birth year" in found


def test_missing_parent_and_bad_types_are_refused():
    text = HEAD + 'person:a a schema:Person ; rdfs:label "Anna" ; kin:hasFather person:ghost ; kin:birthYear "1900" .\n'
    found = " | ".join(_violations(text))
    assert "the father must be a schema:Person" in found
    assert "birth year, as an xsd:integer" in found


def test_unparseable_and_empty_files_are_refused():
    assert "not valid Turtle" in _violations("this is { not turtle")[0]
    assert "no schema:Person" in _violations(HEAD + "person:a rdfs:label \"x\" .")[0]
    with pytest.raises(ImportRefused, match="HEAD"):
        parse_import("x.ged", "1 NAME nobody\n")


def test_import_replaces_after_a_backup_and_keeps_edits(sample_data):
    edits_path(sample_data).write_text(HEAD + 'person:extra a schema:Person ; rdfs:label "Kept Edit" .\n')
    result = import_text("small.ttl", OK, sample_data)
    assert result.people == 2 and result.format == "turtle"
    assert any("base-" in b for b in result.backups)
    assert list(backups_dir(sample_data).glob("base-*.ttl"))
    assert "Anna Testcase" in base_path(sample_data).read_text()
    assert "Kept Edit" in edits_path(sample_data).read_text()
    assert derived_path(sample_data).exists()
    assert (sample_data / "last-import.ttl").read_text() == OK


def test_refused_import_changes_nothing(sample_data):
    before = base_path(sample_data).read_bytes()
    with pytest.raises(ImportRefused):
        import_text("bad.ttl", OK + "person:a kin:hasFather person:a .\n", sample_data)
    assert base_path(sample_data).read_bytes() == before


def test_gedcom_import_and_clear_edits(tmp_path):
    data = tmp_path / "d"
    edits_path(data).parent.mkdir(parents=True)
    edits_path(data).write_text(HEAD)
    result = import_text("family.ged", sample_gedcom_path().read_text(), data, clear_edits=True)
    assert (result.format, result.people, result.marriages) == ("gedcom", 40, 16)
    assert result.warnings == []
    assert not edits_path(data).exists()
    assert Graph().parse(base_path(data)).isomorphic(Graph().parse(sample_turtle_path()))


def test_load_sample_into_an_empty_folder(tmp_path):
    result = load_sample(tmp_path / "fresh")
    assert result.people == 40 and result.derived > 500


def test_shapes_report_no_problems_on_valid_data():
    assert validate(Graph().parse(data=OK, format="turtle")) == []


def test_an_exact_date_needs_its_recorded_phrase():
    text = OK + 'person:a schema:birthDate "1900"^^xsd:gYear .\nperson:b schema:deathDate "1930-02-01"^^xsd:date .\n'
    found = " ".join(_violations(text))
    assert "no recorded birth date (kin:birthDatePhrase)" in found
    assert "no recorded death date (kin:deathDatePhrase)" in found
    fixed = text + 'person:a kin:birthDatePhrase "1900" .\nperson:b kin:deathDatePhrase "1 Feb 1930" .\n'
    assert parse_import("ok.ttl", fixed)[2] == []
