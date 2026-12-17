"""Sex, parents, spouses, and siblings for every loaded person.

The graph pane uses this index to draw a patrilineal or matrilineal view.
Those views add siblings and spouses who are not in the query result, then
leave out the other spouse's parents.
"""

from __future__ import annotations

from rdflib import Graph, RDF, URIRef
from rdflib.namespace import RDFS

from familykg.ns import KIN, SCHEMA


def person_links(graph: Graph) -> list[dict]:
    rows: list[dict] = []
    for person in graph.subjects(RDF.type, SCHEMA.Person):
        if not isinstance(person, URIRef):
            continue
        label = graph.value(person, RDFS.label)
        sex_node = graph.value(person, KIN.hasSex)
        sex = None
        if sex_node == KIN.male:
            sex = "male"
        elif sex_node == KIN.female:
            sex = "female"
        father = graph.value(person, KIN.hasFather)
        mother = graph.value(person, KIN.hasMother)
        year = graph.value(person, KIN.birthYear)
        death_year = graph.value(person, KIN.deathYear)
        rows.append(
            {
                "id": str(person),
                "label": str(label) if label else person.rsplit("/", 1)[-1],
                "sex": sex,
                "year": _year(year),
                "deathYear": _year(death_year),
                "father": str(father) if isinstance(father, URIRef) else None,
                "mother": str(mother) if isinstance(mother, URIRef) else None,
                "spouses": _objects(graph, person, SCHEMA.spouse),
                "siblings": _objects(graph, person, KIN.hasFullSibling),
            }
        )
    rows.sort(key=lambda row: row["label"])
    return rows


def _objects(graph: Graph, person: URIRef, predicate) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for other in graph.objects(person, predicate):
        if not isinstance(other, URIRef) or other == person:
            continue
        key = str(other)
        if key in seen:
            continue
        seen.add(key)
        found.append(key)
    return found


def _year(value) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text.lstrip("-").isdigit():
        return None
    return int(text)
