"""Materialized kinship on the sample family."""

from __future__ import annotations

from rdflib.namespace import RDF

from familykg.gedcom_import import extract_year
from familykg.kinship import classify, pair_sentence
from familykg.materialize import apply_property_chains
from familykg.ns import KIN, SCHEMA

from conftest import P, label


def test_extract_year():
    assert extract_year("12 Mar 1841") == 1841
    assert extract_year("ABT 1850") == 1850
    assert extract_year("Unknown") is None
    assert extract_year(None) is None


def test_siblings_are_guarded(sample_store):
    g = sample_store.graph
    assert (P["ada"], KIN.hasFullSibling, P["leonard"]) in g
    assert (P["ada"], KIN.hasFullSister, P["leonard"]) not in g
    assert (P["leonard"], KIN.hasFullSister, P["ada"]) in g
    # Half-siblings share one parent and are never full siblings.
    assert (P["ada"], KIN.hasFullSibling, P["peter"]) not in g
    assert (P["ada"], KIN.hasHalfBrother, P["peter"]) in g
    assert (P["william"], KIN.hasHalfSibling, P["thomas_jr"]) in g


def test_nobody_is_their_own_relative(sample_store):
    g = sample_store.graph
    for s, p, o in g:
        if str(p).startswith((str(KIN), str(SCHEMA))) and p not in (KIN.hasSex,):
            assert s != o, (label(g, s), p)


def test_inverses_ancestors_and_chains(sample_store):
    g = sample_store.graph
    assert (P["william"], SCHEMA.children, P["arthur"]) in g
    assert (P["robert"], KIN.hasAncestor, P["thomas_sr"]) in g
    assert (P["thomas_sr"], KIN.isAncestorOf, P["robert"]) in g
    assert (P["emily"], KIN.hasGrandfather, P["arthur"]) in g
    assert (P["arthur"], KIN.hasFirstCousin, P["mabel"]) in g
    assert (P["arthur"], KIN.hasFirstCousin, P["harold"]) in g
    # Half first cousins are not first cousins.
    assert (P["arthur"], KIN.hasFirstCousin, P["frederick"]) not in g
    assert (P["stanley"], KIN.hasGreatAuntOrUncle, P["william"]) in g
    assert (P["edith"], KIN.hasNieceOrNephew, P["peter"]) in g
    assert (P["norman"], KIN.hasParentInLaw, P["arthur"]) in g
    assert (P["arthur"], KIN.hasChildInLaw, P["norman"]) in g
    assert (P["ada"], KIN.hasSecondCousin, P["stanley"]) in g
    assert (P["stanley"], KIN.hasSecondCousin, P["ada"]) in g
    assert (P["robert"], KIN.hasSecondCousinOnceRemoved, P["stanley"]) in g
    assert (P["arthur"], SCHEMA.spouse, P["ruth"]) in g and (P["ruth"], SCHEMA.spouse, P["arthur"]) in g


def test_chains_reach_a_fixpoint(sample_store):
    assert apply_property_chains(sample_store.graph) == []


def test_types_follow_sex(sample_store):
    g = sample_store.graph
    assert (P["ada"], RDF.type, KIN.Woman) in g
    assert (P["robert"], RDF.type, KIN.Man) in g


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
