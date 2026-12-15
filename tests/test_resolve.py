"""Entity resolution against the sample family."""

from __future__ import annotations

import pytest

from familykg.rag.resolve import PersonIndex

from conftest import P


@pytest.fixture(scope="module")
def index(sample_store):
    return PersonIndex(sample_store.graph)


def _people(index, question, **kw):
    return index.resolve(question, **kw).people


def test_full_names_and_possessives(index):
    assert _people(index, "Who are Ada Quillfeather's second cousins?") == [str(P["ada"])]
    assert _people(index, "How is Robert Hazelgrove related to Brian Crumbleholme?") == [str(P["robert"]), str(P["brian"])]


def test_given_name_alone(index):
    assert _people(index, "Who were Edith's nieces?") == [str(P["edith"])]


def test_nicknames_and_name_groups(index):
    r = index.resolve("Who is Bob's mother?")
    assert r.people == [str(P["robert"])] and r.mentions[0].method == "nickname"
    assert _people(index, "Who is Fred's wife?") == [str(P["frederick"])]
    assert _people(index, "Who were Peggy Larkworthy's parents?") == [str(P["margaret"])]


def test_fuzzy_match_of_a_misspelt_name(index):
    r = index.resolve("Who is Ada Quilfeather?")
    assert r.people == [str(P["ada"])]
    assert r.mentions[0].method == "fuzzy" and 0.82 <= r.mentions[0].score < 1


def test_ambiguous_names_list_candidates_with_years(index):
    r = index.resolve("Who are Thomas Quillfeather's children?")
    assert r.people == [] and len(r.ambiguous) == 1
    years = [c.birthYear for c in r.ambiguous[0].candidates]
    assert years == [1841, 1876]


def test_birth_year_disambiguates(index):
    assert _people(index, "Who are Thomas Quillfeather (1876)'s children?") == [str(P["thomas_jr"])]
    assert _people(index, "Who are the children of Thomas Quillfeather born 1841?") == [str(P["thomas_sr"])]


def test_choice_resolves_an_ambiguous_mention(index):
    r = index.resolve("Who is Thomas?", {"Thomas": str(P["thomas_jr"])})
    assert r.people == [str(P["thomas_jr"])] and r.mentions[0].method == "chosen"


def test_surnames_are_not_ambiguous_people(index):
    r = index.resolve("Which Quillfeathers are still alive?")
    assert r.people == [] and r.surnames == ["Quillfeathers"] and not r.ambiguous


def test_no_names(index):
    assert index.resolve("Did anyone marry twice?").mentions == []
    assert index.resolve("Who was born in Australia?").mentions == []
