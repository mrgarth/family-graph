# Design note: which published vocabularies to build on

Status: **accepted** on 2026-12-16, with two changes to the recommendations
(section 6: questions 3 and 7), and **implemented** on 2026-12-16
(`ontology/kin.ttl`, `ontology/align.ttl`, `scripts/migrate_d37.py`). The
text below describes the `fhkb:` ontology as it was before the migration.

[`ontology/fhkb.ttl`](../../ontology/fhkb.ttl) is this project's own OWL 2 RL
ontology under `https://w3id.org/family-graph/fhkb/`. It borrows property
names from the Family History Knowledge Base (FHKB) tutorial but mints its
own IRIs for every term, including terms that published vocabularies already
define (person, given name, birth date, parent, spouse). The goal is to reuse
published classes and properties where they fit, and mint our own only where
they do not. The w3id namespace is not registered yet, so every IRI can
still change.

Facts below were checked on 2026-12-16. Sources are listed at the end.

## 1. Problem and constraints

### What we have

- [`fhkb.ttl`](../../ontology/fhkb.ttl): 6 classes, 2 named individuals
  (`male`, `female`), 16 datatype properties and 48 object properties.
- [`app.ttl`](../../ontology/app.ttl): routing annotations on SKOS concepts.
  Instance data also uses `app:Retraction` (edits) and the SPARQL functions
  `app:kinship` and `app:isKin`.
- [`profile.ttl`](../../ontology/profile.ttl) and
  [`vocabulary.ttl`](../../ontology/vocabulary.ttl) already hold
  `skos:closeMatch` links to schema.org, FOAF and RELATIONSHIP. Data never
  uses those external terms, except `schema:alternateName` for nicknames.

The brief said FHKB and this ontology share 29 property names. A recount
over the nine downloadable FHKB chapter files finds 36 shared local names:
5 classes (`Person`, `Man`, `Woman`, `Sex`, `Marriage`) and 31 properties.
The IRIs are all different.

### Constraints

1. **OWL 2 RL only.** `reasonable` materializes OWL 2 RL. Any reused term's
   axioms must either be RL or be left out of the reasoner's input.
2. **Property chains are applied by our code.** `reasonable` 0.4.4 (the
   pinned version) does not apply `owl:propertyChainAxiom`;
   [`materialize.py`](../../src/familykg/materialize.py) reads the chains and
   asserts the conclusions. Side note, not part of this decision: upstream
   enabled chain reasoning by default on 2026-09-15, and 0.5.0a2 is on PyPI.
3. **Siblings are guarded rules, not OWL.** Full sibling = the same two
   recorded parents and not the same person. Half sibling = exactly one
   shared parent. Any reused sibling property must not be transitive, or it
   brings back the "own sibling" trap.
4. **SHACL shapes** ([`shapes.ttl`](../../ontology/shapes.ttl)) validate base
   facts on import and edit. Paths use `hasFather`/`hasMother`, never
   `hasParent`.
5. **GEDCOM import** ([`gedcom_import.py`](../../src/familykg/gedcom_import.py))
   writes recorded strings: dates as GEDCOM phrases (`ABT 1850`,
   `12 Mar 1841`), places as `Town, Region, Country`. It writes one couple
   node per `FAM` that has both `HUSB` and `WIFE`, typed `Marriage`, whether
   or not there is a `MARR` event, and a `hasSpouse` link with it.
6. **Edits and retractions** ([`edits.py`](../../src/familykg/edits.py)):
   `edits.ttl` holds added triples and one reified `app:Retraction` per
   retracted base triple. `rdf:predicate` holds a property IRI, so a rename
   must reach inside the reification. Retraction node IRIs are a hash of the
   triple, so they change too.
7. **LLM prompt.** [`tbox.py`](../../src/familykg/rag/tbox.py) summarises
   `fhkb.ttl` for the text-to-SPARQL prompt and only shortens IRIs in the
   `fhkb:` namespace. The system prompt in
   [`pipeline.py`](../../src/familykg/rag/pipeline.py) and the eight few-shot
   queries in [`rag/examples/`](../../src/familykg/rag/examples/) name
   `fhkb:` terms directly.
8. **Eval.** [`tests/eval/questions.json`](../../tests/eval/questions.json)
   has 35 questions; their SPARQL oracles name `fhkb:` terms.
   `tests/test_eval_set.py` checks the oracles without a model. The live run
   (`familykg eval`) scored 35/35 at the last check.
