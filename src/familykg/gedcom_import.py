"""Convert a GEDCOM 5.5.1 file (as Ancestry exports it) into base-fact RDF.

Only parentage, a single spouse link, sex, names, nicknames, dates and places
are asserted. Children, siblings, and ancestors are left for materialization.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from familykg.ns import FHKB, PERSON, SCHEMA
from familykg.turtle_io import bind_prefixes, literal

_YEAR = re.compile(r"(1[5-9]\d{2}|20\d{2})")
_NAME = re.compile(r"^(.*?)\s*/([^/]*)/\s*(.*)$")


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
        graph.add((iri, RDF.type, FHKB.Person))
        graph.add((iri, RDF.type, OWL.NamedIndividual))
        graph.add((iri, RDFS.label, literal(label)))
        graph.add((iri, FHKB.gedcomId, literal(xref)))
        if name_node and name_node.text().strip():
            graph.add((iri, FHKB.gedcomName, literal(name_node.text().strip())))
            for nick in name_node.children_tagged("NICK"):
                if nick.text().strip():
                    graph.add((iri, SCHEMA.alternateName, literal(nick.text().strip())))
        if parsed["given"]:
            graph.add((iri, FHKB.givenName, literal(str(parsed["given"]))))
        if parsed["family"]:
            graph.add((iri, FHKB.familyName, literal(str(parsed["family"]))))
        if parsed["suffix"]:
            graph.add((iri, FHKB.nameSuffix, literal(str(parsed["suffix"]))))
        for variant in parsed["variants"]:
            graph.add((iri, FHKB.surnameVariant, literal(str(variant))))
        sex = (person.child("SEX").text().strip() if person.child("SEX") else "").upper()
        if sex == "M":
            graph.add((iri, RDF.type, FHKB.Man))
            graph.add((iri, FHKB.hasSex, FHKB.male))
        elif sex == "F":
            graph.add((iri, RDF.type, FHKB.Woman))
            graph.add((iri, FHKB.hasSex, FHKB.female))
        if birth:
            graph.add((iri, FHKB.birthDate, literal(birth)))
        if year is not None:
            graph.add((iri, FHKB.birthYear, literal(year)))
        if birth_place:
            graph.add((iri, FHKB.birthPlace, literal(birth_place)))
        if death:
            graph.add((iri, FHKB.deathDate, literal(death)))
        death_year = extract_year(death)
        if death_year is not None:
            graph.add((iri, FHKB.deathYear, literal(death_year)))
        if death_place:
            graph.add((iri, FHKB.deathPlace, literal(death_place)))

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
                graph.add((PERSON[child_id], FHKB.hasFather, PERSON[husb_id]))
            if wife_id:
                graph.add((PERSON[child_id], FHKB.hasMother, PERSON[wife_id]))
        if husb_id and wife_id:
            graph.add((PERSON[husb_id], FHKB.hasSpouse, PERSON[wife_id]))
            marriage: URIRef = PERSON[xref]
            graph.add((marriage, RDF.type, FHKB.Marriage))
            graph.add((marriage, RDFS.label, literal(f"{labels.get(husb_id, husb_id)} and {labels.get(wife_id, wife_id)}")))
            graph.add((marriage, FHKB.gedcomId, literal(xref)))
            graph.add((marriage, FHKB.hasPartner, PERSON[husb_id]))
            graph.add((marriage, FHKB.hasPartner, PERSON[wife_id]))
            date, place = _event(fam, "MARR")
            if date:
                graph.add((marriage, FHKB.marriageDate, literal(date)))
                married_year = extract_year(date)
                if married_year is not None:
                    graph.add((marriage, FHKB.marriageYear, literal(married_year)))
            if place:
                graph.add((marriage, FHKB.marriagePlace, literal(place)))
            marriages += 1

    return graph, {"people": len(people), "marriages": marriages, "triples": len(graph)}
