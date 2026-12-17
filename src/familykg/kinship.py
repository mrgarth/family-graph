"""Name a kinship by walking parent links.

The source file records parents, sex, and a spouse. Materialization adds
``schema:parent`` and full siblings. Degree, removal, and sexed inverses such as
niece are read off those parent links here, so each English phrase does not
need its own predicate.

For a shared ancestor, ``d1`` and ``d2`` are the generation distances of the
two people.

- One distance is 0: the other person is a direct ancestor or descendant.
- Both are 1: siblings. The same two parents is a full sibling; one shared
  parent is a half sibling.
- One is 1 and the other is greater: aunt or uncle on the near side, niece or
  nephew on the far side. Each extra generation on the far side adds a "great".
- Both are 2 or more: cousin degree is ``min(d1, d2) - 1`` and removal is
  ``abs(d1 - d2)``.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass

from rdflib import Graph, URIRef
from rdflib.namespace import RDF

from familykg.ns import KIN, SCHEMA

_ORDINAL_WORDS = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "eleventh": 11,
    "twelfth": 12,
}
_CARDINAL_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
}
_WORD_BY_NUMBER = {number: word for word, number in _ORDINAL_WORDS.items()}

# Words this module's grammar reads inside a phrase such as "second cousin once removed".
# They are never a person's name, so the person index skips them.
GRAMMAR_WORDS = frozenset(
    {*_ORDINAL_WORDS, *_CARDINAL_WORDS, "great", "half", "removed", "once", "twice", "thrice"}
)
_COUNT_WORDS = {
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
    11: "eleven",
    12: "twelve",
}


@dataclass(frozen=True)
class KinTerm:
    """A kinship phrase after it has been parsed."""

    kind: str
    generation: int = 0
    greats: int = 0
    degree: int = 0
    removal: int = 0
    sex: str | None = None
    half: bool | None = None


@dataclass(frozen=True)
class Kinship:
    """What one person is to another."""

    label: str
    kind: str
    generation: int = 0
    greats: int = 0
    degree: int = 0
    removal: int = 0
    sex: str | None = None
    half: bool = False
    also: tuple[str, ...] = ()


@dataclass(frozen=True)
class MatchList:
    pairs: tuple[tuple[URIRef, str], ...]
    skipped_unsexed: int = 0


@dataclass(frozen=True)
class _Raw:
    closeness: tuple[int, int]
    kind: str
    generation: int
    greats: int
    degree: int
    removal: int
    sex: str | None
    half: bool


@dataclass(frozen=True)
class _Stem:
    kind: str
    sex: str | None = None
    base: int = 0
    allows_greats: bool = False


_STEMS: dict[str, _Stem] = {
    "parent": _Stem("lineal_up", base=1),
    "parents": _Stem("lineal_up", base=1),
    "father": _Stem("lineal_up", "male", 1),
    "mother": _Stem("lineal_up", "female", 1),
    "child": _Stem("lineal_down", base=1),
    "children": _Stem("lineal_down", base=1),
    "son": _Stem("lineal_down", "male", 1),
    "sons": _Stem("lineal_down", "male", 1),
    "daughter": _Stem("lineal_down", "female", 1),
    "daughters": _Stem("lineal_down", "female", 1),
    "grandparent": _Stem("lineal_up", base=2, allows_greats=True),
    "grandparents": _Stem("lineal_up", base=2, allows_greats=True),
    "grandfather": _Stem("lineal_up", "male", 2, True),
    "grandfathers": _Stem("lineal_up", "male", 2, True),
    "grandmother": _Stem("lineal_up", "female", 2, True),
    "grandmothers": _Stem("lineal_up", "female", 2, True),
    "grandchild": _Stem("lineal_down", base=2, allows_greats=True),
    "grandchildren": _Stem("lineal_down", base=2, allows_greats=True),
    "grandson": _Stem("lineal_down", "male", 2, True),
    "grandsons": _Stem("lineal_down", "male", 2, True),
    "granddaughter": _Stem("lineal_down", "female", 2, True),
    "granddaughters": _Stem("lineal_down", "female", 2, True),
    "sibling": _Stem("sibling"),
    "siblings": _Stem("sibling"),
    "brother": _Stem("sibling", "male"),
    "brothers": _Stem("sibling", "male"),
    "sister": _Stem("sibling", "female"),
    "sisters": _Stem("sibling", "female"),
    "uncle": _Stem("aunt_uncle", "male", allows_greats=True),
    "uncles": _Stem("aunt_uncle", "male", allows_greats=True),
    "aunt": _Stem("aunt_uncle", "female", allows_greats=True),
    "aunts": _Stem("aunt_uncle", "female", allows_greats=True),
    "niece": _Stem("niece_nephew", "female", allows_greats=True),
    "nieces": _Stem("niece_nephew", "female", allows_greats=True),
    "nephew": _Stem("niece_nephew", "male", allows_greats=True),
    "nephews": _Stem("niece_nephew", "male", allows_greats=True),
    "cousin": _Stem("cousin"),
    "cousins": _Stem("cousin"),
    "spouse": _Stem("spouse"),
    "spouses": _Stem("spouse"),
    "husband": _Stem("spouse"),
    "wife": _Stem("spouse"),
    "partner": _Stem("spouse"),
}


def parse_kin_phrase(phrase: str) -> KinTerm | None:
    """Parse a kinship phrase. Hyphens are treated as spaces."""
    text = phrase.strip().casefold().replace("-", " ")
    text = re.sub(r"\s+", " ", text).strip()
    if text in {"any cousin", "any cousins"}:
        return KinTerm(kind="any_cousin")
    half = False
    if text.startswith("half "):
        half = True
        text = text[5:]
    split = _split_removal(text)
    if split is None:
        return None
    text, removal = split
    tokens = text.split()
    if not tokens:
        return None
    stem = _STEMS.get(tokens[-1])
    if stem is None:
        return None
    prefix = tokens[:-1]
    if stem.kind == "cousin":
        return _parse_cousin(prefix, removal, half)
    if removal:
        return None
    greats = _parse_greats(prefix)
    if greats is None:
        return None
    if greats and not stem.allows_greats:
        return None
    if half and stem.kind in {"lineal_up", "lineal_down", "spouse"}:
        return None
    if stem.kind in {"lineal_up", "lineal_down"}:
        return KinTerm(kind=stem.kind, generation=stem.base + greats, sex=stem.sex, half=False)
    return KinTerm(
        kind=stem.kind,
        greats=greats,
        sex=stem.sex,
        half=True if half else (False if stem.kind == "sibling" else None),
    )


_INDEX_CACHE: dict[int, tuple[int, "_Index"]] = {}


def index_for(graph: Graph) -> "_Index":
    """A parent/spouse index for ``graph``, rebuilt when the graph changes size."""
    key = id(graph)
    size = len(graph)
    cached = _INDEX_CACHE.get(key)
    if cached is None or cached[0] != size:
        _INDEX_CACHE.clear()
        cached = (size, _Index(graph))
        _INDEX_CACHE[key] = cached
    return cached[1]


def classify(graph: Graph, left: URIRef, right: URIRef) -> list[Kinship]:
    """What ``left`` is to ``right``. Closest blood link, plus a spouse."""
    if left == right:
        return []
    index = index_for(graph)
    blood = index.blood(left, right)
    if index.is_spouse(left, right):
        blood.append(Kinship(label="spouse", kind="spouse"))
    return blood


def people_matching(graph: Graph, person: URIRef, term: KinTerm) -> MatchList:
    """People who stand in ``term`` to ``person``, with the canonical label."""
    index = index_for(graph)
    pairs: list[tuple[URIRef, str]] = []
    skipped = 0
    for other in index.people:
        if other == person:
            continue
        matched = False
        for kinship in index.blood(other, person):
            if not _shape_matches(kinship, term):
                continue
            if term.half is True and not kinship.half:
                continue
            if term.half is False and kinship.half:
                continue
            if term.sex is not None and kinship.sex != term.sex:
                if kinship.sex is None:
                    skipped += 1
                continue
            pairs.append((other, kinship.label))
            matched = True
            break
        if not matched and term.kind == "spouse" and index.is_spouse(other, person):
            pairs.append((other, "spouse"))
    pairs.sort(key=lambda item: (item[1], str(item[0])))
    return MatchList(tuple(pairs), skipped)


def pair_sentence(left: str, right: str, kinships: list[Kinship]) -> str:
    """One sentence for “how is A related to B?”."""
    if not kinships:
        return f"No recorded blood or marriage link between {left} and {right}."
    sentence = f"{left} is {right}'s {_english_list(kinship.label for kinship in kinships)}."
    seen = {kinship.label for kinship in kinships}
    distant: list[str] = []
    for kinship in kinships:
        for extra in kinship.also:
            if extra not in seen:
                seen.add(extra)
                distant.append(extra)
    if distant:
        sentence += f" A more distant link is also recorded: {_english_list(distant)}."
    return sentence


def _parse_cousin(prefix: list[str], removal: int, half: bool) -> KinTerm | None:
    if not prefix:
        degree = 1
    elif len(prefix) == 1:
        degree = _ordinal_value(prefix[0])
        if degree is None or degree < 1:
            return None
    else:
        return None
    return KinTerm(kind="cousin", degree=degree, removal=removal, half=half)


def _parse_greats(prefix: list[str]) -> int | None:
    if not prefix:
        return 0
    if all(token == "great" for token in prefix):
        return len(prefix)
    if len(prefix) == 2 and prefix[1] == "great":
        number = _ordinal_value(prefix[0])
        if number is None or number < 1:
            return None
        return number
    return None


def _split_removal(text: str) -> tuple[str, int] | None:
    simple = re.fullmatch(r"(?P<body>.*?)\s+(?P<word>once|twice|thrice)\s+removed", text)
    if simple:
        return simple.group("body"), {"once": 1, "twice": 2, "thrice": 3}[simple.group("word")]
    counted = re.fullmatch(
        r"(?P<body>.*?)\s+(?P<count>\d+(?:st|nd|rd|th)?|[a-z]+)\s+times?\s+removed",
        text,
    )
    if counted:
        count = _ordinal_value(counted.group("count"))
        if count is None or count < 1:
            return None
        return counted.group("body"), count
    if text.endswith(" removed"):
        return None
    return text, 0


def _ordinal_value(token: str) -> int | None:
    if token in _ORDINAL_WORDS:
        return _ORDINAL_WORDS[token]
    if token in _CARDINAL_WORDS:
        return _CARDINAL_WORDS[token]
    match = re.fullmatch(r"(\d+)(?:st|nd|rd|th)?", token)
    if match:
        value = int(match.group(1))
        return value if value > 0 else None
    return None


def _ordinal_word(number: int) -> str:
    word = _WORD_BY_NUMBER.get(number)
    if word:
        return word
    if 10 <= number % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def _removal_phrase(number: int) -> str:
    if number == 1:
        return " once removed"
    if number == 2:
        return " twice removed"
    if number == 3:
        return " thrice removed"
    word = _COUNT_WORDS.get(number)
    if word:
        return f" {word} times removed"
    return f" {number} times removed"


def _core_label(raw: _Raw | Kinship) -> str:
    if raw.kind == "lineal_up":
        return _lineal_word(raw.generation, raw.sex, up=True)
    if raw.kind == "lineal_down":
        return _lineal_word(raw.generation, raw.sex, up=False)
    if raw.kind == "sibling":
        return {"male": "brother", "female": "sister"}.get(raw.sex or "", "sibling")
    if raw.kind == "aunt_uncle":
        word = {"male": "uncle", "female": "aunt"}.get(raw.sex or "", "aunt/uncle")
        return f"{'great-' * raw.greats}{word}"
    if raw.kind == "niece_nephew":
        word = {"male": "nephew", "female": "niece"}.get(raw.sex or "", "niece/nephew")
        return f"{'great-' * raw.greats}{word}"
    if raw.kind == "cousin":
        label = f"{_ordinal_word(raw.degree)} cousin"
        if raw.removal:
            label += _removal_phrase(raw.removal)
        return label
    if raw.kind == "spouse":
        return "spouse"
    return "relative"


def _label_for(raw: _Raw, half: bool) -> str:
    label = _core_label(raw)
    if half:
        return f"half-{label}"
    return label


def _lineal_word(generation: int, sex: str | None, up: bool) -> str:
    if generation <= 1:
        if up:
            return {"male": "father", "female": "mother"}.get(sex or "", "parent")
        return {"male": "son", "female": "daughter"}.get(sex or "", "child")
    prefix = "great-" * (generation - 2)
    if up:
        base = {"male": "grandfather", "female": "grandmother"}.get(sex or "", "grandparent")
    else:
        base = {"male": "grandson", "female": "granddaughter"}.get(sex or "", "grandchild")
    return f"{prefix}{base}"


def _shape_matches(kinship: Kinship, term: KinTerm) -> bool:
    if term.kind == "any_cousin":
        return kinship.kind == "cousin"
    if kinship.kind != term.kind:
        return False
    if term.kind in {"lineal_up", "lineal_down"}:
        return kinship.generation == term.generation
    if term.kind == "sibling":
        return True
    if term.kind in {"aunt_uncle", "niece_nephew"}:
        return kinship.greats == term.greats
    if term.kind == "cousin":
        return kinship.degree == term.degree and kinship.removal == term.removal
    return term.kind == "spouse"


def _english_list(labels) -> str:
    items = list(labels)
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def _sibling_kind(parents: dict[URIRef, set[URIRef]], kids_left: set[URIRef], kids_right: set[URIRef]) -> str | None:
    """Full when two people have the same two parents. One shared parent is half."""
    saw_full = False
    saw_half = False
    for left in kids_left:
        for right in kids_right:
            if left == right:
                continue
            parents_left = parents.get(left, set())
            parents_right = parents.get(right, set())
            shared = parents_left & parents_right
            if parents_left == parents_right and len(parents_left) == 2:
                saw_full = True
            elif len(shared) == 1:
                saw_half = True
    if saw_full:
        return "full"
    if saw_half:
        return "half"
    return None


class _Index:
    def __init__(self, graph: Graph):
        self.parents: dict[URIRef, set[URIRef]] = defaultdict(set)
        self.children: dict[URIRef, set[URIRef]] = defaultdict(set)
        for child, parent in graph.subject_objects(SCHEMA.parent):
            if isinstance(child, URIRef) and isinstance(parent, URIRef) and child != parent:
                self.parents[child].add(parent)
                self.children[parent].add(child)
        self.spouses: dict[URIRef, set[URIRef]] = defaultdict(set)
        for left, right in graph.subject_objects(SCHEMA.spouse):
            if isinstance(left, URIRef) and isinstance(right, URIRef) and left != right:
                self.spouses[left].add(right)
                self.spouses[right].add(left)
        self.sex = {person: sex for person in self._people(graph) if (sex := _sex(graph, person))}
        self.people = self._people(graph)
        self._distances: dict[URIRef, dict[URIRef, int]] = {}

    def _people(self, graph: Graph) -> list[URIRef]:
        people: set[URIRef] = set()
        for person in graph.subjects(RDF.type, SCHEMA.Person):
            if isinstance(person, URIRef):
                people.add(person)
        people.update(self.parents)
        for parents in self.parents.values():
            people.update(parents)
        people.update(self.spouses)
        for others in self.spouses.values():
            people.update(others)
        return sorted(people, key=str)

    def distances(self, person: URIRef) -> dict[URIRef, int]:
        cached = self._distances.get(person)
        if cached is not None:
            return cached
        dist = {person: 0}
        queue: deque[URIRef] = deque([person])
        while queue:
            current = queue.popleft()
            step = dist[current] + 1
            for parent in self.parents.get(current, ()):
                if parent not in dist:
                    dist[parent] = step
                    queue.append(parent)
        self._distances[person] = dist
        return dist

    def is_spouse(self, left: URIRef, right: URIRef) -> bool:
        return right in self.spouses.get(left, ())

    def blood(self, left: URIRef, right: URIRef) -> list[Kinship]:
        if left == right:
            return []
        dist_left = self.distances(left)
        dist_right = self.distances(right)
        grouped: dict[tuple, list[_Raw]] = defaultdict(list)
        for ancestor in set(dist_left) & set(dist_right):
            raw = self._raw(left, right, ancestor, dist_left[ancestor], dist_right[ancestor])
            if raw is not None:
                grouped[_structure_key(raw)].append(raw)
        if not grouped:
            return []
        merged: list[tuple[tuple[int, int], Kinship]] = []
        for items in grouped.values():
            half = all(item.half for item in items)
            closeness = min(item.closeness for item in items)
            sample = items[0]
            merged.append(
                (
                    closeness,
                    Kinship(
                        label=_label_for(sample, half),
                        kind=sample.kind,
                        generation=sample.generation,
                        greats=sample.greats,
                        degree=sample.degree,
                        removal=sample.removal,
                        sex=sample.sex,
                        half=half,
                    ),
                )
            )
        merged.sort(key=lambda item: (item[0], item[1].label))
        best = merged[0][0]
        primary = [kinship for closeness, kinship in merged if closeness == best]
        distant = tuple(kinship.label for closeness, kinship in merged if closeness != best)
        return [
            Kinship(
                label=kinship.label,
                kind=kinship.kind,
                generation=kinship.generation,
                greats=kinship.greats,
                degree=kinship.degree,
                removal=kinship.removal,
                sex=kinship.sex,
                half=kinship.half,
                also=distant,
            )
            for kinship in primary
        ]

    def _raw(self, left: URIRef, right: URIRef, ancestor: URIRef, d_left: int, d_right: int) -> _Raw | None:
        if d_left == 0 and d_right == 0:
            return None
        half = False
        if d_left > 0 and d_right > 0:
            kids_left = self._diverging(left, ancestor, d_left)
            kids_right = self._diverging(right, ancestor, d_right)
            if not kids_left or not kids_right or (kids_left & kids_right):
                return None
            link = _sibling_kind(self.parents, kids_left, kids_right)
            half = link == "half"
        sex = self.sex.get(left)
        closeness = (d_left + d_right, max(d_left, d_right))
        if d_left == 0:
            return _Raw(closeness, "lineal_up", d_right, 0, 0, 0, sex, False)
        if d_right == 0:
            return _Raw(closeness, "lineal_down", d_left, 0, 0, 0, sex, False)
        if d_left == 1 and d_right == 1:
            return _Raw(closeness, "sibling", 0, 0, 0, 0, sex, half)
        if min(d_left, d_right) == 1:
            if d_left == 1:
                return _Raw(closeness, "aunt_uncle", 0, d_right - 2, 0, 0, sex, half)
            return _Raw(closeness, "niece_nephew", 0, d_left - 2, 0, 0, sex, half)
        if d_left >= 2 and d_right >= 2:
            return _Raw(
                closeness,
                "cousin",
                0,
                0,
                min(d_left, d_right) - 1,
                abs(d_left - d_right),
                sex,
                half,
            )
        return None

    def _diverging(self, person: URIRef, ancestor: URIRef, dist: int) -> set[URIRef]:
        if dist <= 0:
            return set()
        if dist == 1:
            if ancestor in self.parents.get(person, ()):
                return {person}
            return set()
        person_dist = self.distances(person)
        return {kid for kid in self.children.get(ancestor, ()) if person_dist.get(kid) == dist - 1}


def _structure_key(raw: _Raw) -> tuple:
    return (raw.kind, raw.generation, raw.greats, raw.degree, raw.removal)


def _sex(graph: Graph, person: URIRef) -> str | None:
    if (person, KIN.hasSex, KIN.male) in graph or (person, RDF.type, KIN.Man) in graph:
        return "male"
    if (person, KIN.hasSex, KIN.female) in graph or (person, RDF.type, KIN.Woman) in graph:
        return "female"
    return None
