"""Convert a GEDCOM 5.5.1 file (as Ancestry exports it) into base-fact RDF.

Only parentage, a single spouse link, sex, names, nicknames, dates and places
are asserted. Children, siblings, and ancestors are left for materialization.

Terms (D37): people are ``schema:Person`` with schema.org names and places;
parentage by role, sex, the marriage node and GEDCOM bookkeeping are ``kin:``.
A date is written three ways: the recorded phrase (``kin:birthDatePhrase``),
the year read from it (``kin:birthYear``), and, only when the phrase is an
exact Gregorian date, ``schema:birthDate`` typed ``xsd:date``,
``xsd:gYearMonth`` or ``xsd:gYear``.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from pathlib import Path

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

from familykg.ns import KIN, PERSON, SCHEMA
from familykg.turtle_io import bind_prefixes, literal

_YEAR = re.compile(r"(1[5-9]\d{2}|20\d{2})")
_NAME = re.compile(r"^(.*?)\s*/([^/]*)/\s*(.*)$")
_MONTHS = {name: n for n, name in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), start=1)}
# A GEDCOM date with no qualifier: [[day] month] year. Anything else
# (ABT, BEF, AFT, EST, CAL, BET ... AND, FROM ... TO, a calendar escape such as
# @#DJULIAN@, a dual year such as 1750/51, free text) is not exact.
_EXACT = re.compile(r"^(?:(?:(\d{1,2})\s+)?([A-Z]{3})\s+)?(\d{4})$")


@dataclass
class GedNode:
    tag: str
    value: str
    children: list[GedNode] = field(default_factory=list)

    def child(self, tag: str) -> GedNode | None:
        for node in self.children:
            if node.tag == tag:
                return node
        return None

    def children_tagged(self, tag: str) -> list[GedNode]:
        return [node for node in self.children if node.tag == tag]

    def text(self) -> str:
        """Value plus CONC/CONT continuation lines."""
        parts = [self.value]
        for node in self.children:
            if node.tag == "CONC":
                parts.append(node.text())
            elif node.tag == "CONT":
                parts.append("\n" + node.text())
        return "".join(parts)


def extract_year(text: str | None) -> int | None:
    if not text or text.strip().casefold() == "unknown":
        return None
    match = _YEAR.search(text)
    return int(match.group(1)) if match else None


def exact_date(text: str | None) -> Literal | None:
    """The schema.org form of a recorded date, only when it is exact.

    ``12 MAR 1841`` -> ``"1841-03-12"^^xsd:date``, ``MAR 1841`` ->
    ``"1841-03"^^xsd:gYearMonth``, ``1841`` -> ``"1841"^^xsd:gYear``. Month
    names are GEDCOM's three-letter English abbreviations, in any case.
    Approximate, ranged, non-Gregorian and free-text dates give None; their
    year still goes in kin:birthYear / kin:deathYear (``extract_year``).
    """
    if not text:
        return None
    match = _EXACT.match(" ".join(text.split()).upper())
    if not match:
        return None
    day_text, month_text, year_text = match.groups()
    year = int(year_text)
    if month_text is None:
        return Literal(year_text, datatype=XSD.gYear)
    month = _MONTHS.get(month_text)
    if month is None:
        return None
    if day_text is None:
        return Literal(f"{year_text}-{month:02d}", datatype=XSD.gYearMonth)
    day = int(day_text)
    if not 1 <= day <= calendar.monthrange(year, month)[1]:
        return None
    return Literal(f"{year_text}-{month:02d}-{day:02d}", datatype=XSD.date)


def date_triples(person: URIRef, phrase: str | None, which: str) -> list[tuple]:
    """Phrase, year and (when exact) schema.org date for a birth or a death."""
    if not phrase:
        return []
    phrase_property, year_property, date_property = {
        "birth": (KIN.birthDatePhrase, KIN.birthYear, SCHEMA.birthDate),
        "death": (KIN.deathDatePhrase, KIN.deathYear, SCHEMA.deathDate),
    }[which]
    triples = [(person, phrase_property, literal(phrase))]
    year = extract_year(phrase)
    if year is not None:
        triples.append((person, year_property, literal(year)))
    exact = exact_date(phrase)
    if exact is not None:
        triples.append((person, date_property, exact))
    return triples


def parse_gedcom_name(raw: str) -> dict[str, str | list[str]]:
    raw = raw.strip()
    match = _NAME.match(raw)
    if not match:
        given = raw.strip()
        return {"given": given, "family": "", "suffix": "", "variants": [], "display": given}
    given = match.group(1).strip()
    surnames = [part.strip() for part in match.group(2).split("\\") if part.strip()]
    suffix = match.group(3).strip()
    family = surnames[0] if surnames else ""
    display = " ".join(part for part in (given, family) if part) or raw
    return {
        "given": given,
        "family": family,
        "suffix": suffix,
        "variants": surnames[1:],
        "display": display,
    }


def split_gedcom_line(line: str) -> tuple[int, str, str]:
    parts = line.rstrip("\r\n").split(" ", 2)
    level = int(parts[0])
    token = parts[1] if len(parts) > 1 else ""
    rest = parts[2] if len(parts) > 2 else ""
    if token.startswith("@") and token.endswith("@"):
        return level, rest, token
    return level, token, rest


def parse_gedcom(text: str) -> list[GedNode]:
    roots: list[GedNode] = []
    stack: list[tuple[int, GedNode]] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        level, tag, value = split_gedcom_line(raw)
        node = GedNode(tag, value)
        while stack and stack[-1][0] >= level:
            stack.pop()
        if not stack:
            roots.append(node)
        else:
            stack[-1][1].children.append(node)
        stack.append((level, node))
    return roots


def _xref(value: str) -> str:
    return value.strip().strip("@")


def _event(node: GedNode, tag: str) -> tuple[str | None, str | None]:
    event = node.child(tag)
    if event is None:
        return None, None
    date_node = event.child("DATE")
    place_node = event.child("PLAC")
    date = date_node.text().strip() if date_node else None
    place = place_node.text().strip() if place_node else None
    return (date or None), (place or None)


class GedcomError(ValueError):
    """The text is not a GEDCOM file this importer can read."""


def gedcom_to_graph(text: str) -> tuple[Graph, dict[str, int]]:
    """Base facts for every INDI and FAM record. Raises GedcomError on non-GEDCOM text."""
    text = text.lstrip("\ufeff")
    try:
        records = parse_gedcom(text)
    except (ValueError, IndexError) as exc:
        raise GedcomError(f"This is not a GEDCOM file: {exc}") from exc
    if not records or records[0].tag != "HEAD":
        raise GedcomError("This is not a GEDCOM file: it does not start with a 0 HEAD record.")
    people = [rec for rec in records if rec.tag == "INDI"]
    families = [rec for rec in records if rec.tag == "FAM"]

    graph = Graph()
    bind_prefixes(graph)
    labels: dict[str, str] = {}

    for person in people:
        xref = _xref(person.value)
        iri = PERSON[xref]
        name_node = person.child("NAME")
        parsed = parse_gedcom_name(name_node.text() if name_node else "")
        birth, birth_place = _event(person, "BIRT")
        death, death_place = _event(person, "DEAT")
        year = extract_year(birth)
        display = str(parsed["display"]) or xref
        label = f"{display} ({year})" if year else display
        labels[xref] = label
        graph.add((iri, RDF.type, SCHEMA.Person))
        graph.add((iri, RDF.type, OWL.NamedIndividual))
        graph.add((iri, RDFS.label, literal(label)))
        graph.add((iri, KIN.gedcomId, literal(xref)))
        if name_node and name_node.text().strip():
            graph.add((iri, KIN.gedcomName, literal(name_node.text().strip())))
            for nick in name_node.children_tagged("NICK"):
                if nick.text().strip():
                    graph.add((iri, SCHEMA.alternateName, literal(nick.text().strip())))
        if parsed["given"]:
            graph.add((iri, SCHEMA.givenName, literal(str(parsed["given"]))))
        if parsed["family"]:
            graph.add((iri, SCHEMA.familyName, literal(str(parsed["family"]))))
        if parsed["suffix"]:
            graph.add((iri, KIN.nameSuffix, literal(str(parsed["suffix"]))))
        for variant in parsed["variants"]:
            graph.add((iri, KIN.surnameVariant, literal(str(variant))))
        sex = (person.child("SEX").text().strip() if person.child("SEX") else "").upper()
        if sex == "M":
            graph.add((iri, RDF.type, KIN.Man))
            graph.add((iri, KIN.hasSex, KIN.male))
        elif sex == "F":
            graph.add((iri, RDF.type, KIN.Woman))
            graph.add((iri, KIN.hasSex, KIN.female))
        for triple in date_triples(iri, birth, "birth"):
            graph.add(triple)
        if birth_place:
            graph.add((iri, SCHEMA.birthPlace, literal(birth_place)))
        for triple in date_triples(iri, death, "death"):
            graph.add(triple)
        if death_place:
            graph.add((iri, SCHEMA.deathPlace, literal(death_place)))

    marriages = 0
    for fam in families:
        xref = _xref(fam.value)
        husb = fam.child("HUSB")
        wife = fam.child("WIFE")
        husb_id = _xref(husb.text()) if husb and husb.text().strip() else ""
        wife_id = _xref(wife.text()) if wife and wife.text().strip() else ""
        for child in fam.children_tagged("CHIL"):
            child_id = _xref(child.text())
            if not child_id:
                continue
            if husb_id:
                graph.add((PERSON[child_id], KIN.hasFather, PERSON[husb_id]))
            if wife_id:
                graph.add((PERSON[child_id], KIN.hasMother, PERSON[wife_id]))
        if husb_id and wife_id:
            graph.add((PERSON[husb_id], SCHEMA.spouse, PERSON[wife_id]))
            marriage: URIRef = PERSON[xref]
            graph.add((marriage, RDF.type, KIN.Marriage))
            graph.add((marriage, RDFS.label, literal(f"{labels.get(husb_id, husb_id)} and {labels.get(wife_id, wife_id)}")))
            graph.add((marriage, KIN.gedcomId, literal(xref)))
            graph.add((marriage, KIN.hasPartner, PERSON[husb_id]))
            graph.add((marriage, KIN.hasPartner, PERSON[wife_id]))
            date, place = _event(fam, "MARR")
            if date:
                graph.add((marriage, KIN.marriageDate, literal(date)))
                married_year = extract_year(date)
                if married_year is not None:
                    graph.add((marriage, KIN.marriageYear, literal(married_year)))
            if place:
                graph.add((marriage, KIN.marriagePlace, literal(place)))
            marriages += 1

    return graph, {"people": len(people), "marriages": marriages, "triples": len(graph)}