9. **Licence.** The ontology folder is CC BY 4.0. Pointing at another
   vocabulary's IRIs does not copy it. Copying its definitions' text would,
   so reused terms get our own comments.

## 2. Candidate vocabularies

| Vocabulary | Licence | Maintained | IRIs resolve | RL / reasonable | Fit |
|---|---|---|---|---|---|
| FHKB tutorial | CC BY-SA 3.0 | Tutorial only; no ontology release | No | SROIQ(D); transitive `hasSibling` | Names only |
| schema.org | CC BY-SA 3.0 | Yes, frequent releases | Yes | No OWL axioms at all (`domainIncludes`/`rangeIncludes`) | Person, names, birth/death, parent/children, sibling, spouse |
| GA4GH KIN | Apache-2.0 | Active, but README says "pre-alpha" | PURL resolves to the whole file (OWL functional syntax) | 3 non-RL axioms; transitive full sibling; all blood relations "biological" | Mapping target |
| Wikidata properties | CC0 | Yes | Yes (HTML/RDF) | Not OWL properties | Mapping target |
| RELATIONSHIP (`rel:`) | Unstated in its RDF | Last change 2010 | Yes, via purl.org to vocab.org | `rel:` properties are subproperties of `owl:differentFrom` and `foaf:knows` | Mapping target |
| BIO (`bio:`) | CC BY 1.0 (in its RDF) | Last change 2011 | Yes | RDFS/OWL, imports `rel:` semantics | Possible for events |
| FOAF | CC BY | 0.99, January 2014 | Yes | Mostly RDFS | `givenName`/`familyName` duplicate schema.org |
| GEDCOM X | Apache-2.0 | Yes (repo active 2025–26) | Type IRIs resolve to HTML pages | No RDF/OWL serialization | Conceptual model only |
| SEMIC Core Person | CC BY 4.0 | Yes (2.1.1) | Yes | Light | Birth/death/sex, no kinship |
| PROV-O, OWL-Time, CIDOC CRM | W3C / various | Yes | Yes | Event-centric | Only if events become nodes |

Notes on each:

- **FHKB.** The tutorial files are at
  `oboacademy.github.io/obook/resources/fhkb/fhkb_chapter_N.owl` for N = 2 to
  10 (chapter 1 has no file). Each term has one stable IRI, fixed by the
  chapter that first declares it: `…/fhkb_chapter_2.owl#hasParent`,
  `…/fhkb_chapter_4.owl#Person`, `…/fhkb_chapter_5.owl#hasSibling`,
  `…/fhkb_chapter_9.owl#hasSpouse`, all under
  `http://owl.cs.manchester.ac.uk/tutorials/fhkbtutorial/`. So the terms span
  nine namespaces. None dereferences: HTTPS fails the certificate name check,
  HTTP redirects to a talks page, and the `owl:imports` chain points at
  `mowl-power.cs.man.ac.uk`, which times out. `hasSibling` is symmetric and
  transitive.
- **schema.org.** Has `Person`, `givenName`, `familyName`, `additionalName`,
  `alternateName`, `honorificSuffix`, `birthDate`, `deathDate`, `birthPlace`,
  `deathPlace`, `gender`, `parent`, `children`, `sibling`, `spouse`,
  `relatedTo`. It has no `father`, `mother`, `ancestor`, `grandparent`,
  marriage class or birth event. It declares no inverses: `parent` and
  `children` are not stated as inverses. `birthDate` expects ISO 8601;
  `birthPlace` expects a `Place`, but the data model page says text is
  accepted where a `Place` is expected. Because schema.org uses
  `domainIncludes`/`rangeIncludes`, reusing its terms adds no entailments
  to our graph.
- **GA4GH KIN.** The closest maintained kinship ontology. It has
  `isBiologicalParentOf`, `isFullsiblingOf`, `isHalfSiblingOf`,
  maternal/paternal half siblings, cousins, aunts and uncles. Against reuse:
  every blood relation is *biological*, which a GEDCOM file does not
  establish; `isFullsiblingOf` and `isRelativeOf` are symmetric and
  transitive (the reflexivity trap); `Man`, `Woman` and `Sex` use
  `ObjectSomeValuesFrom` and `ObjectUnionOf` inside `EquivalentClasses`,
  which OWL 2 RL forbids; IRIs are opaque (`KIN_008`), which hurts the LLM
  prompt; the project notes a possible move into the Relations Ontology.
  Good as a `skos:closeMatch` target.
