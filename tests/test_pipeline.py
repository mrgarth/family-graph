"""The GraphRAG loop with a scripted model: retries, fallback, clarification, log."""

from __future__ import annotations

import json

import pytest

from familykg.paths import ask_log_path
from familykg.rag.pipeline import extract_sparql, few_shot_examples, results_text, sparql_system_prompt
from familykg.rag import pipeline
from familykg.store import Store

from conftest import P


class Script:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, system, messages):
        self.calls.append((system, messages))
        return self.replies.pop(0)


GOOD = f"""```sparql
PREFIX schema: <https://schema.org/>
PREFIX kin: <https://w3id.org/family-graph/kin/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?x ?xLabel WHERE {{ VALUES ?p {{ <{P['ada']}> }} ?p kin:hasSecondCousin ?x . ?x rdfs:label ?xLabel }}
```
Why: second cousins are materialized."""


@pytest.fixture()
def store(sample_data):
    return Store(data=sample_data)


def ask(store, question, script, **kw):
    return pipeline.answer_question(store.graph, question, chat_fn=script, data=store.data, **kw)


def test_prompt_is_grounded_in_the_ontology():
    prompt = sparql_system_prompt()
    for needle in ("kin:hasSecondCousin", "chain schema:parent ∘ kin:hasFirstCousin ∘ schema:children",
                   "inverseOf kin:isFatherOf", "range kin:Man", "app:isKin", "cousin (also:", "HAVING"):
        assert needle in prompt, needle
    assert few_shot_examples().count("```sparql") == 8


def test_first_query_answers(store):
    script = Script(GOOD, "Ada's second cousin is Stanley Crumbleholme (1918).")
    trace = ask(store, "Who are Ada Quillfeather's second cousins?", script)
    assert trace["status"] == "answered" and trace["path"] == "sparql"
    assert [r["xLabel"]["label"] for r in trace["result"]["rows"]] == ["Stanley Crumbleholme (1918)"]
    assert f"VALUES ?person1 {{ <{P['ada']}> }}" in script.calls[0][1][0]["content"]
    assert "Stanley Crumbleholme (1918)" in script.calls[1][1][0]["content"]  # answer sees the rows
    assert trace["prompt"]["system"].startswith("You write one SPARQL")


def test_errors_are_fed_back_then_retried(store):
    script = Script("```sparql\nSELECT ?x WHERE { ?x kin:nope \n```", "```sparql\nINSERT DATA { <urn:a> <urn:b> <urn:c> }\n```", GOOD, "Stanley.")
    trace = ask(store, "Who are Ada Quillfeather's second cousins?", script)
    assert trace["path"] == "sparql" and len(trace["attempts"]) == 3
    assert "does not parse" in trace["attempts"][0]["error"]
    assert "Only read queries" in trace["attempts"][1]["error"]
    feedback = script.calls[1][1][-1]["content"]
    assert feedback.startswith("The query was refused or failed")


def test_empty_results_retry_then_fall_back_to_the_subgraph(store):
    empty = "```sparql\nSELECT ?x WHERE { ?x schema:spouse kin:male }\n```"
    other = "```sparql\nSELECT ?x WHERE { ?x kin:hasFullSibling kin:male }\n```"
    third = "```sparql\nSELECT ?x WHERE { ?x schema:parent kin:male }\n```"
    script = Script(empty, other, third, "I could not answer this with a query, so I read the family graph around Ada.")
    trace = ask(store, "Who is Ada Quillfeather's favourite cousin?", script)
    assert trace["path"] == "subgraph" and len(trace["attempts"]) == 3
    assert all(a["error"] == "no rows" for a in trace["attempts"])
    assert trace["subgraph"]["triples"] > 100
    system, messages = script.calls[-1]
    assert "I could not answer this with a query" in system.replace("\n", " ") and "Ada Quillfeather (1922)" in system
    assert "person:I402100000126" in messages[0]["content"]


def test_an_empty_answer_the_model_stands_by_is_accepted_without_people(store):
    empty = "```sparql\nSELECT ?x WHERE { ?x schema:birthPlace \"Atlantis\" }\n```"
    script = Script(empty, empty, "Nobody in the tree was born in Atlantis.")
    trace = ask(store, "Who was born in Atlantis?", script)
    assert trace["path"] == "sparql" and trace["result"]["rows"] == []


