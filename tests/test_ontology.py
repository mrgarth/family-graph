"""Vocabulary, taxonomy, and the person and marriage profile."""

import re

from rdflib import Graph, URIRef
from rdflib.namespace import RDFS, SKOS

from familykg.ns import KIN, SCHEMA
from familykg.paths import alignment_path, ontology_path, ontology_paths, shapes_path, vocabulary_path
from familykg.vocab import load_vocabulary

VOCAB = "https://w3id.org/family-graph/vocab/"


def test_father_is_a_parent_and_cousin_is_not_a_sibling():
    graph = Graph()
    graph.parse(vocabulary_path(), format="turtle")
    father = URIRef(VOCAB + "father")
    parent = URIRef(VOCAB + "parent")
    ancestor = URIRef(VOCAB + "ancestor")
    brother = URIRef(VOCAB + "brother")
    sibling = URIRef(VOCAB + "sibling")
    cousin = URIRef(VOCAB + "cousin")
    assert (father, SKOS.broader, parent) in graph
    assert (parent, SKOS.broader, ancestor) in graph
    assert (brother, SKOS.broader, sibling) in graph
    assert (cousin, SKOS.broader, sibling) not in graph
    assert (parent, SKOS.narrower, father) in graph


def test_concepts_route_through_app_properties():
    vocab = load_vocabulary()
    descendant = vocab.by_label("descended from")
    assert descendant is not None
    assert descendant.pref == "descendant"
    assert descendant.walk_direction == "down"
    assert descendant.walk_depth == "all"
    assert descendant.traversal == ("kin:isAncestorOf",)
    tree = vocab.by_label("family tree")
    assert tree is not None
    assert tree.walk_direction == "both"
    assert tree.walk_depth == "all"
    assert tree.traversal == ("schema:parent",)
    assert vocab.by_label("dad").pref == "father"
    assert vocab.by_label("great-grandparents").pref == "great grandparent"
    assert vocab.by_label("the cousins").pref == "cousin"
    everyone = vocab.by_label("all people")
    assert everyone is not None
    assert everyone.pref == "everyone"
    assert everyone.walk_direction == "roster"
    birth = vocab.by_label("born")
    assert (birth.record, birth.year_property, birth.place_property, birth.date_property) == (
        "birth",
        "kin:birthYear",
        "schema:birthPlace",
        "kin:birthDatePhrase",
    )
    family = vocab.by_label("family")
    assert set(family.traversal) == {"kin:hasFather", "kin:hasMother", "kin:hasFullSibling", "schema:spouse", "schema:children"}
    descendant_note = vocab.by_label("descendant")
    assert descendant_note is not None
    assert "every one of them as an ancestor" in descendant_note.scope


def test_no_scope_note_carries_a_directive():
    """Routing is graph data. Scope notes are prose and nothing parses them."""
    graph = Graph()
    graph.parse(vocabulary_path(), format="turtle")
    notes = [str(note) for note in graph.objects(None, SKOS.scopeNote)]
    assert notes
    for note in notes:
        assert not re.search(r"\b(?:Walk|Depth|Along|Record):", note), note


def test_every_routed_property_is_declared_in_the_ontology():
    ontology = Graph()
    for path in ontology_paths():
        ontology.parse(path, format="turtle")
    namespaces = {"kin": KIN, "schema": SCHEMA}
    for concept in load_vocabulary().concepts:
        named = [
            *concept.traversal,
            *concept.name_properties,
            *(p for p in (concept.year_property, concept.place_property, concept.date_property, concept.surname_property) if p),
        ]
        for name in named:
            prefix, local = name.split(":", 1)
            assert (namespaces[prefix][local], RDFS.label, None) in ontology, f"{name} is not declared with a label"


def test_routing_values_are_valid_and_complete():
    vocab = load_vocabulary()
    routable = [concept for concept in vocab.concepts if concept.routable]
    assert len(routable) >= 20
    for concept in routable:
        if concept.walk_direction in {"up", "down", "sibling", "spouse", "none"}:
            assert concept.traversal, concept.pref
            assert concept.walk_depth in {"one", "all"}, concept.pref
        if concept.walk_direction in {"roster", "pair"}:
            assert concept.walk_depth is None, concept.pref
    assert load_vocabulary().stop_words >= {"show", "who", "the"}


