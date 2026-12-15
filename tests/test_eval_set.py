"""The evaluation set: size, expectations checked by oracle queries, scoring.

The live run is marked ``llm`` and is skipped when no API key is configured.
"""

from __future__ import annotations

import re

import pytest

from familykg.evaluation import load_questions, score
from familykg.rag.pipeline import answer_question


def test_at_least_thirty_varied_questions():
    questions = load_questions()
    assert len(questions) >= 30
    assert len({q["id"] for q in questions}) == len(questions)
    assert len({q["question"] for q in questions}) == len(questions)


@pytest.mark.parametrize("item", [q for q in load_questions() if "oracle" in q], ids=lambda q: q["id"])
def test_expected_answers_match_the_graph(item, sample_store):
    rows = sample_store.query(item["oracle"])["rows"]
    got = {re.sub(r"\s*\(\d{4}\)$", "", row["label"]["label"]) for row in rows}
    assert got == set(item["expect"]["all"])


def test_score():
    assert score("They are Ada Quillfeather and Leonard.", {"all": ["ada quillfeather", "Leonard"]}) == (True, [])
    assert score("Joan is Ada's half-second cousin.", {"all": ["half second cousin"]})[0]
    assert score("Yes, she was.", {"yes": True})[0]
    assert not score("No.", {"yes": True})[0]
    assert score("He had four children.", {"any": ["4", "four"]})[0]
    assert not score("He had 14 children.", {"any": ["4", "four"]})[0]


@pytest.mark.llm
@pytest.mark.parametrize("item", load_questions()[:5], ids=lambda q: q["id"])
def test_live_answers(item, sample_store, tmp_path):
    trace = answer_question(sample_store.graph, item["question"], data=tmp_path)
    ok, missing = score(trace.get("answer"), item["expect"])
    assert ok, (missing, trace.get("answer"), trace.get("attempts"))


def test_score_ignores_plurals():
    assert score("They are first cousins once removed.", {"all": ["first cousin once removed"]})[0]
    assert score("Stanley Crumbleholme (1918)", {"all": ["Stanley Crumbleholme"]})[0]
