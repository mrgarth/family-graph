# RDF-first recipes

Every snippet was run on 2026-10-24 against the ontology, the base facts of a data folder, and the layers loaded by `familykg.facts.load_base_graph`. The terms were renamed on 2026-12-16 (D37): prefix `schema:` is `https://schema.org/` (people, names, places, exact dates, parent, children, sibling, spouse) and `kin:` is `https://w3id.org/family-graph/kin/` (everything else, `ontology/kin.ttl`). Counts below are from the original run.

## Traversal: ancestors, descendants, cycles

Do not walk parent links with a queue. Use a property path. A path can be bound to one person with `initBindings`.

```python
from rdflib.plugins.sparql import prepareQuery
from familykg.ns import KIN

ANCESTORS = prepareQuery(
    "SELECT DISTINCT ?anc WHERE { ?person (kin:hasFather|kin:hasMother)+ ?anc }",
    initNs={"kin": KIN},
)
rows = graph.query(ANCESTORS, initBindings={"person": person_iri})
```

Useful forms: `p+` one or more, `p*` zero or more, `^p` inverse, `p/q` sequence, `p|q` alternative, `p?` optional.

Test that no person is their own ancestor:

```sparql
PREFIX kin: <https://w3id.org/family-graph/kin/>
ASK { ?p (kin:hasFather|kin:hasMother)+ ?p }
```

This returned `false` on the current data. A test asserts it stays `false`.

## Parameterised queries

Never build a query with `f"<{person}>"`. Keep the query text constant and bind the variable.

```python
query = prepareQuery(TEXT, initNs={"kin": KIN, "schema": SCHEMA, "rdfs": RDFS})
graph.query(query, initBindings={"person": URIRef(iri), "label": Literal(name)})
```

For many rows, use a `VALUES` block in the query text and bind nothing. If a `VALUES` list may be empty, handle the empty case in Python before building it, or `FILTER` on a bound variable.

## Siblings (derived facts that OWL cannot state)

Full siblings share both parents. Half siblings share exactly one. The rule of record is `ontology/rules/siblings.rq`: a `CONSTRUCT` that joins through the shared parent, counts distinct parents, and writes brother/sister from the sibling's recorded sex (`kin:hasSex` or `kin:Man` / `kin:Woman`, male first, matching `materialize._sex`). `graph.query(text)` on the effective ABox matched the old pair scan. On the private graph that CONSTRUCT was clearly slower than a parent-to-children index, so materialize runs the index (D39). `tests/test_siblings.py` runs the file.

The core join, without the sex properties:

```sparql
PREFIX kin: <https://w3id.org/family-graph/kin/>
CONSTRUCT { ?a ?rel ?b }
WHERE {
  { SELECT ?a ?b (COUNT(DISTINCT ?p) AS ?shared) WHERE {
      ?a (kin:hasFather|kin:hasMother) ?p .
      ?b (kin:hasFather|kin:hasMother) ?p .
      FILTER(?a != ?b)
    } GROUP BY ?a ?b }
  { SELECT ?a (COUNT(DISTINCT ?pa) AS ?na) WHERE { ?a (kin:hasFather|kin:hasMother) ?pa } GROUP BY ?a }
  { SELECT ?b (COUNT(DISTINCT ?pb) AS ?nb) WHERE { ?b (kin:hasFather|kin:hasMother) ?pb } GROUP BY ?b }
  BIND(IF(?shared = 2 && ?na = 2 && ?nb = 2, kin:hasFullSibling,
       IF(?shared = 1, kin:hasHalfSibling, kin:none)) AS ?rel)
  FILTER(?rel != kin:none)
}
```

Run it with `graph.query(text)`. `shared = 2` alone also matches people who share two parents but have a third, which the pair scan excluded. Check `na` and `nb`. `FILTER(?a != ?b)` is what removes the reflexive pair that made FHKB call people their own siblings.

Two traps found while checking this: `shared = 2` alone also matches people who share two parents but have a third, which Python excluded. Check `na` and `nb`. And `FILTER(?a != ?b)` is what removes the reflexive pair that made FHKB call people their own siblings.

## Property chains

Declare the chain in the ontology and let `owlrl` apply it.

```turtle
kin:hasUncle owl:propertyChainAxiom ( schema:parent kin:hasFullBrother ) .
```

```python
import owlrl
owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(graph)
```

After `owlrl` ran on ontology, base facts, and siblings, the hand-written `apply_property_chains` added 0 triples. Counts: 219 grandparent, 40 uncle, 174 first cousin. With `_keep_derived` filtering the closure, the result equals the data folder's `derived.ttl` triple for triple (5561). `owlrl` also adds noise (`owl:Thing` types, `owl:sameAs`, blank nodes). Filter it as `_keep_derived` does.

`reasonable` is faster and fine for subproperties and inverses, but it loads `owl:propertyChainAxiom` and never fires it.

## Validation

```python
import pyshacl
from rdflib import Graph

profile = Graph().parse("ontology/profile.ttl")
conforms, report_graph, report_text = pyshacl.validate(data, shacl_graph=profile)
```

`conforms` was `True` for the current data (0.09 s). Adding a `schema:Person` with no label made it `False`. To get rows for the UI, query `report_graph` for `sh:result`, `sh:focusNode`, `sh:resultPath`, `sh:resultMessage`. Do not parse `report_text`.

New constraints go in `ontology/profile.ttl`, not Python. Use `sh:minCount`, `sh:maxCount`, `sh:datatype`, `sh:class`, `sh:pattern`, `sh:in`, `sh:sparql` for anything else.

## Read-only query check

`Graph.query()` already rejects updates. If you need to know the kind of query (to choose how to render it), parse it:

```python
from rdflib.plugins.sparql.parser import parseQuery
from rdflib.plugins.sparql.algebra import translateQuery

kind = translateQuery(parseQuery(text)).algebra.name  # SelectQuery, AskQuery, ConstructQuery
```

`SELECT * WHERE {?s ?p 'ADD'}` is `SelectQuery`. A regex over the text would wrongly reject it; `familykg.rag.guard` reads the parse tree instead. `INSERT DATA {...}` fails to parse as a query (`ParseException`).

## Structured settings in the vocabulary

Do not write `skos:scopeNote "Walk: up. Depth: one."` and regex it. Add properties and read them:

```turtle
@prefix yk: <https://w3id.org/family-graph/vocab/> .
yk:walk a owl:ObjectProperty .
yk:Up a yk:WalkDirection .

yk:parent skos:prefLabel "parent" ; yk:walk yk:Up ; yk:depth yk:One .
```

```python
walk = graph.value(concept, YK.walk)
```

Constrain the values with a SHACL shape (`sh:in ( yk:Up yk:Down ... )`) so a typo fails validation instead of silently matching nothing.

## Test patterns

Prefer assertions written as SPARQL:

```python
def test_no_one_is_their_own_ancestor(graph):
    assert not graph.query(NO_CYCLE).askAnswer

def test_every_parent_is_a_person(graph):
    bad = graph.query("""
      PREFIX schema: <https://schema.org/>
      PREFIX kin: <https://w3id.org/family-graph/kin/>
      PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
      ASK { ?c (kin:hasFather|kin:hasMother) ?p . FILTER NOT EXISTS { ?p rdf:type schema:Person } }
    """)
    assert not bad.askAnswer
```

A SHACL shape is better when the rule is a data constraint users should see when they import or edit.
