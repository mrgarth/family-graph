"""Hand edits to people, kept as a patch on the imported base facts.

``edits.ttl`` in the data folder holds

- added triples, exactly as they should appear in the graph, and
- retractions: one ``app:Retraction`` per base triple to drop, written as a
  standard RDF reification (``rdf:subject``, ``rdf:predicate``, ``rdf:object``).

The effective base is ``(base − retractions) ∪ additions`` (``familykg.facts``).
Imports replace ``base.ttl`` and never touch ``edits.ttl``, so an edit to a
GEDCOM fact keeps applying after the same GEDCOM is imported again.

Saving a person compares the form with the person's current record and turns
each difference into the smallest patch: removing a value that only exists in
the edits drops that addition; removing a base value adds a retraction; adding
back a retracted value drops the retraction.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

from familykg.backup import backup_file
from familykg.facts import RETRACTION, Layers, load_layers
from familykg.gedcom_import import exact_date, extract_year
from familykg.ns import EDIT, KIN, PERSON, SCHEMA
from familykg.paths import data_dir, edits_path, repo_root
from familykg.shapes import Violation, validate
from familykg.turtle_io import bind_prefixes, turtle_text

HEADER = """\
# Hand edits. Written by the Edit tab; imports never overwrite this file.
# Plain triples are additions. Each app:Retraction names one imported base
# triple (rdf:subject / rdf:predicate / rdf:object) that no longer applies.
# Effective facts = (base.ttl - retractions) + additions."""

TEXT_FIELDS = {
    "label": RDFS.label,
    "givenName": SCHEMA.givenName,
    "familyName": SCHEMA.familyName,
    "birthDate": KIN.birthDatePhrase,
    "birthPlace": SCHEMA.birthPlace,
    "deathDate": KIN.deathDatePhrase,
    "deathPlace": SCHEMA.deathPlace,
}
YEAR_FIELDS = {"birthDate": KIN.birthYear, "deathDate": KIN.deathYear}
# The exact schema.org date, written only when the phrase is an exact date (D37).
EXACT_DATE_FIELDS = {"birthDate": SCHEMA.birthDate, "deathDate": SCHEMA.deathDate}
SEX_TYPES = {"male": (KIN.male, KIN.Man), "female": (KIN.female, KIN.Woman)}

# Predicates on the person that the form owns. Anything else (gedcomId, notes,
# provenance) is left as it is.
OWNED = {
    *TEXT_FIELDS.values(),
    *YEAR_FIELDS.values(),
    *EXACT_DATE_FIELDS.values(),
    KIN.hasSex,
    KIN.hasFather,
    KIN.hasMother,
    SCHEMA.alternateName,
}


class EditError(ValueError):
    """The edit is not valid. ``violations`` lists SHACL results when there are any."""

    def __init__(self, message: str, violations: list[Violation] | None = None):
        super().__init__(message)
        self.violations = violations or []


@dataclass
class PersonForm:
    id: str | None = None
    label: str = ""
    givenName: str = ""
    familyName: str = ""
    sex: str | None = None
    birthDate: str = ""
    birthPlace: str = ""
    deathDate: str = ""
    deathPlace: str = ""
    father: str | None = None
    mother: str | None = None
    spouses: list[str] = field(default_factory=list)
    alsoKnownAs: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict) -> "PersonForm":
        def text(key: str) -> str:
            return str(raw.get(key) or "").strip()

        def iri(key: str) -> str | None:
            value = text(key)
            return value or None

        return cls(
            id=iri("id"),
            label=text("label"),
            givenName=text("givenName"),
            familyName=text("familyName"),
            sex=(text("sex").lower() or None),
            birthDate=text("birthDate"),
            birthPlace=text("birthPlace"),
            deathDate=text("deathDate"),
            deathPlace=text("deathPlace"),
            father=iri("father"),
            mother=iri("mother"),
            spouses=[str(s).strip() for s in raw.get("spouses") or [] if str(s).strip()],
            alsoKnownAs=[str(s).strip() for s in raw.get("alsoKnownAs") or [] if str(s).strip()],
        )


def _text(graph: Graph, subject: URIRef, predicate: URIRef) -> str:
    value = graph.value(subject, predicate)
    return str(value) if value is not None else ""


def spouses_of(graph: Graph, person: URIRef) -> list[URIRef]:
    found = {o for o in graph.objects(person, SCHEMA.spouse) if isinstance(o, URIRef)}
    found |= {s for s in graph.subjects(SCHEMA.spouse, person) if isinstance(s, URIRef)}
    found.discard(person)
    return sorted(found, key=str)


