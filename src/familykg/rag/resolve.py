"""Entity resolution: find the people a question names, before any model runs.

An alias index is built from the graph: each person's label, given and
family names, first given name, nicknames (``schema:alternateName``) and the
given-name equivalents in the vocabulary (William = Bill). The question is
scanned for the longest aliases first. Words that are not covered and look
like names are then matched fuzzily against the aliases, so a misspelt name
still resolves. A year written next to a name ("Thomas (1876)", "Thomas born
1876") narrows the candidates by birth year.

A mention that matches several people is returned as ambiguous, with every
candidate, so the user can choose. A bare family name that matches several
people is a surname, not an ambiguous person ("the Quillfeathers").
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from rdflib import Graph, URIRef
from rdflib.namespace import RDF, RDFS

from familykg.kinship import GRAMMAR_WORDS
from familykg.ns import KIN, SCHEMA
from familykg.vocab import given_name_groups, load_vocabulary

FUZZY_THRESHOLD = 0.82
_QUESTION_WORDS = frozenset(
    """a an and any are as at be born by can child children cousin cousins
    did died do does died ever family for from had has have he her his how in
    is it many married me most of old older oldest on or people person she show
    tell than that the their them there they this to was were what when where
    which who whom whose why with year years youngest young living alive dead
    list name names related relation relationship same sibling siblings each
    both all every""".split()
)
_YEAR_NEAR = re.compile(r"^\s*(?:\(\s*(?:b\.?\s*|born\s+)?(\d{4})\s*\)|,?\s*(?:b\.|born(?:\s+in)?)\s+(\d{4}))")
_WORD = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’\-]*")


@dataclass
class Candidate:
    id: str
    label: str
    birthYear: int | None

    def as_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "birthYear": self.birthYear}


@dataclass
class Mention:
    text: str
    start: int
    end: int
    kind: str  # person | surname
    method: str  # exact | nickname | fuzzy | chosen
    candidates: list[Candidate]
    score: float = 1.0
    chosen: str | None = None
    year: int | None = None

    @property
    def resolved(self) -> str | None:
        if self.chosen:
            return self.chosen
        if self.kind == "person" and len(self.candidates) == 1:
            return self.candidates[0].id
        return None

    @property
    def ambiguous(self) -> bool:
        return self.kind == "person" and self.resolved is None and len(self.candidates) > 1

    def as_dict(self) -> dict:
        return {
            "text": self.text,
            "start": self.start,
            "end": self.end,
            "kind": self.kind,
            "method": self.method,
            "score": round(self.score, 3),
            "year": self.year,
            "candidates": [c.as_dict() for c in self.candidates],
            "resolved": self.resolved,
            "ambiguous": self.ambiguous,
        }


@dataclass
class Resolution:
    question: str
    mentions: list[Mention] = field(default_factory=list)

    @property
    def ambiguous(self) -> list[Mention]:
        return [m for m in self.mentions if m.ambiguous]

    @property
    def people(self) -> list[str]:
        seen: list[str] = []
        for mention in self.mentions:
            if mention.resolved and mention.resolved not in seen:
                seen.append(mention.resolved)
        return seen

    @property
    def surnames(self) -> list[str]:
        return [m.text for m in self.mentions if m.kind == "surname"]

    def as_dict(self) -> dict:
        return {
            "question": self.question,
            "mentions": [m.as_dict() for m in self.mentions],
            "people": self.people,
            "surnames": self.surnames,
            "ambiguous": bool(self.ambiguous),
        }


def _fold(text: str) -> str:
    return text.replace("’", "'").casefold()


class PersonIndex:
    def __init__(self, graph: Graph):
        self.graph = graph
        self.people: dict[URIRef, Candidate] = {}
        self.family_names: set[str] = set()
        groups = given_name_groups()
        buckets: dict[str, set[URIRef]] = defaultdict(set)
        nick_keys: set[str] = set()
        for person in graph.subjects(RDF.type, SCHEMA.Person):
            if not isinstance(person, URIRef):
                continue
            label = str(graph.value(person, RDFS.label) or person.rsplit("/", 1)[-1])
            year = graph.value(person, KIN.birthYear)
            self.people[person] = Candidate(str(person), label, int(year) if year is not None and str(year).isdigit() else None)
            given = str(graph.value(person, SCHEMA.givenName) or "").strip()
            family = str(graph.value(person, SCHEMA.familyName) or "").strip()
            names = {re.sub(r"\s*\(\d{4}\)\s*$", "", label)}
            if family:
                self.family_names.add(_fold(family))
                names.add(family)
            if given:
                names.add(given)
                first = given.split()[0]
                names.add(first)
                if family:
                    names.update({f"{given} {family}", f"{first} {family}"})
            alts = [str(a).strip() for a in graph.objects(person, SCHEMA.alternateName) if str(a).strip()]
            for alt in alts:
                names.add(alt)
                if family:
                    names.add(f"{alt} {family}")
            first_key = _fold(given.split()[0]) if given else ""
            for group in groups:
                if first_key and first_key in group:
                    for variant in group:
                        names.add(variant)
                        if family:
                            names.add(f"{variant} {family}")
                        if variant != first_key:
                            nick_keys.add(variant)
                            if family:
                                nick_keys.add(_fold(f"{variant} {family}"))
            for alt in alts:
                nick_keys.add(_fold(alt))
            for name in names:
                key = _fold(name.strip())
                if len(key) < 2 or key in _QUESTION_WORDS:
                    continue
                buckets[key].add(person)
        self.stop_words = self._stop_words()
        self.aliases = {
            key: tuple(sorted(ids, key=str)) for key, ids in buckets.items() if key not in self.stop_words
        }
        self.nick_keys = nick_keys

    @staticmethod
    def _stop_words() -> frozenset[str]:
        vocabulary = load_vocabulary()
        return frozenset(_QUESTION_WORDS | GRAMMAR_WORDS | vocabulary.stop_words | vocabulary.label_words())

    def candidates(self, ids) -> list[Candidate]:
        found = [self.people[i] for i in ids if i in self.people]
        found.sort(key=lambda c: (c.birthYear or 0, c.label))
        return found

    # -- scanning -----------------------------------------------------------

    def resolve(self, question: str, choices: dict[str, str] | None = None) -> Resolution:
        """Scan in four passes: exact full names, fuzzy full names, exact single names, fuzzy single names."""
        text = _fold(question)
        occupied = [False] * len(text)
        mentions: list[Mention] = []
        mentions += self._exact(question, text, occupied, multiword=True)
        mentions += self._fuzzy(question, occupied, sizes=(2,))
        mentions += self._exact(question, text, occupied, multiword=False)
        mentions += self._fuzzy(question, occupied, sizes=(1,))
        mentions.sort(key=lambda m: m.start)
        resolution = Resolution(question, mentions)
        if choices:
            self.apply_choices(resolution, choices)
        return resolution

    def _exact(self, question: str, text: str, occupied: list[bool], *, multiword: bool) -> list[Mention]:
        found: list[Mention] = []
        for alias, ids in sorted(self.aliases.items(), key=lambda item: (-len(item[0]), item[0])):
            if (" " in alias) != multiword:
                continue
            start = 0
            while True:
                index = text.find(alias, start)
                if index < 0:
                    break
                end = index + len(alias)
                before = text[index - 1] if index else " "
                after = text[end] if end < len(text) else " "
                if before.isalnum() or after.isalnum() or any(occupied[index:end]):
                    start = index + 1
                    continue
                for pos in range(index, end):
                    occupied[pos] = True
                method = "nickname" if alias in self.nick_keys else "exact"
                found.append(self._mention(question, index, end, ids, method, 1.0, alias))
                start = end
        return found

    def _mention(self, question: str, start: int, end: int, ids, method: str, score: float, alias: str) -> Mention:
        surface = question[start:end]
        candidates = self.candidates(ids)
        year = self._year_after(question, end)
        if year is not None:
            narrowed = [c for c in candidates if c.birthYear == year]
            if narrowed:
                candidates = narrowed
        is_family = alias in self.family_names and len(candidates) > 1 and all(
            _fold(str(self.graph.value(URIRef(c.id), SCHEMA.familyName) or "")) == alias for c in candidates
        )
        kind = "surname" if is_family and year is None else "person"
        return Mention(surface, start, end, kind, method, candidates, score, year=year)

    @staticmethod
    def _year_after(question: str, end: int) -> int | None:
        tail = question[end : end + 24]
        if tail.startswith("'s") or tail.startswith("’s"):
            tail = tail[2:]
        found = _YEAR_NEAR.match(tail)
        if not found:
            return None
        return int(found.group(1) or found.group(2))

    def _fuzzy(self, question: str, occupied: list[bool], sizes: tuple[int, ...]) -> list[Mention]:
        words = [
            m
            for m in _WORD.finditer(question)
            if not any(occupied[m.start() : m.end()])
            and m.group(0)[0].isupper()
            and _fold(m.group(0).rstrip("'’s")) not in self.stop_words
            and len(m.group(0)) >= 3
        ]
        found: list[Mention] = []
        used: set[int] = set()
        for size in sizes:
            for i in range(len(words) - size + 1):
                run = words[i : i + size]
                if any(id(w) in used for w in run):
                    continue
                if size == 2 and question[run[0].end() : run[1].start()].strip():
                    continue
                start, end = run[0].start(), run[-1].end()
                surface = question[start:end]
                if surface.endswith(("'s", "’s")):
                    surface, end = surface[:-2], end - 2
                key = _fold(surface)
                best, score = None, 0.0
                for alias in self.aliases:
                    if (" " in alias) != (size == 2) or abs(len(alias) - len(key)) > 3:
                        continue
                    ratio = SequenceMatcher(None, key, alias).ratio()
                    if ratio > score:
                        best, score = alias, ratio
                if best is not None and score >= FUZZY_THRESHOLD:
                    found.append(self._mention(question, start, end, self.aliases[best], "fuzzy", score, best))
                    used.update(id(w) for w in run)
                    for pos in range(start, end):
                        occupied[pos] = True
        return found

    @staticmethod
    def apply_choices(resolution: Resolution, choices: dict[str, str]) -> None:
        """Apply the user's picks: mention text (case-insensitive) -> person IRI."""
        folded = {_fold(k): v for k, v in choices.items()}
        for mention in resolution.mentions:
            pick = folded.get(_fold(mention.text))
            if pick and any(c.id == pick for c in mention.candidates):
                mention.chosen = pick
                mention.method = "chosen"