- **Wikidata.** P22 father, P25 mother, P40 child, P26 spouse, P3373 sibling
  ("at least one common parent", so half siblings included), P1038 relative
  qualified by P1039 kinship to subject, P2842 place of marriage, P21 sex or
  gender. Useful as mappings; `wdt:` IRIs are not OWL properties and the IDs
  are opaque.
- **RELATIONSHIP.** `rel:siblingOf` covers "one or both parents in common".
  Its properties are subproperties of `owl:differentFrom` and `foaf:knows`;
  under OWL 2 RL the first adds `owl:differentFrom` triples for every pair.
  Keep it as a mapping only (it is one already, in `vocabulary.ttl`).
- **BIO.** Has `bio:Birth`, `bio:Death`, `bio:Marriage`, `bio:partner`,
  `bio:date`, `bio:place`, and `bio:father`/`bio:mother` (functional,
  subproperties of `rel:childOf`). Stable but unmaintained since 2011. It
  fits only if births and marriages become event nodes.
- **GEDCOM X.** The right conceptual reference for genealogy (Couple and
  ParentChild relationships, facts, sources) but published as XML/JSON
  specs, not RDF. Its type IRIs resolve to HTML. Mapping in prose only.
- **SEMIC Core Person.** Maintained, but adds nothing schema.org lacks for
  this data, and reuses FOAF for names.
- **PROV-O / OWL-Time / CIDOC CRM.** Event-centric modelling (a birth as a
  node with a time and place) is the principled way to attach sources and
  uncertainty. It is a larger change than a namespace decision. Out of scope;
  `profile.ttl` already points `assertedFrom` at `prov:wasDerivedFrom`.

## 3. Options

### (a) Status quo, namespace renamed

Rename `fhkb/` to an own name (for example `kin/`). Keep every term own.
Keep the `skos:closeMatch` links.

- Pros: smallest change; one prefix for the LLM; no foreign semantics.
- Cons: still a near-duplicate of schema.org for person facts. Other tools
  see nothing they recognise without reading the mappings.
- Interop: via SKOS mappings only, which no consumer applies.
- Licence: no issue.
- Data: mechanical prefix rewrite of sample-data, user-data and private
  data sets; edits need retraction nodes rehashed.
- LLM and eval: prefix rename in the prompt, examples and oracles. Low risk.

### (b) schema.org for asserted person facts, own namespace for the rest

Reuse schema.org where the meaning matches. Mint own terms for parentage
by role, ancestry, guarded siblings, half relations, chains, the couple node,
GEDCOM bookkeeping and derived years. Declare own terms as subproperties of
schema.org terms where they fit, so the reasoner writes the schema.org triple
too.

- Pros: answers the "near-duplicate" objection. Exported Turtle uses
  schema.org for the facts every consumer knows. Language models know
  schema.org well. `schema:sibling` becomes "any sibling" for free, as the
  superproperty of full and half siblings.
- Cons: two prefixes in queries. A few axioms about schema.org terms must be
  ours (inverse of `parent`/`children`, symmetric `spouse`), because
  schema.org states none. Some value mismatches (date phrases, text places).
- Interop: good for person data; kinship beyond parent/sibling/spouse stays
  ours, with mappings.
- Licence: IRIs only; no schema.org text copied. No issue.
- Data: a term-level rewrite (table in section 4), same files as (a).
- LLM and eval: the prompt, eight examples and 35 oracles change. Risk that
  the model mixes prefixes (`kin:givenName`, `schema:hasFather`). Needs a
  live eval run.

### (c) Reference FHKB IRIs directly (MIREOT style)

Use the FHKB tutorial's IRIs for the 36 shared names without importing.

- Pros: credits FHKB in the data itself.
- Cons: nine chapter namespaces; IRIs do not dereference; the source is a
  tutorial, not a published ontology. Worst: our `hasSibling` means "full
  sibling, never yourself", FHKB's is transitive. Reusing an IRI while
  changing its meaning is worse than minting a new one.
- Interop: none in practice; nobody publishes data with these IRIs.
- Licence: IRIs only; the tutorial is CC BY-SA 3.0, so do not copy text.
- Data and LLM: like (a) but with long, opaque prefixes.
- Verdict: reject.

### (d) Own terms everywhere, aligned upward to schema.org

Keep every asserted term own (as in (a)) but declare `kin:givenName
rdfs:subPropertyOf schema:givenName`, `kin:Person rdfs:subClassOf
schema:Person`, and so on. The reasoner writes the schema.org triples into
`derived.ttl`.