def read_person(graph: Graph, person: URIRef) -> dict:
    """The form fields for one person, read from an effective base graph."""
    sex_node = graph.value(person, KIN.hasSex)
    sex = "male" if sex_node == KIN.male else "female" if sex_node == KIN.female else None
    father = graph.value(person, KIN.hasFather)
    mother = graph.value(person, KIN.hasMother)
    return {
        "id": str(person),
        "label": _text(graph, person, RDFS.label),
        "givenName": _text(graph, person, SCHEMA.givenName),
        "familyName": _text(graph, person, SCHEMA.familyName),
        "sex": sex,
        "birthDate": _text(graph, person, KIN.birthDatePhrase),
        "birthPlace": _text(graph, person, SCHEMA.birthPlace),
        "deathDate": _text(graph, person, KIN.deathDatePhrase),
        "deathPlace": _text(graph, person, SCHEMA.deathPlace),
        "father": str(father) if isinstance(father, URIRef) else None,
        "mother": str(mother) if isinstance(mother, URIRef) else None,
        "spouses": [str(s) for s in spouses_of(graph, person)],
        "alsoKnownAs": sorted(str(a) for a in graph.objects(person, SCHEMA.alternateName)),
    }


def default_label(form: PersonForm) -> str:
    name = " ".join(part for part in (form.givenName, form.familyName) if part).strip()
    born = extract_year(form.birthDate)
    if not name:
        return ""
    return f"{name} ({born})" if born else name


def _literal(value: str | int) -> Literal:
    return Literal(value, datatype=XSD.integer) if isinstance(value, int) else Literal(value)


def _desired(form: PersonForm, person: URIRef) -> set[tuple]:
    triples: set[tuple] = set()
    values = {
        "label": form.label or default_label(form),
        "givenName": form.givenName,
        "familyName": form.familyName,
        "birthDate": form.birthDate,
        "birthPlace": form.birthPlace,
        "deathDate": form.deathDate,
        "deathPlace": form.deathPlace,
    }
    for key, predicate in TEXT_FIELDS.items():
        if values[key]:
            triples.add((person, predicate, _literal(values[key])))
    for key, predicate in YEAR_FIELDS.items():
        year = extract_year(values[key])
        if year is not None:
            triples.add((person, predicate, _literal(year)))
    for key, predicate in EXACT_DATE_FIELDS.items():
        exact = exact_date(values[key])
        if exact is not None:
            triples.add((person, predicate, exact))
    if form.sex in SEX_TYPES:
        triples.add((person, KIN.hasSex, SEX_TYPES[form.sex][0]))
    if form.father:
        triples.add((person, KIN.hasFather, URIRef(form.father)))
    if form.mother:
        triples.add((person, KIN.hasMother, URIRef(form.mother)))
    for alias in form.alsoKnownAs:
        triples.add((person, SCHEMA.alternateName, _literal(alias)))
    return triples


class Patch:
    """Adds and removes triples against Layers, keeping the patch minimal."""

    def __init__(self, layers: Layers):
        self.layers = layers

    def add(self, triple: tuple) -> None:
        if triple in self.layers.retractions:
            del self.layers.retractions[triple]
        elif triple not in self.layers.base:
            self.layers.additions.add(triple)

    def remove(self, triple: tuple) -> None:
        if triple in self.layers.additions:
            self.layers.additions.remove(triple)
        if triple in self.layers.base and triple not in self.layers.retractions:
            self.layers.retractions[triple] = _retraction_node(triple)

    def remove_subject(self, subject: URIRef, graph: Graph) -> None:
        for triple in list(graph.triples((subject, None, None))):
            self.remove(triple)


def _retraction_node(triple: tuple) -> URIRef:
    digest = hashlib.sha1(" ".join(term.n3() for term in triple).encode("utf-8")).hexdigest()[:16]
    return EDIT[f"retraction-{digest}"]


def edits_graph(layers: Layers) -> Graph:
    graph = Graph()
    bind_prefixes(graph)
    graph += layers.additions
    for (s, p, o), node in layers.retractions.items():
        graph.add((node, RDF.type, RETRACTION))
        graph.add((node, RDF.subject, s))
        graph.add((node, RDF.predicate, p))
        graph.add((node, RDF.object, o))
    return graph


def _marriages_between(graph: Graph, left: URIRef, right: URIRef) -> list[URIRef]:
    return [
        node
        for node in graph.subjects(KIN.hasPartner, left)
        if isinstance(node, URIRef) and (node, KIN.hasPartner, right) in graph
    ]


