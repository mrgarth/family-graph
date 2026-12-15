"""Materialized kinship on the sample family."""

from __future__ import annotations

from rdflib.namespace import RDF

from familykg.gedcom_import import extract_year
from familykg.kinship import classify, pair_sentence
from familykg.materialize import apply_property_chains
from familykg.ns import FHKB

from conftest import P, label


def test_extract_year():
    assert extract_year("12 Mar 1841") == 1841
    assert extract_year("ABT 1850") == 1850
    assert extract_year("Unknown") is None
    assert extract_year(None) is None


def test_siblings_are_guarded(sample_store):
    g = sample_store.graph
    assert (P["ada"], FHKB.hasSibling, P["leonard"]) in g
    assert (P["ada"], FHKB.hasSister, P["leonard"]) not in g
    assert (P["leonard"], FHKB.hasSister, P["ada"]) in g
    # Half-siblings share one parent and are never full siblings.
    assert (P["ada"], FHKB.hasSibling, P["peter"]) not in g
    assert (P["ada"], FHKB.hasHalfBrother, P["peter"]) in g
    assert (P["william"], FHKB.hasHalfSibling, P["thomas_jr"]) in g


def test_nobody_is_their_own_relative(sample_store):
    g = sample_store.graph
    for s, p, o in g:
        if str(p).startswith(str(FHKB)) and p not in (FHKB.hasSex,):
            assert s != o, (label(g, s), p)


def test_inverses_ancestors_and_chains(sample_store):
    g = sample_store.graph
    assert (P["william"], FHKB.isParentOf, P["arthur"]) in g
    assert (P["robert"], FHKB.hasAncestor, P["thomas_sr"]) in g
    assert (P["thomas_sr"], FHKB.isAncestorOf, P["robert"]) in g
    assert (P["emily"], FHKB.hasGrandfather, P["arthur"]) in g
    assert (P["arthur"], FHKB.hasFirstCousin, P["mabel"]) in g
    assert (P["arthur"], FHKB.hasFirstCousin, P["harold"]) in g
    # Half first cousins are not first cousins.
    assert (P["arthur"], FHKB.hasFirstCousin, P["frederick"]) not in g
    assert (P["stanley"], FHKB.hasGreatAuntOrUncle, P["william"]) in g
    assert (P["edith"], FHKB.hasNieceOrNephew, P["peter"]) in g
    assert (P["norman"], FHKB.hasParentInLaw, P["arthur"]) in g
    assert (P["arthur"], FHKB.hasChildInLaw, P["norman"]) in g
    assert (P["ada"], FHKB.hasSecondCousin, P["stanley"]) in g
    assert (P["stanley"], FHKB.hasSecondCousin, P["ada"]) in g
    assert (P["robert"], FHKB.hasSecondCousinOnceRemoved, P["stanley"]) in g
    assert (P["arthur"], FHKB.hasSpouse, P["ruth"]) in g and (P["ruth"], FHKB.hasSpouse, P["arthur"]) in g


def test_chains_reach_a_fixpoint(sample_store):
    assert apply_property_chains(sample_store.graph) == []


def test_types_follow_sex(sample_store):
    g = sample_store.graph
    assert (P["ada"], RDF.type, FHKB.Woman) in g
    assert (P["robert"], RDF.type, FHKB.Man) in g


def test_classifier_names_distant_and_half_links(sample_store):
    g = sample_store.graph

    def names(a, b):
        return [k.label for k in classify(g, P[a], P[b])]

    assert names("robert", "brian") == ["third cousin"]
    assert names("margaret", "robert") == ["first cousin once removed"]
    assert names("mabel", "robert") == ["first cousin twice removed"]
    assert names("joan", "ada") == ["half-second cousin"]
    assert names("emily", "susan") == ["half-first cousin"]
    assert names("florence", "arthur") == ["half-aunt"]
    assert names("arthur", "ruth") == ["spouse"]
    sentence = pair_sentence("Robert", "Brian", classify(g, P["robert"], P["brian"]))
    assert sentence == "Robert is Brian's third cousin."