def test_ambiguous_names_ask_before_any_model_call(store):
    script = Script()
    trace = ask(store, "Who are Thomas Quillfeather's children?", script)
    assert trace["status"] == "ambiguous" and script.calls == []
    assert [c["birthYear"] for c in trace["clarify"]["candidates"]] == [1841, 1876]


def test_no_model(store, monkeypatch):
    monkeypatch.setattr(pipeline, "load_settings", lambda: type("S", (), {"ready": False, "model": "", "provider": "anthropic"})())
    trace = pipeline.answer_question(store.graph, "Who is Ada Quillfeather?", data=store.data)
    assert trace["status"] == "no_model" and "API key" in trace["error"]


def test_every_question_is_logged(store):
    ask(store, "Who are Ada Quillfeather's second cousins?", Script(GOOD, "Stanley."))
    ask(store, "Who is Thomas?", Script())
    lines = ask_log_path(store.data).read_text().splitlines()
    entries = [json.loads(line) for line in lines]
    assert [e["status"] for e in entries] == ["answered", "ambiguous"]
    assert entries[0]["attempts"][0]["sparql"].startswith("PREFIX schema:")
    assert entries[0]["path"] == "sparql" and entries[0]["answer"] == "Stanley."


def test_helpers():
    query, why = extract_sparql("Sure.\n```sparql\nASK { ?s ?p ?o }\n```\nWhy: checks.")
    assert query == "ASK { ?s ?p ?o }" and why == "checks."
    assert results_text({"kind": "ask", "boolean": True}) == "ASK result: yes"
    assert results_text({"kind": "select", "variables": ["x"], "rows": []}) == "(no rows)"


EXAMPLE_PEOPLE = {"EXAMPLE-JANE": "brian", "EXAMPLE-JOHN": "robert", "EXAMPLE-MARY": "brian"}


@pytest.mark.parametrize("name", sorted(p.name for p in pipeline.EXAMPLES.glob("*.rq")))
def test_few_shot_examples_run_and_stay_on_the_bound_person(name, sample_store):
    """The model copies these, so each must be right, not only parse."""
    from familykg.store import run_sparql

    text = (pipeline.EXAMPLES / name).read_text()
    for placeholder, key in EXAMPLE_PEOPLE.items():
        text = text.replace(f"https://w3id.org/family-graph/id/{placeholder}", str(P[key]))
    result = run_sparql(sample_store.graph, text)
    rows = result.get("rows", [])
    if name.startswith("01_"):
        children = {r["child"]["value"] for r in rows}
        assert children == {str(P[k]) for k in ("brian", "stanley", "mabel", "eliza")}
    if name.startswith("06_"):
        assert rows[0]["aToB"]["value"] == "third cousin"
    if name.startswith("07_"):
        assert {r["person"]["value"] for r in rows} == {str(P["thomas_sr"]), str(P["arthur"])}


def test_neighbourhood_is_two_steps_around_the_person(sample_store):
    from rdflib.namespace import RDF

    from familykg.ns import SCHEMA

    sub = pipeline.neighbourhood(sample_store.graph, [str(P["ada"])])
    people = set(sub.subjects(RDF.type, SCHEMA.Person))
    assert {P["ada"], P["arthur"], P["robert"], P["norman"], P["william"], P["peter"]} <= people
    assert P["brian"] not in people and P["thomas_sr"] not in people


def test_no_subgraph_fallback_without_named_people(store):
    bad = "```sparql\nSELECT ?x WHERE { ?x kin:nope \n```"
    script = Script(bad, bad + " ", bad + "  ")
    trace = ask(store, "Who was the tallest person in the family?", script)
    assert trace["status"] == "unanswered" and trace["path"] == "none"
    assert trace["subgraph"] is None and len(script.calls) == 3  # no fourth call with graph data
    assert "did not fall back" in trace["answer"]
    assert len(pipeline.neighbourhood(store.graph, [])) == 0


def test_limit_note_only_when_the_guard_imposed_it():
    rows = [{"x": {"label": str(n)}} for n in range(3)]
    chosen = {"kind": "select", "variables": ["x"], "rows": rows, "limit": 3, "notes": []}
    imposed = {**chosen, "notes": ["No LIMIT was given; LIMIT 3 was added."]}
    assert "there may be more" not in results_text(chosen)
    assert "there may be more" in results_text(imposed)