def test_the_vocabulary_refuses_a_direction_it_cannot_route(tmp_path):
    import shutil

    import pytest

    from familykg.vocab import VocabularyError

    (tmp_path / "ontology").mkdir()
    text = vocabulary_path().read_text().replace('app:walkDirection "roster"', 'app:walkDirection "sideways"')
    (tmp_path / "ontology" / "vocabulary.ttl").write_text(text)
    for path in ontology_paths():
        shutil.copy(path, tmp_path / "ontology" / path.name)
    with pytest.raises(VocabularyError, match="sideways"):
        load_vocabulary(tmp_path)


def test_alignment_maps_and_axioms_hold():
    from rdflib.namespace import OWL, RDF

    from familykg.paths import profile_path

    align = Graph()
    align.parse(alignment_path(), format="turtle")
    assert (KIN.birthDatePhrase, SKOS.closeMatch, SCHEMA.birthDate) in align
    assert (SCHEMA.givenName, SKOS.closeMatch, URIRef("http://xmlns.com/foaf/0.1/givenName")) in align
    assert (SCHEMA.children, OWL.inverseOf, SCHEMA.parent) in align
    assert (SCHEMA.spouse, RDF.type, OWL.SymmetricProperty) in align
    assert (SCHEMA.parent, RDFS.subPropertyOf, KIN.hasAncestor) in align
    assert (KIN.hasFather, RDFS.subPropertyOf, SCHEMA.parent) in align
    assert (KIN.hasFullSibling, RDFS.subPropertyOf, SCHEMA.sibling) in align
    assert (KIN.hasHalfSibling, RDFS.subPropertyOf, SCHEMA.sibling) in align
    assert (KIN.Man, RDFS.subClassOf, SCHEMA.Person) in align
    # No identity mappings: a term the data uses is not closeMatch to itself.
    assert not any(s == o for s, o in align.subject_objects(SKOS.closeMatch))
    profile = Graph()
    profile.parse(profile_path(), format="turtle")
    assert (KIN.assertedFrom, URIRef("http://www.w3.org/2000/01/rdf-schema#seeAlso"), URIRef("http://www.w3.org/ns/prov#wasDerivedFrom")) in profile
    assert not any(profile.subject_objects(SKOS.closeMatch))


def test_own_terms_and_schema_terms_live_in_their_own_files():
    """kin.ttl states nothing about schema.org terms; align.ttl declares no kin: term."""
    from rdflib.namespace import OWL, RDF

    kin = Graph()
    kin.parse(ontology_path(), format="turtle")
    assert not any(str(s).startswith(str(SCHEMA)) for s in kin.subjects())
    align = Graph()
    align.parse(alignment_path(), format="turtle")
    for kind in (OWL.Class, OWL.ObjectProperty, OWL.DatatypeProperty):
        assert not any(str(s).startswith(str(KIN)) for s in align.subjects(RDF.type, kind))


def test_shapes_cover_every_base_property():
    shapes = Graph()
    shapes.parse(shapes_path(), format="turtle")
    paths = set(shapes.objects(None, URIRef("http://www.w3.org/ns/shacl#path")))
    for term in (KIN.hasFather, KIN.hasMother, SCHEMA.spouse, KIN.hasSex, KIN.birthYear, KIN.deathYear, SCHEMA.birthPlace,
                 KIN.hasPartner, KIN.birthDatePhrase, SCHEMA.birthDate, KIN.deathDatePhrase, SCHEMA.deathDate):
        assert term in paths, term


def test_every_object_property_has_a_label():
    from rdflib.namespace import OWL, RDF

    ontology = Graph()
    for path in ontology_paths():
        ontology.parse(path, format="turtle")
    for prop in ontology.subjects(RDF.type, OWL.ObjectProperty):
        assert (prop, RDFS.label, None) in ontology, prop