- Pros: interop in derived data with no change to base data or the LLM.
- Cons: keeps the near-duplicate; doubles the triples for every name and
  date. It is (a) with more triples, not reuse.
- Verdict: weaker than (b) for the stated goal. The upward-alignment
  technique is kept in (b) for terms that are genuinely narrower.

### (e) GA4GH KIN for kinship

Use KIN IRIs for parent, sibling, half sibling, grandparent, cousin, aunt,
uncle.

- Pros: maintained, domain-specific, Apache-2.0.
- Cons: biological semantics we cannot assert from GEDCOM; transitive full
  sibling; non-RL axioms; opaque IRIs; self-declared pre-alpha.
- Verdict: use as `skos:closeMatch` targets in (b), not in data.

## 4. Term-by-term table (option b)

`kin:` is the proposed own namespace (section 5). "Keep own" means the term
moves to `kin:` with the same local name unless a new name is given.
Mappings (`skos:closeMatch`) are listed where useful; they do not change
data.

### Classes and individuals

| Current | Proposed | Reason | Mismatch / note |
|---|---|---|---|
| `fhkb:Person` | `schema:Person` | Same meaning | schema.org includes fictional people; harmless |
| `fhkb:Man` | keep own (`kin:Man`) | No schema.org class; RL definition by `hasValue` | KIN `Man` is not RL |
| `fhkb:Woman` | keep own | As above | |
| `fhkb:Sex` | keep own | Sex, not gender | `schema:GenderType` is gender |
| `fhkb:male`, `fhkb:female` | keep own | As above | closeMatch `wd:Q6581097`, `wd:Q6581072` |
| `fhkb:Partnership` | keep own | No published couple class in RDF | GEDCOM X `Couple` is the concept, not RDF |
| `fhkb:Marriage` | keep own | No schema.org marriage; `bio:Marriage` is an event, unmaintained | Typed on every `FAM` with two partners, with or without `MARR` (question 6) |

### Datatype properties

| Current | Proposed | Reason | Mismatch / note |
|---|---|---|---|
| `fhkb:gedcomId` | keep own, `rdfs:subPropertyOf dcterms:identifier` | Import bookkeeping | |
| `fhkb:gedcomName` | keep own | Raw GEDCOM `NAME` string | |
| `fhkb:givenName` | `schema:givenName` | Same meaning | Holds all given names; schema.org would put middle names in `additionalName` |
| `fhkb:familyName` | `schema:familyName` | Same meaning | |
| `fhkb:nameSuffix` | keep own | GEDCOM `NSFX` ("jr.") | `schema:honorificSuffix` examples are degrees; closeMatch only |
| `fhkb:surnameVariant` | keep own | Variant of the family name, not an alias of the person | |
| `fhkb:birthDate` | `kin:birthDatePhrase` for the recorded phrase; `schema:birthDate` only for an exact date | schema.org expects ISO 8601; GEDCOM phrases such as `ABT 1850` are not dates (question 3) | `schema:birthDate` is `xsd:date`, `xsd:gYearMonth` or `xsd:gYear`, and is absent for approximate, ranged or non-Gregorian dates |
| `fhkb:birthYear` | keep own | Derived `xsd:integer` for comparisons | No published equivalent. Still set for `ABT 1850` and the like, so it is the property to compare years with |
| `fhkb:birthPlace` | `schema:birthPlace` | Same fact | Text, not a `schema:Place`; schema.org accepts text |
| `fhkb:deathDate` | `kin:deathDatePhrase`; `schema:deathDate` only for an exact date | As birth | As birth |
| `fhkb:deathYear` | keep own | As birth year | |
| `fhkb:deathPlace` | `schema:deathPlace` | As birth | As birth |
| `fhkb:marriageDate` | keep own | No schema.org marriage | closeMatch `bio:date` (on an event) |
| `fhkb:marriageYear` | keep own | Derived integer | |
| `fhkb:marriagePlace` | keep own | As marriage date | closeMatch Wikidata P2842 (a qualifier) |
| `fhkb:assertedFrom` | keep own | A string; PROV-O needs a source entity | Already `rdfs:seeAlso prov:wasDerivedFrom` |

### Object properties

