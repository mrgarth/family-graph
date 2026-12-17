# Design note: kinship as SPARQL extension functions

The question pipeline lets generated SPARQL call two functions that are not
part of the graph:

```sparql
app:kinship(?a, ?b)                 # "first cousin once removed": what ?a is to ?b
app:isKin(?a, ?b, "great-great-aunt")  # true when ?a is ?b's great-great-aunt
```

This note says why, what it costs, and what else was considered. The code is
in [`src/familykg/rag/functions.py`](../../src/familykg/rag/functions.py),
backed by [`src/familykg/kinship.py`](../../src/familykg/kinship.py). The
example query the model sees is
[`05_any_kinship.rq`](../../src/familykg/rag/examples/05_any_kinship.rq).

## 1. The problem

The ontology ([`ontology/kin.ttl`](../../ontology/kin.ttl)) follows the
Family History Knowledge Base idea: assert parentage and sex, infer the rest.
It stays inside OWL 2 RL. The named relationships it infers are property
chains:

- grandparent, grandfather, grandmother, great-grandparent;
- aunt, uncle, aunt or uncle, niece or nephew;
- great-aunt or great-uncle (and its inverse, grandniece or grandnephew);
- first, second and third cousin;
- first and second cousin once removed;
- parent-in-law and sibling-in-law (child-in-law as an inverse).

`reasonable` 0.4 loads `owl:propertyChainAxiom` but does not apply it, so the
materializer reads these lists and asserts the conclusions itself. The chains
that go through `kin:hasFullSibling` cover full siblings only. Half siblings
come from a separate guarded rule (exactly one shared recorded parent), not
from a chain.

A property chain has a fixed length. Each combination of cousin degree and
removal, and each extra "great", needs its own property and its own chain.
Family trees are not bounded that way, so something is always left out.
Examples the ontology cannot infer:

- great-great-grandparent, great-great-aunt;
- third cousin once removed, second cousin twice removed, fourth cousin;
- any half relation beyond the half sibling: half first cousin, half-aunt.

Half versus full is the harder case. It depends on how many parents two
people share, which is counting. A chain cannot count.

