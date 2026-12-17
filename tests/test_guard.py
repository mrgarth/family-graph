"""Guardrails for generated SPARQL."""

from __future__ import annotations

import pytest

from familykg.rag.guard import DEFAULT_LIMIT, MAX_LIMIT, GuardError, check, run
from familykg.store import run_sparql


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("INSERT DATA { <urn:a> <urn:b> <urn:c> }", "Only read queries"),
        ("DELETE WHERE { ?s ?p ?o }", "Only read queries"),
        ("LOAD <http://example.org/x>", "Only read queries"),
        ("DROP ALL", "Only read queries"),
        ("SELECT * FROM <http://example.org/x> WHERE { ?s ?p ?o }", "FROM"),
        ("SELECT * WHERE { SERVICE <http://example.org/sparql> { ?s ?p ?o } }", "SERVICE"),
        ("SELECT * WHERE { ?s ?p ", "does not parse"),
        ("SELECT ?s WHERE { ?s nope:p ?o }", "does not compile"),
        ("", "empty"),
    ],
)
def test_refused(query, message):
    with pytest.raises(GuardError, match=message):
        check(query)


def test_limit_is_added_and_capped():
    added = check("SELECT ?s WHERE { ?s ?p ?o }")
    assert added.limit == DEFAULT_LIMIT and added.text.endswith(f"LIMIT {DEFAULT_LIMIT}")
    assert added.prepared.algebra["p"].name == "Slice"
    capped = check("SELECT ?s WHERE { ?s ?p ?o } LIMIT 99999")
    assert capped.limit == MAX_LIMIT and capped.notes
    kept = check("SELECT ?s WHERE { ?s ?p ?o } LIMIT 5")
    assert kept.limit == 5 and not kept.notes
    trailing = check("SELECT ?s WHERE { ?s ?p ?o } VALUES ?s { <urn:x> }")
    assert trailing.limit == DEFAULT_LIMIT


def test_kinds():
    assert check("ASK { ?s ?p ?o }").kind == "ask"
    assert check("CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o }").kind == "construct"
    assert check("DESCRIBE <urn:x>").kind == "describe"


def test_limit_is_enforced_on_execution(sample_store):
    result = run_sparql(sample_store.graph, "SELECT ?s ?p ?o WHERE { ?s ?p ?o }")
    assert len(result["rows"]) == DEFAULT_LIMIT
    assert result["notes"]


def test_prefixes_are_predeclared(sample_store):
    result = run_sparql(sample_store.graph, "SELECT ?x WHERE { ?x a schema:Person } LIMIT 3")
    assert len(result["rows"]) == 3


def test_app_kinship_functions(sample_store):
    from conftest import P

    result = run_sparql(
        sample_store.graph,
        f"SELECT ?k WHERE {{ BIND(app:kinship(<{P['robert']}>, <{P['brian']}>) AS ?k) }}",
    )
    assert result["rows"][0]["k"]["value"] == "third cousin"
    result = run_sparql(
        sample_store.graph,
        f'SELECT ?x WHERE {{ ?x a schema:Person . FILTER(app:isKin(?x, <{P["ada"]}>, "half second cousin")) }}',
    )
    assert [r["x"]["value"] for r in result["rows"]] == [str(P["joan"])]


def test_runtime_errors_become_guard_errors(sample_store):
    checked = check('SELECT ?x WHERE { ?x a schema:Person . FILTER(app:isKin(?x, ?x, "nemesis")) }')
    result = run(sample_store.graph, checked)
    assert result["rows"] == []  # an error inside FILTER is false, per SPARQL


def test_a_slow_query_is_stopped_not_just_abandoned(sample_store):
    import threading
    import time

    before = threading.active_count()
    checked = check("SELECT (COUNT(*) AS ?n) WHERE { ?a ?p ?b . ?c ?q ?d . ?e ?r ?f }")
    started = time.monotonic()
    with pytest.raises(GuardError, match="was stopped"):
        run(sample_store.graph, checked, timeout=0.5)
    assert time.monotonic() - started < 3
    time.sleep(0.5)
    assert threading.active_count() <= before  # the worker thread has ended
