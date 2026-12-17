---
name: rdf-first
description: Use RDF-native tools (SPARQL, SHACL, OWL reasoning, rdflib, Turtle) instead of hand-written Python graph code. Use when working on ontologies, the kinship model, materialization, validation, SPARQL queries, the ask pipeline, vocab, or any code that reads or walks an rdflib Graph in this repo.
---

# RDF first

The always-on rule `.cursor/rules/rdf-first.mdc` gives the decision ladder. This skill gives the recipes, the tools, and the log of decisions already made. Working snippets are in [reference.md](reference.md). Each was run against this repo's data on 2026-10-24.

## Workflow

1. Say what the task is in RDF terms: which facts exist, which are derived, which are constraints, which are queries.
2. Walk the ladder in the rule. Check [reference.md](reference.md) for a recipe before inventing one.
3. Check the decision log below. If the Python you were about to write is listed, follow the entry.
4. Prove the result with an `ASK` query or a SHACL report, not an ad hoc script. Prefer a pytest that runs the query.
5. If the RDF-native route fails, keep the Python small and record why in the log.

## Tool inventory

| Need | Tool | Notes |
| --- | --- | --- |
| Parse, store, query | `rdflib` 7.x | `Graph.query()` is read-only. SPARQL 1.1 including property paths and subqueries. |
| Parameterised queries | `prepareQuery` and `initBindings` | Replaces f-string SPARQL. |
| Classify a query | `parseQuery` and `translateQuery(...).algebra.name` | Returns `SelectQuery`, `AskQuery`, `ConstructQuery`. Updates fail to parse. |
| Validate | `familykg.shapes.validate(data)` (pySHACL with `ontology/shapes.ttl`) | Used by import and the editor. |
| Reason | `owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)` | OWL 2 RL including `owl:propertyChainAxiom`. About 7 s on 1.8k base triples. |
| Reason (fast) | `reasonable` 0.4 | Fast, but ignores `owl:propertyChainAxiom`. |
| Derived facts that OWL cannot say | SPARQL `CONSTRUCT` | See "someone else" in the log. |

`pyshacl` and `owlrl` are declared in `pyproject.toml`. Install with `.venv/bin/pip install -e .`.

## Decision log

Each entry is Python or a workaround that exists on purpose or is under review. To change one, run its re-test first.

| Where | Status | Why | Re-test |
| --- | --- | --- | --- |
| `materialize.guarded_siblings` | Keep as fallback | OWL cannot say "a different person who shares both parents" without making people their own siblings. `ontology/rules/siblings.rq` is that CONSTRUCT and matches the old pair scan. On the private graph (2026-12-16) rdflib CONSTRUCT was 543 ms against 12.9 ms for the pair scan and 7.5 ms for a parent-to-children index, so materialize runs the index. | `tests/test_siblings.py` compares the query file, the index, and a brute-force reference. |
| `materialize.apply_property_chains` | Replaceable | Written because `reasonable` skips chains. `owlrl` applies them. After `owlrl` runs, this function adds 0 triples. | Run `owlrl`, then `apply_property_chains`. Expect an empty list. |
| `materialize` use of `reasonable` | Keep for now | `owlrl` plus the same `_keep_derived` filter reproduces the data folder's `derived.ttl` exactly (5561 triples) but takes about 7 s. Switching is a speed choice, not a correctness one. The reasoner loop runs to a fixpoint and checks a 10 s budget between rounds (D39). | Diff `owlrl` output against the data folder's `derived.ttl`. `tests/test_materialize_timeout.py` covers the budget. |
| `vocab.py` `Walk:`/`Depth:`/`Along:`/`Record:` regexes | Replaceable | Structured settings stored in `skos:scopeNote` text and regexed back out. Use real properties in `ontology/vocabulary.ttl` and read them with `graph.value`. | Round-trip every concept before and after. |
| `kinship.py` BFS over parent links | Open question | SPARQL property paths return reachability, not path length. Cousin degree and removal need the distances. Options: one chain axiom per degree, or generate fixed-length path queries from data. Not yet decided. | Compare labels against `tests/test_kinship.py` and `tests/test_kinship_terms.py`. |
| `rag/resolve.py` alias index and fuzzy matching | Keep | Matching a typed name to people is scoring, not a graph property. | `tests/test_resolve.py`. |
| `rag/guard.py` query checks | Keep | Reads `parseQuery` and the algebra; no regex over query text. | `tests/test_guard.py`. |
| `kinship.py` stem and ordinal dictionaries | Open question | Vocabulary terms that could live as `skos:Concept` entries in `ontology/vocabulary.ttl`. | `tests/test_kinship_terms.py`. |

## When Python is right

- Reading files, calling the model, HTTP, and the web API.
- Turning a question into a structured request: entity resolution and calling the model in `rag/`.
- Scoring and fuzzy name matching, where the score is not a graph property.
- Anything that needs I/O after the graph logic has finished.

Even then, keep the graph logic in SPARQL or an axiom and pass the result to Python.

## Modelling checklist

- Structured value: give it a typed property with a datatype, and a SHACL constraint if it is required.
- Concept or category: give it an IRI and a `skos:prefLabel`. Do not use a string tag.
- Derived fact: never assert it. Write the rule, then materialize.
- Provenance: `kin:assertedFrom` on the data, per `.cursor/rules/family-tree-data.mdc`.
- Do not assert siblings or ancestors. They are derived.
- A new relation: declare `rdfs:label`, `rdfs:domain`, `rdfs:range`, and `owl:inverseOf` where one exists.