| Current | Proposed | Reason | Mismatch / note |
|---|---|---|---|
| `fhkb:hasSex` | keep own | Sex, not gender | closeMatch Wikidata P21 ("sex or gender") |
| `fhkb:hasFather` | keep own, `⊑ schema:parent` | Asserted role; shapes check it; schema.org has no `father` | Records GEDCOM `HUSB` as parent; closeMatch P22 |
| `fhkb:hasMother` | keep own, `⊑ schema:parent` | As father | closeMatch P25 |
| `fhkb:isFatherOf`, `fhkb:isMotherOf` | keep own, `⊑ schema:children` | Inverses used by chains | |
| `fhkb:hasParent` | `schema:parent` | Same meaning: a recorded parent | Neither says biological; KIN does (closeMatch only) |
| `fhkb:isParentOf` | `schema:children` | Same meaning | We state `owl:inverseOf schema:parent`; schema.org does not; closeMatch P40 |
| `fhkb:hasAncestor`, `fhkb:isAncestorOf` | keep own; `schema:parent ⊑ kin:hasAncestor` | No published transitive ancestor | |
| `fhkb:hasGrandparent`, `fhkb:isGrandparentOf` | keep own | Chain; no schema.org term | KIN `isGrandparentOf` is biological |
| `fhkb:hasGrandfather`, `fhkb:isGrandfatherOf`, `fhkb:hasGrandmother`, `fhkb:isGrandmotherOf` | keep own | Chains | |
| `fhkb:hasGreatGrandparent`, `fhkb:isGreatGrandparentOf` | keep own | Chain | |
| `fhkb:hasSibling` | rename `kin:hasFullSibling`, `⊑ schema:sibling` | Guarded rule, full blood only | `schema:sibling`, `rel:siblingOf` and P3373 all include half siblings (question 4) |
| `fhkb:isSiblingOf` | drop | Inverse of a symmetric property; unused | |
| `fhkb:hasBrother`, `fhkb:hasSister` | rename `kin:hasFullBrother`, `kin:hasFullSister` | As full sibling | |
| `fhkb:isBrotherOf`, `fhkb:isSisterOf` | rename `kin:isFullBrotherOf`, `kin:isFullSisterOf` | | |
| `fhkb:hasHalfSibling` | keep own, `⊑ schema:sibling` | Guarded rule | closeMatch KIN `isHalfSiblingOf` |
| `fhkb:isHalfSiblingOf` | drop | As `isSiblingOf` | |
| `fhkb:hasHalfBrother`, `fhkb:isHalfBrotherOf`, `fhkb:hasHalfSister`, `fhkb:isHalfSisterOf` | keep own | | |
| `fhkb:hasUncle`, `fhkb:isUncleOf`, `fhkb:hasAunt`, `fhkb:isAuntOf` | keep own | Chains through full siblings | KIN splits maternal/paternal |
| `fhkb:hasFirstCousin` | keep own | Chain through full siblings | KIN `isCousinOf` includes half cousins |
| `fhkb:isFirstCousinOf` | drop | Inverse of a symmetric property; unused | |
| `fhkb:hasSpouse` | `schema:spouse` | Same meaning | We state it symmetric; no dates (they sit on the couple node); written for every two-partner `FAM` (question 6); closeMatch P26 |
| `fhkb:hasPartner` | keep own | Couple node to person | closeMatch `bio:partner` |
| `fhkb:hasNieceOrNephew`, `fhkb:hasAuntOrUncle` | keep own | Chains | |
| `fhkb:hasGreatAuntOrUncle`, `fhkb:hasGrandNieceOrNephew` | keep own | Chains | |
| `fhkb:hasSecondCousin`, `fhkb:hasThirdCousin` | keep own | Chains | |
| `fhkb:hasFirstCousinOnceRemoved`, `fhkb:hasSecondCousinOnceRemoved` | keep own | Chains | |
| `fhkb:hasParentInLaw`, `fhkb:hasChildInLaw`, `fhkb:hasSiblingInLaw` | keep own | Chains through `schema:spouse` | |

### Application terms that touch instance data

| Current | Proposed | Note |
|---|---|---|
| `app:Retraction` | keep | Reified `rdf:predicate`/`rdf:object` values are rewritten; node IRIs rehashed |
| `app:kinship`, `app:isKin` | keep | The walker reads `schema:parent`, `schema:spouse` and `kin:hasSex` instead |
| `app:traversalProperty`, `yearProperty`, `placeProperty`, `dateProperty`, `nameProperty`, `surnameProperty` | keep | Values in `vocabulary.ttl` are rewritten; some become `schema:` terms |
| `app:walkDirection`, `walkDepth`, `recordKind`, `stopWord`, `heading` | keep | Not on instance data; unchanged |
| `id/`, `edit/`, `vocab/`, `shapes/`, `profile/` namespaces | keep | Person IRIs do not change |

