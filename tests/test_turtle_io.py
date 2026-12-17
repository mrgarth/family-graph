"""The grouped Turtle writer keeps every triple, blank nodes included."""

from __future__ import annotations

from rdflib import Graph
from rdflib.compare import isomorphic

from familykg.facts import load_layers
from familykg.paths import edits_path
from familykg.turtle_io import turtle_text

NOTE = """@prefix kin: <https://w3id.org/family-graph/kin/> .
@prefix person: <https://w3id.org/family-graph/id/> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix ex: <http://example.org/> .

person:a kin:assertedFrom "letter" ;
    ex:note [ rdfs:comment "Found in a letter" ; ex:source [ ex:page 3 ] ] ;
    ex:tags ( "one" "two" ) .
person:b ex:sharedNote _:shared .
person:c ex:sharedNote _:shared .
_:shared rdfs:comment "Shared" .
[] rdfs:comment "Free-standing note" .
_:x ex:next _:y . _:y ex:next _:x .
"""


def test_blank_node_note_round_trips():
    graph = Graph().parse(data=NOTE, format="turtle")
    text = turtle_text(graph)
    again = Graph().parse(data=text, format="turtle")
    assert len(again) == len(graph)
    assert isomorphic(again, graph)
    # Deterministic: a fresh parse (new blank-node ids) writes the same text.
    assert turtle_text(Graph().parse(data=NOTE, format="turtle")) == text
    assert turtle_text(again) == text


def test_a_blank_node_note_in_edits_survives_a_save(sample_data):
    from familykg.edits import write_edits

    path = edits_path(sample_data)
    path.write_text(NOTE)
    before = Graph().parse(path)
    write_edits(load_layers(sample_data), sample_data)
    assert isomorphic(Graph().parse(path), before)
