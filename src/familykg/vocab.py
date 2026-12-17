"""The kinship vocabulary as domain objects.

This module is a repository. It reads ontology/vocabulary.ttl and returns
Concept and Vocabulary objects. How a concept routes to a query comes from the
app: properties declared in ontology/app.ttl, read here as plain graph edges.
Nothing in this module writes a prompt or talks to a model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, SKOS

from familykg.ns import KIN, SCHEMA
from familykg.paths import repo_root, vocabulary_path

APP = Namespace("https://w3id.org/family-graph/app/")
GIVEN_NAMES = URIRef("https://w3id.org/family-graph/vocab/givenNames")
QUESTION_WORDS = URIRef("https://w3id.org/family-graph/vocab/questionWords")
_PROPERTY_NAMESPACES = (("kin", KIN), ("schema", SCHEMA))

WALK_DIRECTIONS = frozenset({"up", "down", "both", "spouse", "sibling", "family", "roster", "pair", "none"})
WALK_DEPTHS = frozenset({"one", "all"})
RECORD_KINDS = frozenset({"birth", "death", "marriage"})

_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?", re.IGNORECASE)
_ARTICLE = re.compile(r"^(?:the|a|an|all|any|my)\s+")


class VocabularyError(ValueError):
    """The vocabulary file declares something the application cannot route."""


def label_key(text: str) -> str:
    """Case, hyphen, spacing, and leading-article insensitive form of a label."""
    folded = re.sub(r"\s+", " ", text.strip().casefold().replace("-", " ")).strip()
    return _ARTICLE.sub("", folded)


@dataclass(frozen=True)
class Concept:
    pref: str
    alts: tuple[str, ...]
    definition: str
    scope: str
    walk_direction: str | None = None
    walk_depth: str | None = None
    traversal: tuple[str, ...] = ()
    record: str | None = None
    year_property: str | None = None
    place_property: str | None = None
    date_property: str | None = None
    name_properties: tuple[str, ...] = ()
    surname_property: str | None = None
    narrower: tuple[str, ...] = ()
    heading: str | None = None

    @property
    def labels(self) -> tuple[str, ...]:
        return (self.pref, *self.alts)

    @property
    def routable(self) -> bool:
        """True when the compiler can do something with this concept."""
        return bool(self.walk_direction or self.record or self.name_properties)


@dataclass(frozen=True)
class Vocabulary:
    concepts: tuple[Concept, ...]
    stop_words: frozenset[str] = frozenset()

    def by_label(self, label: str) -> Concept | None:
        key = label_key(label)
        if not key:
            return None
        for concept in self.concepts:
            if any(label_key(name) == key for name in concept.labels):
                return concept
        return None

    def by_pref(self, pref: str) -> Concept | None:
        for concept in self.concepts:
            if concept.pref == pref:
                return concept
        return None

    def narrower_of(self, concept: Concept) -> tuple[Concept, ...]:
        found = (self.by_pref(pref) for pref in concept.narrower)
        return tuple(item for item in found if item is not None)

    def label_words(self) -> frozenset[str]:
        """Every word that appears in a preferred or alternate label."""
        words: set[str] = set()
        for concept in self.concepts:
            for label in concept.labels:
                words.update(word.casefold() for word in _WORD.findall(label))
        return frozenset(words)


def load_vocabulary(root=None) -> Vocabulary:
    return _load(str((root or repo_root()).resolve()))


@lru_cache(maxsize=4)
def _load(root: str) -> Vocabulary:
    graph = _vocabulary_graph(root)
    pref_of = {
        subject: str(pref)
        for subject, pref in graph.subject_objects(SKOS.prefLabel)
        if isinstance(subject, URIRef) and isinstance(pref, Literal)
    }
    concepts: list[Concept] = []
    for subject in graph.subjects(RDF.type, SKOS.Concept):
        if not isinstance(subject, URIRef) or subject not in pref_of:
            continue
        if (subject, SKOS.inScheme, GIVEN_NAMES) in graph:
            continue
        definition = graph.value(subject, SKOS.definition)
        scope = graph.value(subject, SKOS.scopeNote)
        concepts.append(
            Concept(
                pref=pref_of[subject],
                alts=tuple(sorted({str(alt) for alt in graph.objects(subject, SKOS.altLabel)})),
                definition=str(definition) if definition else "",
                scope=str(scope) if scope else "",
                walk_direction=_choice(graph, subject, APP.walkDirection, WALK_DIRECTIONS),
                walk_depth=_choice(graph, subject, APP.walkDepth, WALK_DEPTHS),
                traversal=_properties(graph, subject, APP.traversalProperty),
                record=_choice(graph, subject, APP.recordKind, RECORD_KINDS),
                year_property=_property(graph, subject, APP.yearProperty),
                place_property=_property(graph, subject, APP.placeProperty),
                date_property=_property(graph, subject, APP.dateProperty),
                name_properties=_properties(graph, subject, APP.nameProperty),
                surname_property=_property(graph, subject, APP.surnameProperty),
                heading=_text(graph, subject, APP.heading),
                narrower=tuple(
                    sorted(pref_of[item] for item in graph.objects(subject, SKOS.narrower) if item in pref_of)
                ),
            )
        )
    concepts.sort(key=lambda concept: concept.pref)
    stop = frozenset(
        str(word).casefold()
        for scheme in (QUESTION_WORDS,)
        for word in graph.objects(scheme, APP.stopWord)
    )
    return Vocabulary(tuple(concepts), stop)


def given_name_groups(root=None) -> tuple[frozenset[str], ...]:
    graph = _vocabulary_graph(str((root or repo_root()).resolve()))
    groups: list[frozenset[str]] = []
    for concept in graph.subjects(SKOS.inScheme, GIVEN_NAMES):
        names = set()
        pref = graph.value(concept, SKOS.prefLabel)
        if pref:
            names.add(str(pref).casefold())
        for alt in graph.objects(concept, SKOS.altLabel):
            names.add(str(alt).casefold())
        if len(names) >= 2:
            groups.append(frozenset(names))
    return tuple(groups)


@lru_cache(maxsize=4)
def _vocabulary_graph(root: str) -> Graph:
    graph = Graph()
    graph.parse(vocabulary_path(Path(root)), format="turtle")
    return graph


def _choice(graph: Graph, subject: URIRef, predicate: URIRef, allowed: frozenset[str]) -> str | None:
    value = graph.value(subject, predicate)
    if value is None:
        return None
    text = str(value).strip().casefold()
    if text not in allowed:
        raise VocabularyError(f"{subject} has {predicate.rsplit('/', 1)[-1]} {text!r}; expected one of {sorted(allowed)}.")
    return text


def _text(graph: Graph, subject: URIRef, predicate: URIRef) -> str | None:
    value = graph.value(subject, predicate)
    return str(value).strip() or None if value is not None else None


def _property(graph: Graph, subject: URIRef, predicate: URIRef) -> str | None:
    found = _properties(graph, subject, predicate)
    return found[0] if found else None


def _properties(graph: Graph, subject: URIRef, predicate: URIRef) -> tuple[str, ...]:
    """Prefixed names (``kin:hasFather``, ``schema:parent``) of the properties a concept names."""
    names: list[str] = []
    for item in graph.objects(subject, predicate):
        text = str(item)
        for prefix, namespace in _PROPERTY_NAMESPACES:
            if text.startswith(str(namespace)):
                names.append(f"{prefix}:{text[len(str(namespace)) :]}")
                break
        else:
            raise VocabularyError(f"{subject} points {predicate.rsplit('/', 1)[-1]} at {text}, which is not a kin: or schema: term.")
    return tuple(sorted(names))