def new_person_iri() -> URIRef:
    return PERSON[f"P{uuid.uuid4().hex[:12]}"]


@dataclass
class SaveResult:
    person: URIRef
    added: int
    removed: int
    violations: list[Violation]


def apply_person_edit(form: PersonForm, data: Path | None = None, root: Path | None = None, *, dry_run: bool = False) -> SaveResult:
    """Validate and write one person's edit. Raises EditError on invalid input."""
    data = data or data_dir()
    layers = load_layers(data)
    before = layers.effective()
    person = URIRef(form.id) if form.id else new_person_iri()
    creating = form.id is None
    if not creating and (person, RDF.type, SCHEMA.Person) not in before:
        raise EditError(f"No person {person} in the graph.")
    if not (form.label or default_label(form)):
        raise EditError("A person needs a name: fill in a given name, a family name or a display name.")
    if form.sex not in (None, "male", "female"):
        raise EditError("Sex must be male, female or left empty.")
    for other in [form.father, form.mother, *form.spouses]:
        if other and (URIRef(other), RDF.type, SCHEMA.Person) not in before:
            raise EditError(f"{other} is not a person in the graph.")

    patch = Patch(layers)
    added = removed = 0

    # Types every person carries; the sex type follows the sex field.
    for triple in ((person, RDF.type, SCHEMA.Person), (person, RDF.type, OWL.NamedIndividual)):
        if triple not in before:
            patch.add(triple)
            added += 1
    for sex, (_, sex_type) in SEX_TYPES.items():
        triple = (person, RDF.type, sex_type)
        if form.sex == sex and triple not in before:
            patch.add(triple)
            added += 1
        elif form.sex != sex and triple in before:
            patch.remove(triple)
            removed += 1

    current = {t for t in before.triples((person, None, None)) if t[1] in OWNED}
    desired = _desired(form, person)
    for triple in current - desired:
        patch.remove(triple)
        removed += 1
    for triple in desired - current:
        patch.add(triple)
        added += 1

    # Spouses: a schema:spouse link in either direction, plus the marriage node.
    now = set(spouses_of(before, person))
    wanted = {URIRef(s) for s in form.spouses}
    wanted.discard(person)
    label = form.label or default_label(form)
    for gone in now - wanted:
        for triple in ((person, SCHEMA.spouse, gone), (gone, SCHEMA.spouse, person)):
            if triple in before:
                patch.remove(triple)
                removed += 1
        for node in _marriages_between(before, person, gone):
            patch.remove_subject(node, before)
            removed += 1
    for new in wanted - now:
        patch.add((person, SCHEMA.spouse, new))
        marriage = PERSON[f"M{uuid.uuid4().hex[:12]}"]
        other = before.value(new, RDFS.label)
        for triple in (
            (marriage, RDF.type, KIN.Marriage),
            (marriage, RDFS.label, Literal(f"{label} and {other or new}")),
            (marriage, KIN.hasPartner, person),
            (marriage, KIN.hasPartner, new),
        ):
            patch.add(triple)
        added += 1

    after = layers.effective()
    focus = {person, *wanted, *(URIRef(x) for x in (form.father, form.mother) if x)}
    focus |= {node for other in wanted for node in _marriages_between(after, person, other)}
    violations = validate(after, root or repo_root(), focus=focus)
    if violations:
        raise EditError("The edit breaks the shapes in ontology/shapes.ttl.", violations)
    if not dry_run:
        write_edits(layers, data)
    return SaveResult(person, added, removed, [])


def delete_person(person_id: str, data: Path | None = None) -> int:
    """Remove a person: every triple about them, links to them, and their marriages."""
    data = data or data_dir()
    layers = load_layers(data)
    before = layers.effective()
    person = URIRef(person_id)
    if (person, RDF.type, SCHEMA.Person) not in before:
        raise EditError(f"No person {person} in the graph.")
    patch = Patch(layers)
    removed = 0
    for node in list(before.subjects(KIN.hasPartner, person)):
        patch.remove_subject(node, before)
        removed += 1
    for triple in list(before.triples((person, None, None))) + list(before.triples((None, None, person))):
        patch.remove(triple)
        removed += 1
    write_edits(layers, data)
    return removed


def write_edits(layers: Layers, data: Path) -> Path:
    path = edits_path(data)
    backup_file(path, data)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".ttl.tmp")
    tmp.write_text(turtle_text(edits_graph(layers), HEADER), encoding="utf-8")
    tmp.replace(path)
    return path