## 5. Recommendation

Adopt **option (b)**.

**Cut line.** Reuse a published term when (1) its meaning matches what the
importer records, (2) using it adds no non-RL or contradicting axioms, and
(3) its IRI resolves under a stable host. That gives schema.org for
`Person`, names, birth and death places, exact birth and death dates,
`parent`, `children`,
`sibling` (as the superproperty only) and `spouse`. Everything else stays
own: parentage by role, ancestry, full and half siblings, every chain, sex,
the couple node and its marriage fields, GEDCOM bookkeeping, recorded date
phrases and derived years. KIN, Wikidata, RELATIONSHIP and BIO become `skos:closeMatch` targets.

**Own namespace.** `https://w3id.org/family-graph/kin/`, prefix `kin:`, file
`ontology/kin.ttl`, title "Family Graph kinship terms". The acronym KIN is
also used by the GA4GH ontology; their IRIs are under
`purl.org/ga4gh/kin.owl#` with `KIN_` ids, so there is no clash in IRIs.

**Axioms about schema.org terms** go in their own file,
`ontology/align.ttl`, so readers see which statements are ours:

```turtle
schema:children owl:inverseOf schema:parent .
schema:spouse a owl:SymmetricProperty .
schema:parent rdfs:subPropertyOf kin:hasAncestor .
kin:hasFather rdfs:subPropertyOf schema:parent .
kin:hasFullSibling rdfs:subPropertyOf schema:sibling .
kin:hasHalfSibling rdfs:subPropertyOf schema:sibling .
kin:Man rdfs:subClassOf schema:Person .
```

All of these are OWL 2 RL. Do not `owl:imports` schema.org; its file adds no
entailments and is large.

**Dates.** A recorded GEDCOM date phrase always goes in
`kin:birthDatePhrase` or `kin:deathDatePhrase`, unchanged, so nothing is
lost. `schema:birthDate` and `schema:deathDate` are written only when the
phrase gives an exact Gregorian date, and with the most precise type the
phrase supports exactly:

| Recorded phrase | `schema:birthDate` | `kin:birthYear` |
|---|---|---|
| `12 MAR 1841` | `"1841-03-12"^^xsd:date` | 1841 |
| `MAR 1841` | `"1841-03"^^xsd:gYearMonth` | 1841 |
| `1841` | `"1841"^^xsd:gYear` | 1841 |
| `ABT 1850`, `EST 1850`, `CAL 1850`, `BEF 1850`, `AFT 1850` | none | 1850 |
| `BET 1840 AND 1845`, `FROM 1840 TO 1845` | none | as today's year rule |
| `@#DJULIAN@ 1750`, dual years such as `1750/51`, free text | none | as today's year rule |

`kin:birthYear` and `kin:deathYear` keep the current extraction rule and stay
the properties for comparing years. SHACL gains a datatype check on
`schema:birthDate`/`schema:deathDate` (one of the three types). The
"presumed living" rule reads `kin:deathDatePhrase` and `kin:deathYear`.
Marriage dates are unchanged: `kin:marriageDate` and `kin:marriageYear`.

**Migration plan (outline).** Do it as a rename plus the date split above,
with no other change in behaviour, so the eval measures only that.

1. Write the mapping as one table (old IRI → new IRI) in a script.
2. Rewrite at the RDF level, not with `sed`: parse, map every subject,
   predicate and object, including `rdf:predicate`/`rdf:object` in
   retractions, and rehash retraction nodes. Split each `fhkb:birthDate` and
   `fhkb:deathDate` into the phrase and, when exact, the `schema:` date; a
   retracted date becomes retractions of both. Apply to `ontology/*.ttl`,
   `sample-data/family.ttl` (then regenerate with
   `scripts/make_sample_data.py` and check they match), `user-data/`, and the
   maintainer's private data sets (`base.ttl`, then `edits.ttl`). Rebuild
   `derived.ttl` with `familykg materialize`.
3. Rewrite prefixed names in `pipeline.py`, `rag/examples/*.rq`,
   `questions.json`, `.cursor/` rules, README and the web ask view. Parse
   every rewritten query.
4. Teach `tbox.py` to read `kin.ttl` and `align.ttl` and to print `schema:`
   and `kin:` prefixes, with our own comments on the reused terms. The GEDCOM
   importer and the edit form write the phrase, the exact date when there is
   one, and the year.
