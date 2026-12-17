"""The ontology and vocabulary, summarised for the text-to-SPARQL prompt.

Read with SPARQL from ontology/kin.ttl, ontology/align.ttl and
ontology/vocabulary.ttl, so the prompt follows the ontology: add a property, a
comment or a chain there and the model sees it on the next question. Terms are
printed with the two prefixes the data uses, schema: and kin:; align.ttl gives
the schema.org terms our own labels and comments.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from familykg.ns import KIN, SCHEMA
from familykg.paths import ontology_paths, repo_root, vocabulary_path


def _q(graph: Graph, query: str) -> list:
    return list(graph.query(query, initNs={"owl": OWL, "rdfs": RDFS, "rdf": RDF, "kin": KIN, "schema": SCHEMA, "skos": "http://www.w3.org/2004/02/skos/core#"}))


def _short(term) -> str:
    text = str(term)
    for prefix, ns in (("schema", str(SCHEMA)), ("kin", str(KIN)), ("xsd", "http://www.w3.org/2001/XMLSchema#"), ("rdfs", str(RDFS)), ("owl", str(OWL))):
        if text.startswith(ns):
            return f"{prefix}:{text[len(ns):]}"
    return f"<{text}>"


def _chains(graph: Graph, prop: URIRef) -> list[str]:
    found = []
    for head in graph.objects(prop, OWL.propertyChainAxiom):
        items = []
        node = head
        while node and node != RDF.nil:
            items.append(_short(graph.value(node, RDF.first)))
            node = graph.value(node, RDF.rest)
        found.append(" ∘ ".join(items))
    return found


@lru_cache(maxsize=2)
def tbox_summary(root: str | None = None) -> str:
    base = Path(root) if root else repo_root()
    graph = Graph()
    for path in ontology_paths(base):
        graph.parse(path, format="turtle")
    lines = [
        f"Prefixes: schema: <{SCHEMA}> for people, names, birth and death places, exact birth and death dates,",
        "parent, children, sibling (full or half) and spouse; kin: <" + str(KIN) + "> for every other term below.",
        "Use each term with the prefix shown; a schema: term never takes kin: and the other way round.",
        "",
        "Classes:",
    ]
    for cls, label, comment, parent in _q(
        graph,
        """SELECT ?c ?label ?comment ?parent WHERE {
             ?c a owl:Class . FILTER(isIRI(?c))
             OPTIONAL { ?c rdfs:label ?label } OPTIONAL { ?c rdfs:comment ?comment }
             OPTIONAL { ?c rdfs:subClassOf ?parent . FILTER(isIRI(?parent)) }
           } ORDER BY ?c""",
    ):
        extra = f" subClassOf {_short(parent)}" if parent else ""
        note = f" — {comment}" if comment else ""
        lines.append(f"- {_short(cls)} \"{label}\"{extra}{note}")
    lines.append("Individuals: kin:male, kin:female (values of kin:hasSex).")
    lines.append("")
    lines.append("Object properties (all materialized: inverses, transitivity, symmetry and chains are already asserted):")
    rows = _q(
        graph,
        """SELECT ?p ?label ?comment WHERE {
             ?p a owl:ObjectProperty . OPTIONAL { ?p rdfs:label ?label } OPTIONAL { ?p rdfs:comment ?comment }
           } ORDER BY ?p""",
    )
    for prop, label, comment in rows:
        parts = [f"- {_short(prop)} \"{label}\""]
        kinds = [k for k, t in (("transitive", OWL.TransitiveProperty), ("symmetric", OWL.SymmetricProperty)) if (prop, RDF.type, t) in graph]
        if kinds:
            parts.append(f"[{', '.join(kinds)}]")
        for pred, name in ((RDFS.domain, "domain"), (RDFS.range, "range"), (RDFS.subPropertyOf, "subPropertyOf"), (OWL.inverseOf, "inverseOf")):
            for value in graph.objects(prop, pred):
                if isinstance(value, URIRef):
                    parts.append(f"{name} {_short(value)}")
        for chain in _chains(graph, prop):
            parts.append(f"chain {chain}")
        if comment:
            parts.append(f"— {comment}")
        lines.append(" ".join(parts))
    lines.append("")
    lines.append("Datatype properties (on people unless noted):")
    for prop, label, comment, rng, dom in _q(
        graph,
        """SELECT ?p ?label ?comment ?range ?domain WHERE {
             ?p a owl:DatatypeProperty . OPTIONAL { ?p rdfs:label ?label } OPTIONAL { ?p rdfs:comment ?comment }
             OPTIONAL { ?p rdfs:range ?range } OPTIONAL { ?p rdfs:domain ?domain }
           } ORDER BY ?p""",
    ):
        parts = [f"- {_short(prop)} \"{label}\""]
        if rng:
            parts.append(f"range {_short(rng)}")
        if dom:
            parts.append(f"domain {_short(dom)}")
        if comment:
            parts.append(f"— {comment}")
        lines.append(" ".join(parts))
    lines.append("- rdfs:label: every person's display name, \"Given Family (birth year)\".")
    lines.append("- kin:marriageDate, kin:marriageYear, kin:marriagePlace sit on the kin:Marriage node, not on people.")
    return "\n".join(lines)


@lru_cache(maxsize=2)
def vocabulary_summary(root: str | None = None) -> str:
    base = Path(root) if root else repo_root()
    graph = Graph()
    graph.parse(vocabulary_path(base), format="turtle")
    concepts: dict[str, dict] = {}
    # GROUP_CONCAT over an OPTIONAL is unreliable in rdflib 7, so rows are grouped here.
    for pref, alt, definition, see in _q(
        graph,
        """SELECT ?pref ?alt ?def ?see WHERE {
             ?c a skos:Concept ; skos:prefLabel ?pref .
             FILTER NOT EXISTS { ?c skos:inScheme <https://w3id.org/family-graph/vocab/givenNames> }
             OPTIONAL { ?c skos:altLabel ?alt } OPTIONAL { ?c skos:definition ?def } OPTIONAL { ?c rdfs:seeAlso ?see }
           }""",
    ):
        item = concepts.setdefault(str(pref), {"alts": set(), "definition": "", "see": None})
        if alt:
            item["alts"].add(str(alt))
        if definition:
            item["definition"] = str(definition)
        if see:
            item["see"] = see
    lines = []
    for pref in sorted(concepts):
        item = concepts[pref]
        also = f" (also: {', '.join(sorted(item['alts']))})" if item["alts"] else ""
        prop = f" → {_short(item['see'])}" if item["see"] else ""
        lines.append(f"- {pref}{also}{prop}: {item['definition']}".rstrip())
    return "\n".join(lines)
