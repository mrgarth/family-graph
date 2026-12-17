"""Export asserted facts and round-trip them through import."""

from __future__ import annotations

from pathlib import Path

from rdflib import Graph
from rdflib.compare import isomorphic
from rdflib.namespace import RDF

from familykg.edits import PersonForm, apply_person_edit, read_person
from familykg.exporting import asserted_graph, default_export_name, export_to_path, export_turtle
from familykg.facts import RETRACTION, load_base_graph
from familykg.importing import import_text
from familykg.materialize import materialize
from familykg.ns import KIN
from familykg.paths import derived_path
from familykg.shapes import validate
from familykg.store import Store

from conftest import P


def _form(data, key, **changes) -> PersonForm:
    record = read_person(load_base_graph(data), P[key])
    record.update(changes)
    return PersonForm.from_dict(record)


def _edit_sample(data: Path) -> None:
    apply_person_edit(
        PersonForm(
            givenName="Oliver",
            familyName="Hazelgrove",
            sex="male",
            birthDate="1953",
            birthPlace="Gannet Ridge, Ontario, Canada",
            father=str(P["norman"]),
            mother=str(P["ada"]),
        ),
        data,
    )
    apply_person_edit(_form(data, "ada", birthDate="8 Jan 1923"), data)
    apply_person_edit(_form(data, "robert", father=None), data)
    materialize(data)


def test_default_export_name_uses_iso_date():
    from datetime import date

    assert default_export_name(date(2026, 12, 15)) == "family-tree-2026-12-15.ttl"


def test_export_is_asserted_facts_only(sample_data, tmp_path):
    _edit_sample(sample_data)
    text = export_turtle(sample_data)
    path = tmp_path / default_export_name()
    export_to_path(path, sample_data)
    assert path.read_text(encoding="utf-8") == text
    exported = Graph().parse(data=text, format="turtle")
    assert not set(exported.subjects(RDF.type, RETRACTION))
    assert "app:Retraction" not in text.split("@prefix", 1)[-1]
    assert isomorphic(exported, asserted_graph(sample_data))
    assert validate(exported) == []
    # Derived kinship (siblings of the new person) must not appear in the export.
    derived = Graph().parse(derived_path(sample_data), format="turtle")
    assert any(True for _ in derived.triples((None, KIN.hasFullSibling, None)))
    assert not any(True for _ in exported.triples((None, KIN.hasFullSibling, None)))


def test_export_round_trips_materialized_graph(sample_data, tmp_path):
    _edit_sample(sample_data)
    original = Store(data=sample_data).graph
    text = export_turtle(sample_data)
    empty = tmp_path / "imported"
    empty.mkdir()
    import_text(default_export_name(), text, empty, clear_edits=True)
    assert isomorphic(Store(data=empty).graph, original)