5. Check: `pytest`; SHACL over every data set (same violation count as
   before); `derived.ttl` triple counts per mapped predicate equal before and
   after, apart from the dropped inverses and the new `schema:` triples;
   `test_eval_set.py`; then a live `familykg eval` against the 35/35
   baseline. Read any failure for prefix mix-ups before changing the prompt.
6. Register the w3id redirect only after the above passes.

There is no import support for the old `fhkb:` namespace, not even for one
release. Garth is the only user, and the script rewrites his data sets
directly, so nothing needs to read the old namespace afterwards. A Turtle
file in the old namespace is refused on import, because it has no
`schema:Person`; it is never loaded half-mapped.

## 6. Questions and decisions

Garth decided on 2026-12-16. All recommendations are accepted except
questions 3 and 7.

1. **Accept the cut line in section 5?** Recommended: yes.
2. **Namespace `https://w3id.org/family-graph/kin/`, prefix `kin:`?**
   Recommended: yes, with the title "Family Graph kinship terms" to keep it
   apart from GA4GH KIN.
3. **What goes in `schema:birthDate`?** (a) The recorded GEDCOM phrase as a
   plain string, as now; or (b) only ISO dates, with the phrase in an own
   property. Recommended: (a). It keeps one property per fact and loses
   nothing; schema.org's conformance note tolerates imperfect values;
   `kin:birthYear` stays for comparisons. Revisit if data is published for
   schema.org consumers.
   **Decision: (b).** `schema:birthDate` and `schema:deathDate` hold only
   valid `xsd:date`, `xsd:gYearMonth` or `xsd:gYear` values; the phrase goes
   in `kin:birthDatePhrase` and `kin:deathDatePhrase`. See "Dates" in
   section 5.
4. **Rename `hasSibling`, `hasBrother`, `hasSister` to `hasFullSibling`,
   `hasFullBrother`, `hasFullSister`?** Recommended: yes. Once
   `schema:sibling` means "any sibling", a bare `hasSibling` invites the
   model to use it for half siblings.
5. **Put the axioms about schema.org terms in a separate `align.ttl`?**
   Recommended: yes.
6. **The couple node.** Every GEDCOM `FAM` with two partners becomes a
   `Marriage` and a spouse link, even without a `MARR` event; GEDCOM 7 says
   a `FAM` may also be cohabitation, fostering or adoption. Change this in
   the same migration? Recommended: no. Keep the migration a pure rename,
   then decide separately whether to add `kin:Couple` with `kin:Marriage`
   only when `MARR` exists.
7. **Read old `fhkb:` Turtle on import for one release?** Recommended: yes.
   **Decision: no.** Garth is the only user; the migration script rewrites
   his data sets directly. Step 5 of the earlier plan was removed.
8. **Mappings to KIN, Wikidata, RELATIONSHIP and BIO as `skos:closeMatch`
   in `align.ttl` (not SSSOM yet)?** Recommended: yes; move the existing
   ones out of `profile.ttl` and drop those that become identities.

## 7. Sources

Checked on 2026-12-16.