The FHKB tutorial meets the same limits. It builds cousins one sub-property
chain at a time (first cousin, second cousin, first cousin once removed; see
[section 8.3](https://oboacademy.github.io/obook/tutorial/fhkb/#83-other-degrees-and-removes-of-cousin)).
On half siblings it says that "we cannot, without rules, ask OWL 2 to
distinguish full- and half-siblings"
([section 5.4](https://oboacademy.github.io/obook/tutorial/fhkb/#54-half-siblings)).
The tutorial uses full OWL 2 DL, which is more expressive than this
project's OWL 2 RL, so the limit is not a side effect of the profile choice.

Adding more chains moves the boundary but does not remove it.

## 2. The chosen approach

SPARQL 1.1 lets a query call a function identified by an IRI
([SPARQL 1.1 Query, section 17.6, Extensible Value
Testing](https://www.w3.org/TR/sparql11-query/#extensionFunctions)). Engines
use this to ship their own functions. Jena ARQ documents how to [write
one](https://jena.apache.org/documentation/query/writing_functions.html);
GraphDB and Stardog have their own mechanisms. This project registers two
functions with rdflib (`register_custom_function`):

- `app:kinship(?a, ?b)` returns a string: what `?a` is to `?b`, for example
  "half first cousin once removed". Several links are joined with "; ". An
  empty string means no recorded link.
- `app:isKin(?a, ?b, "term")` returns `xsd:boolean`: true when `?a` is
  `?b`'s `term`. Terms include "great-great-aunt", "second cousin twice
  removed", "half-sister" and "any cousin". The same person on both sides is
  false.

Both call the kinship walker in `kinship.py`. It indexes `schema:parent`,
`schema:spouse` and sex once per graph, finds the nearest shared ancestors
and reads the relationship off the two generation distances (`d1`, `d2`):
cousin degree is `min(d1, d2) - 1`, removal is `|d1 - d2|`, and half or full
comes from the number of shared parents. The walker is deterministic and has
its own tests.

The language model only writes the query. It does not decide who is whose
cousin. The query runs on the graph, the function computes the relationship,
and the model writes its answer from the result rows only.

When the model passes a term the parser does not know, `app:isKin` raises a
SPARQL error. In practice the model gets less than that. The functions are
used inside `FILTER`, and under SPARQL's error semantics
([section 17.2](https://www.w3.org/TR/sparql11-query/#evaluation)) an error
in a filter removes the solution, so the query returns no rows. The pipeline
then sends the model a generic retry message ("returned no rows ... whether
the relationship needs app:isKin"), at most twice. The error text itself does
not reach the model. `tests/test_guard.py` pins this behaviour.

## 3. Trade-offs

These are real costs, not oversights.

- **The relationship knowledge lives in Python, not in the graph.** The rules
  for degree, removal and half relations are code. A reader of the ontology
  sees the chains but not these rules.
- **Queries that use `app:` functions are not portable.** Another SPARQL
  engine will not know `app:kinship` or `app:isKin`. Such a query fails there
  or, inside a `FILTER`, quietly returns nothing.
- **Computed relationships are not in exported Turtle.** `familykg export`
  writes facts and edits. Even `derived.ttl` holds only the chain, sibling
  and OWL 2 RL conclusions. A third cousin once removed exists only while the
  function runs.
- **The SKOS vocabulary does no work for instance data.**
  [`ontology/vocabulary.ttl`](../../ontology/vocabulary.ttl) holds the
  kinship words as SKOS concepts, and the ontology's properties point at them
  with `rdfs:seeAlso`. But no person-to-person statement links to a concept,
  because the relationships the functions compute are never stated.
- **Unknown terms are not reported clearly.** See the end of section 2.
- **Cost per row.** `app:isKin` runs once per candidate pair. The prompt tells
  the model to test candidates from one `schema:Person` pattern rather than a
  cross join, and the guard stops any query after 20 seconds.

## 4. Alternatives considered

### a. Materialized qualified-relation nodes

Write each computed relationship into `derived.ttl` as a node:

```turtle
# Sketch only; these terms do not exist yet.
[] a app:Kinship ;
   app:from  person:A ;
   app:to    person:B ;
   app:up 3 ; app:down 4 ;   # generations to the nearest shared ancestor
   app:half false ;
   skos:related vocab:thirdCousinOnceRemoved .
```

This is the most graph-native option. Queries become plain SPARQL. The
exported graph carries the relationships. The SKOS vocabulary does real work.

The cost is size. The number of related pairs grows with the square of the
number of people, so a large tree could need millions of nodes. It needs
a distance cutoff (for example, up to third cousins), with the function kept
as a fallback for anything further.

If portability or export matters, this is the likely next step.

### b. SHACL rules (`sh:SPARQLRule`)

[SHACL Advanced Features](https://www.w3.org/TR/shacl-af/) (a W3C Working
Group Note) defines rules as SPARQL CONSTRUCT queries attached to shapes.
They are declarative and standards-based, and the project already uses
pySHACL for validation. But each rule handles one fixed pattern, as a
property chain does. The gap stays where it is. Generating many rules from a
template moves it further out but does not close it.

### c. N3 rules with math built-ins

Notation3 rules with math built-ins (`math:sum`, `math:difference`; see the
[N3 built-ins](https://w3c.github.io/N3/spec/builtins.html)) can count
generations and derive any degree and removal. The
[EYE reasoner](https://github.com/eyereasoner/eye) runs them. This is the
closest to "rules in the graph" that also solves the problem. The cost is a
niche toolchain outside the Python stack, and a second reasoner next to
`reasonable`.

### d. Fixed-length property paths written by the model

The model could write `schema:parent/schema:parent/schema:children/...`
for each question. This is pure SPARQL and needs no functions. But half
versus full needs extra patterns that compare parent sets, which is awkward
to write and easy to get wrong. Counting generations correctly is also
exactly the kind of step a language model gets wrong. A wrong path gives a
plausible answer, not an error.

### e. SWRL

SWRL rules could count with built-ins such as `swrlb:add`
([SWRL submission](https://www.w3.org/submissions/SWRL/)). The reasoner used
here, [reasonable](https://github.com/gtfierro/reasonable), implements the
OWL 2 RL rules and does not read SWRL. SWRL's arithmetic built-ins are also
not supported in the same way across engines, so this would not be more
portable than an extension function.

## 5. Decision

Keep the two extension functions for now. They are small, exact, and
tested, and the 35-question eval (`familykg eval`) scores 35/35 with them.
Revisit materialized relation nodes (4a) if the exported graph or
interoperability with other SPARQL engines starts to matter.
