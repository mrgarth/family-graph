#!/usr/bin/env python3
"""Write the fictional sample family as an Ancestry-style GEDCOM and as Turtle.

    python scripts/make_sample_data.py

Writes sample-data/family.ged and sample-data/family.ttl from the one table
below. The Turtle is built here with rdflib, not by the app's GEDCOM importer,
so tests/test_sample_data.py can check that importing the GEDCOM gives the
same graph as this independent Turtle.

Everyone here is invented: the surnames are made up, and so are most towns.
Five generations, 40 people, two remarriages (so half-siblings and
half-cousins), and cousins up to third cousins and twice removed.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rdflib import Graph, Literal, URIRef  # noqa: E402
from rdflib.namespace import OWL, RDF, RDFS, XSD  # noqa: E402

from familykg.gedcom_import import exact_date  # noqa: E402
from familykg.ns import KIN, PERSON, SCHEMA  # noqa: E402
from familykg.turtle_io import turtle_text  # noqa: E402

WEX = "Wexmoor, Northshire, England"
ASH = "Ashbury Vale, Northshire, England"
KIL = "Kilmorrow, Perthshire, Scotland"
FERN = "Fernhollow, Ontario, Canada"
GAN = "Gannet Ridge, Ontario, Canada"
BRIN = "Brindle Cove, Nova Scotia, Canada"
PORT = "Port Ellery, Victoria, Australia"

# key: (given, surname, sex, birth date, birth place, death date, death place, nickname)
PEOPLE: dict[str, tuple] = {
    # Generation 1
    "thomas_sr": ("Thomas", "Quillfeather", "M", "12 Mar 1841", WEX, "3 Nov 1910", FERN, None),
    "hannah": ("Hannah", "Brackenridge", "F", "1844", ASH, "14 Feb 1872", WEX, None),
    "mary": ("Mary", "Ottercombe", "F", "ABT 1850", WEX, "22 Jun 1925", FERN, None),
    "edmund": ("Edmund", "Marchbank", "M", "ABT 1838", KIL, "9 Jan 1899", FERN, None),
    "sarah": ("Sarah", "Thistlewood", "F", "5 Apr 1842", KIL, "17 Aug 1915", FERN, None),
    # Generation 2
    "william": ("William", "Quillfeather", "M", "2 Jul 1866", WEX, "30 Sep 1940", FERN, None),
    "eliza": ("Eliza", "Quillfeather", "F", "19 Oct 1869", WEX, "8 Dec 1951", WEX, None),
    "thomas_jr": ("Thomas", "Quillfeather", "M", "11 May 1876", FERN, "1950", BRIN, "Tom"),
    "florence": ("Florence", "Quillfeather", "F", "27 Jan 1879", FERN, "4 Apr 1962", PORT, None),
    "agnes": ("Agnes", "Marchbank", "F", "15 Aug 1868", KIL, "1944", FERN, None),
    "henry": ("Henry", "Marchbank", "M", "3 Mar 1871", FERN, "1930", PORT, None),
    "george": ("George", "Pennywhistle", "M", "1865", ASH, "12 Jan 1920", WEX, None),
    "clara": ("Clara", "Hollowmere", "F", "6 Jun 1880", BRIN, "1958", BRIN, None),
    "lucy": ("Lucy", "Gorsewick", "F", "1874", FERN, "1933", PORT, None),
    # Generation 3
    "arthur": ("Arthur", "Quillfeather", "M", "14 Feb 1892", FERN, "1968", FERN, None),
    "edith": ("Edith", "Quillfeather", "F", "30 Nov 1895", FERN, "2 Mar 1990", GAN, None),
    "walter": ("Walter", "Pennywhistle", "M", "1890", WEX, "1 Jul 1916", None, None),
    "mabel": ("Mabel", "Pennywhistle", "F", "22 Feb 1893", WEX, "1975", WEX, None),
    "frederick": ("Frederick", "Quillfeather", "M", "9 Sep 1902", BRIN, "1979", BRIN, "Fred"),
    "harold": ("Harold", "Marchbank", "M", "1898", FERN, "1970", PORT, None),
    "winifred": ("Winifred", "Ashcombe", "F", "1894", FERN, "1932", FERN, "Winnie"),
    "ruth": ("Ruth", "Tamberlane", "F", "1905", GAN, "2001", GAN, None),
    "ernest": ("Ernest", "Larkworthy", "M", "1890", GAN, "1960", GAN, None),
    "albert": ("Albert", "Crumbleholme", "M", "1891", ASH, "1965", WEX, "Bert"),
    "doris": ("Doris", "Wrenfield", "F", "1904", BRIN, "1999", BRIN, None),
    # Generation 4
    "ada": ("Ada", "Quillfeather", "F", "7 Jan 1922", FERN, "2015", GAN, None),
    "leonard": ("Leonard", "Quillfeather", "M", "1925", FERN, "2009", FERN, None),
    "peter": ("Peter", "Quillfeather", "M", "18 Mar 1936", FERN, None, None, None),
    "margaret": ("Margaret", "Larkworthy", "F", "1920", GAN, "2010", GAN, "Peggy"),
    "stanley": ("Stanley", "Crumbleholme", "M", "1918", WEX, "1990", PORT, None),
    "joan": ("Joan", "Quillfeather", "F", "1930", BRIN, None, None, None),
    "norman": ("Norman", "Hazelgrove", "M", "1920", GAN, "1999", GAN, None),
    "iris": ("Iris", "Pumphrey", "F", "1928", FERN, "2020", FERN, None),
    "helen": ("Helen", "Bramblecote", "F", "1940", PORT, None, None, None),
    "gladys": ("Gladys", "Fernsby", "F", "1921", PORT, "2005", PORT, None),
    # Generation 5
    "robert": ("Robert", "Hazelgrove", "M", "1948", GAN, None, None, "Bob"),
    "susan": ("Susan", "Hazelgrove", "F", "1951", GAN, None, None, None),
    "catherine": ("Catherine", "Quillfeather", "F", "1955", FERN, None, None, None),
    "brian": ("Brian", "Crumbleholme", "M", "1945", PORT, None, None, None),
    "emily": ("Emily", "Quillfeather", "F", "1965", PORT, None, None, None),
}

# (husband, wife, marriage date, marriage place, children)
FAMILIES: list[tuple] = [
    ("thomas_sr", "hannah", "10 Jun 1865", WEX, ["william", "eliza"]),
    ("thomas_sr", "mary", "4 Sep 1874", WEX, ["thomas_jr", "florence"]),
    ("edmund", "sarah", "1866", KIL, ["agnes", "henry"]),
    ("william", "agnes", "18 Apr 1891", FERN, ["arthur", "edith"]),
    ("george", "eliza", "1889", WEX, ["walter", "mabel"]),
    ("thomas_jr", "clara", "1900", BRIN, ["frederick"]),
    ("henry", "lucy", "1896", FERN, ["harold"]),
    ("arthur", "winifred", "1920", FERN, ["ada", "leonard"]),
    ("arthur", "ruth", "1934", FERN, ["peter"]),
    ("ernest", "edith", "1918", GAN, ["margaret"]),
    ("albert", "mabel", "1916", WEX, ["stanley"]),
    ("frederick", "doris", "1928", BRIN, ["joan"]),
    ("norman", "ada", "1946", GAN, ["robert", "susan"]),
    ("leonard", "iris", "1952", FERN, ["catherine"]),
    ("peter", "helen", "1963", PORT, ["emily"]),
    ("stanley", "gladys", "1944", PORT, ["brian"]),
]

# Ancestry-style record ids: long numbers.
IDS = {key: f"I{402100000100 + n}" for n, key in enumerate(PEOPLE, start=1)}
FAM_IDS = [f"F{n}" for n in range(1, len(FAMILIES) + 1)]


def year(date: str | None) -> int | None:
    if not date:
        return None
    found = re.search(r"(1[5-9]\d{2}|20\d{2})", date)
    return int(found.group(1)) if found else None


def label(key: str) -> str:
    given, surname, _, birth, *_ = PEOPLE[key]
    born = year(birth)
    return f"{given} {surname} ({born})" if born else f"{given} {surname}"


def gedcom() -> str:
    lines = [
        "0 HEAD",
        "1 CHAR UTF-8",
        "1 SOUR Ancestry.com Family Trees",
        "2 DATA Quillfeather Family Tree (sample)",
        "2 VERS (2010.3)",
        "2 NAME Ancestry.com Member Trees",
        "2 CORP Ancestry.com",
        "1 GEDC",
        "2 VERS 5.5.1",
        "2 FORM LINEAGE-LINKED",
        "1 NOTE Fictional sample family generated by scripts/make_sample_data.py. No real people.",
        "0 @U1@ SUBM",
        "1 NAME Sample Data",
    ]
    spouse_of: dict[str, list[str]] = {}
    child_of: dict[str, str] = {}
    for fam_id, (husband, wife, _, _, children) in zip(FAM_IDS, FAMILIES):
        spouse_of.setdefault(husband, []).append(fam_id)
        spouse_of.setdefault(wife, []).append(fam_id)
        for child in children:
            child_of[child] = fam_id
    for key, (given, surname, sex, birth, birth_place, death, death_place, nick) in PEOPLE.items():
        lines += [f"0 @{IDS[key]}@ INDI", f"1 NAME {given} /{surname}/", f"2 GIVN {given}", f"2 SURN {surname}"]
        if nick:
            lines.append(f"2 NICK {nick}")
        lines.append(f"1 SEX {sex}")
        if birth or birth_place:
            lines.append("1 BIRT")
            if birth:
                lines.append(f"2 DATE {birth}")
            if birth_place:
                lines.append(f"2 PLAC {birth_place}")
        if death or death_place:
            lines.append("1 DEAT")
            if death:
                lines.append(f"2 DATE {death}")
            if death_place:
                lines.append(f"2 PLAC {death_place}")
        for fam_id in spouse_of.get(key, []):
            lines.append(f"1 FAMS @{fam_id}@")
        if key in child_of:
            lines.append(f"1 FAMC @{child_of[key]}@")
    for fam_id, (husband, wife, married, place, children) in zip(FAM_IDS, FAMILIES):
        lines += [f"0 @{fam_id}@ FAM", f"1 HUSB @{IDS[husband]}@", f"1 WIFE @{IDS[wife]}@"]
        for child in children:
            lines.append(f"1 CHIL @{IDS[child]}@")
        lines += ["1 MARR", f"2 DATE {married}", f"2 PLAC {place}"]
    lines.append("0 TRLR")
    return "\n".join(lines) + "\n"


def turtle_graph() -> Graph:
    graph = Graph()

    def lit(value) -> Literal:
        return Literal(value, datatype=XSD.integer) if isinstance(value, int) else Literal(value)

    for key, (given, surname, sex, birth, birth_place, death, death_place, nick) in PEOPLE.items():
        iri = PERSON[IDS[key]]
        graph.add((iri, RDF.type, SCHEMA.Person))
        graph.add((iri, RDF.type, OWL.NamedIndividual))
        graph.add((iri, RDF.type, KIN.Man if sex == "M" else KIN.Woman))
        graph.add((iri, KIN.hasSex, KIN.male if sex == "M" else KIN.female))
        graph.add((iri, RDFS.label, lit(label(key))))
        graph.add((iri, KIN.gedcomId, lit(IDS[key])))
        graph.add((iri, KIN.gedcomName, lit(f"{given} /{surname}/")))
        graph.add((iri, SCHEMA.givenName, lit(given)))
        graph.add((iri, SCHEMA.familyName, lit(surname)))
        if nick:
            graph.add((iri, SCHEMA.alternateName, lit(nick)))
        if birth:
            graph.add((iri, KIN.birthDatePhrase, lit(birth)))
            graph.add((iri, KIN.birthYear, lit(year(birth))))
            if exact_date(birth) is not None:
                graph.add((iri, SCHEMA.birthDate, exact_date(birth)))
        if birth_place:
            graph.add((iri, SCHEMA.birthPlace, lit(birth_place)))
        if death:
            graph.add((iri, KIN.deathDatePhrase, lit(death)))
            graph.add((iri, KIN.deathYear, lit(year(death))))
            if exact_date(death) is not None:
                graph.add((iri, SCHEMA.deathDate, exact_date(death)))
        if death_place:
            graph.add((iri, SCHEMA.deathPlace, lit(death_place)))
    for fam_id, (husband, wife, married, place, children) in zip(FAM_IDS, FAMILIES):
        h, w = PERSON[IDS[husband]], PERSON[IDS[wife]]
        for child in children:
            graph.add((PERSON[IDS[child]], KIN.hasFather, h))
            graph.add((PERSON[IDS[child]], KIN.hasMother, w))
        graph.add((h, SCHEMA.spouse, w))
        marriage = URIRef(PERSON[fam_id])
        graph.add((marriage, RDF.type, KIN.Marriage))
        graph.add((marriage, RDFS.label, lit(f"{label(husband)} and {label(wife)}")))
        graph.add((marriage, KIN.gedcomId, lit(fam_id)))
        graph.add((marriage, KIN.hasPartner, h))
        graph.add((marriage, KIN.hasPartner, w))
        graph.add((marriage, KIN.marriageDate, lit(married)))
        graph.add((marriage, KIN.marriageYear, lit(year(married))))
        graph.add((marriage, KIN.marriagePlace, lit(place)))
    return graph


HEADER = """\
# Sample family: the Quillfeathers and their relatives. Entirely fictional.
# Generated by scripts/make_sample_data.py together with family.ged; the two
# files hold the same facts (tests/test_sample_data.py checks it).
# Base facts only: parentage, spouses, sex, names, nicknames, dates, places.
# Siblings, cousins and ancestors are derived by `familykg materialize`."""


def main() -> None:
    out = ROOT / "sample-data"
    out.mkdir(exist_ok=True)
    (out / "family.ged").write_text(gedcom(), encoding="utf-8")
    (out / "family.ttl").write_text(turtle_text(turtle_graph(), HEADER), encoding="utf-8")
    print(f"Wrote {len(PEOPLE)} people and {len(FAMILIES)} families to {out}")


if __name__ == "__main__":
    main()