- [FHKB tutorial](https://oboacademy.github.io/obook/tutorial/fhkb/) —
  [0.1 Licencing](https://oboacademy.github.io/obook/tutorial/fhkb/#01-licencing)
  gives CC BY-SA 3.0. Search the page for "SROIQ(D)" for the expressivity
  at each stage. [5.4](https://oboacademy.github.io/obook/tutorial/fhkb/#54-half-siblings)
  on half siblings.
- [FHKB chapter 5 file](https://oboacademy.github.io/obook/resources/fhkb/fhkb_chapter_5.owl) —
  `ontologyIRI`, the `Import` from `mowl-power.cs.man.ac.uk`, and
  `hasSibling` declared symmetric and transitive. Swap the number for
  chapters 2–10; chapter 1 returns 404.
- [FHKB original host](http://owl.cs.manchester.ac.uk/tutorials/fhkbtutorial/) —
  HTTP redirects to a talks page; the HTTPS form fails the certificate name
  check.
- [schema.org terms of service](https://schema.org/docs/terms.html) —
  "Creative Commons Attribution-ShareAlike License (version 3.0)".
- [schema.org data model](https://schema.org/docs/datamodel.html) — the
  "Conformance" section: text is accepted where a `Place` or other type is
  expected; ranges and domains are "includes", not RDFS.
- [schema:parent](https://schema.org/parent),
  [schema:children](https://schema.org/children),
  [schema:sibling](https://schema.org/sibling),
  [schema:spouse](https://schema.org/spouse),
  [schema:birthDate](https://schema.org/birthDate),
  [schema:birthPlace](https://schema.org/birthPlace),
  [schema:givenName](https://schema.org/givenName),
  [schema:gender](https://schema.org/gender),
  [schema:honorificSuffix](https://schema.org/honorificSuffix) — expected
  types and wording; none mentions half siblings, marriage dates or inverses.
- [schema.org current release, Turtle](https://schema.org/version/latest/schemaorg-current-https.ttl) —
  confirms no `father`, `mother`, `ancestor` or marriage class, and no
  `schema:inverseOf` on `parent`.
- [GA4GH KIN repository](https://github.com/ga4gh/pedigree_family_history_terminology) —
  README "pre-alpha" note; Apache-2.0; `mappings/` folder.
- [KIN ontology file](http://purl.org/ga4gh/kin.owl) — OWL functional
  syntax. Look for `TransitiveObjectProperty(…KIN_008)`, the
  `EquivalentClasses` axioms for `KIN_993`/`KIN_994`/`KIN_997`, and the
  chains built on `KIN_003` (biological parent).
- [KIN documentation](https://pedigree.readthedocs.io/en/latest/kin.html) —
  the note about migrating KIN to the Relations Ontology.
- [OWL 2 Profiles, OWL 2 RL](https://www.w3.org/TR/owl2-profiles/#OWL_2_RL) —
  `equivClassExpression` allows only classes, intersections and `hasValue`.
- [reasonable](https://github.com/gtfierro/reasonable) — the rule table in
  the README (`prp-spo1`, `prp-inv1`, `prp-symp`, `cls-hv1` yes; `prp-spo2`
  now enabled); [PyPI](https://pypi.org/project/reasonable/) for 0.4.4 and
  the 0.5.0 alphas.
- [Wikidata P3373 sibling](https://www.wikidata.org/wiki/Property:P3373) —
  "at least one common parent … including half-siblings".
  [P1038 relative](https://www.wikidata.org/wiki/Property:P1038) — qualified
  with P1039. [P22 father](https://www.wikidata.org/wiki/Property:P22).
- [Wikidata copyright](https://www.wikidata.org/wiki/Wikidata:Copyright) —
  structured data, including properties, is CC0.
- [RELATIONSHIP](https://vocab.org/relationship/) — history ends 2010;
  `siblingOf` is "one or both parents in common".
  [Its RDF](https://vocab.org/relationship/rel-vocab-20100607.rdf) — each
  property is `rdfs:subPropertyOf owl:differentFrom` and `foaf:knows`.
- [BIO](https://vocab.org/bio/) — `Birth`, `Death`, `Marriage` events and
  the change history. [Its RDF](https://vocab.org/bio/schema.rdf) — the
  CC BY 1.0 licence triple and `bio:father` as a functional subproperty of
  `rel:childOf`.
- [FOAF 0.99](https://xmlns.com/foaf/spec/) — dated 14 January 2014; licence
  line near the top.
- [GEDCOM X](https://github.com/FamilySearch/gedcomx) — Apache-2.0; the
  [relationship types](https://github.com/FamilySearch/gedcomx/blob/master/specifications/relationship-types-specification.md)
  (`Couple`, `ParentChild`). The specs define XML and JSON, not RDF.
- [GEDCOM 7, FAM record](https://gedcom.io/specifications/FamilySearchGEDCOMv7.html#FAMILY_RECORD) —
  a `FAM` "may also be used for … cohabitation, fostering, adoption".
  [Date values](https://gedcom.io/specifications/FamilySearchGEDCOMv7.html#DATE_VALUE)
  for `ABT`, `BET … AND`. [Name parts](https://gedcom.io/specifications/FamilySearchGEDCOMv7.html#PERSONAL_NAME_STRUCTURE)
  for `NSFX`.
- [SEMIC Core Person 2.1.1](https://semiceu.github.io/Core-Person-Vocabulary/releases/2.1.1/) —
  property list (date and place of birth and death, sex, gender) and its
  reuse of `foaf:givenName`.
- [PROV-O](https://www.w3.org/TR/prov-o/), [OWL-Time](https://www.w3.org/TR/owl-time/),
  [CIDOC CRM E67 Birth](http://www.cidoc-crm.org/cidoc-crm/E67_Birth) — for
  a later event model, not this decision.
