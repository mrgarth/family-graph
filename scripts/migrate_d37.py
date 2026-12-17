#!/usr/bin/env python3
"""One-off migration from the fhkb: namespace to schema.org + kin: (D37).

    .venv/bin/python scripts/migrate_d37.py <data folder or .ttl file> ...
    .venv/bin/python scripts/migrate_d37.py --check <...>   # report, write nothing

The design is docs/design/base-ontology.md (section 4 is the term table) and
decision D37 in docs/build/decisions.md. There is no import support for the
old namespace, so every data set is rewritten once, here.

The rewrite is done on the parsed RDF, never on the text:

- every subject, predicate and object in the old namespace is mapped with
  the one table below (MAPPING); a term the table does not list stops the
  run, so nothing is left half-mapped;
- ``fhkb:birthDate`` / ``fhkb:deathDate`` are split: the recorded phrase goes
  to ``kin:birthDatePhrase`` / ``kin:deathDatePhrase`` unchanged, and when
  the phrase is an exact Gregorian date (``12 MAR 1841``, ``MAR 1841``,
  ``1841``) ``schema:birthDate`` / ``schema:deathDate`` is added as
  ``xsd:date``, ``xsd:gYearMonth`` or ``xsd:gYear``; ``kin:birthYear`` and
  ``kin:deathYear`` are kept as they are;
- in ``edits.ttl``, additions are mapped like base facts, and each
  ``app:Retraction`` is mapped through its ``rdf:subject`` / ``rdf:predicate``
  / ``rdf:object``. A retracted date becomes retractions of both the phrase
  and the exact date. Retraction node IRIs are a hash of the triple
  (``familykg.edits``), so they are recomputed from the new triple.

A data folder (one holding ``base.ttl``) gets ``base.ttl``, ``edits.ttl`` and
any other ``*.ttl`` next to them (such as an exported ``my-family.ttl``)
rewritten, then ``derived.ttl`` rebuilt with ``familykg materialize``.
``derived.ttl`` is never rewritten, only rebuilt, and ``backups/`` and the
GEDCOM source are left alone. A single ``.ttl`` file is rewritten as plain
facts. Comment lines at the top of each file are kept.

Run it once per data set, after the code that reads the new terms is in
place. Running it on a file that is already migrated changes nothing.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rdflib import Graph, Literal, URIRef  # noqa: E402
from rdflib.namespace import RDF  # noqa: E402

from familykg.edits import _retraction_node, edits_graph  # noqa: E402
from familykg.facts import RETRACTION, Layers, split_edits  # noqa: E402
from familykg.gedcom_import import exact_date  # noqa: E402
from familykg.materialize import materialize  # noqa: E402
from familykg.ns import KIN, SCHEMA  # noqa: E402
from familykg.turtle_io import bind_prefixes, turtle_text  # noqa: E402

OLD = "https://w3id.org/family-graph/fhkb/"

# Old local name -> new IRI. None: the term is dropped (inverses of symmetric
# properties; they only ever appear in derived.ttl, which is rebuilt).
MAPPING: dict[str, URIRef | None] = {
    # Classes and individuals
    "Person": SCHEMA.Person,
    "Man": KIN.Man,
    "Woman": KIN.Woman,
    "Sex": KIN.Sex,
    "male": KIN.male,
    "female": KIN.female,
    "Partnership": KIN.Partnership,
    "Marriage": KIN.Marriage,
    # Datatype properties
    "gedcomId": KIN.gedcomId,
    "gedcomName": KIN.gedcomName,
    "givenName": SCHEMA.givenName,
    "familyName": SCHEMA.familyName,
    "nameSuffix": KIN.nameSuffix,
    "surnameVariant": KIN.surnameVariant,
    "birthDate": KIN.birthDatePhrase,  # plus schema:birthDate when exact
    "birthYear": KIN.birthYear,
    "birthPlace": SCHEMA.birthPlace,
    "deathDate": KIN.deathDatePhrase,  # plus schema:deathDate when exact
    "deathYear": KIN.deathYear,
    "deathPlace": SCHEMA.deathPlace,
    "marriageDate": KIN.marriageDate,
    "marriageYear": KIN.marriageYear,
    "marriagePlace": KIN.marriagePlace,
    "assertedFrom": KIN.assertedFrom,
    # Object properties
    "hasSex": KIN.hasSex,
    "hasFather": KIN.hasFather,
    "isFatherOf": KIN.isFatherOf,
    "hasMother": KIN.hasMother,
    "isMotherOf": KIN.isMotherOf,
    "hasParent": SCHEMA.parent,
    "isParentOf": SCHEMA.children,
    "hasAncestor": KIN.hasAncestor,
    "isAncestorOf": KIN.isAncestorOf,
    "hasGrandparent": KIN.hasGrandparent,
    "isGrandparentOf": KIN.isGrandparentOf,
    "hasGrandfather": KIN.hasGrandfather,
    "isGrandfatherOf": KIN.isGrandfatherOf,
    "hasGrandmother": KIN.hasGrandmother,
    "isGrandmotherOf": KIN.isGrandmotherOf,
    "hasGreatGrandparent": KIN.hasGreatGrandparent,
    "isGreatGrandparentOf": KIN.isGreatGrandparentOf,
    "hasSibling": KIN.hasFullSibling,
    "isSiblingOf": None,
    "hasBrother": KIN.hasFullBrother,
    "isBrotherOf": KIN.isFullBrotherOf,
    "hasSister": KIN.hasFullSister,
    "isSisterOf": KIN.isFullSisterOf,
    "hasHalfSibling": KIN.hasHalfSibling,
    "isHalfSiblingOf": None,
    "hasHalfBrother": KIN.hasHalfBrother,
    "isHalfBrotherOf": KIN.isHalfBrotherOf,
    "hasHalfSister": KIN.hasHalfSister,
    "isHalfSisterOf": KIN.isHalfSisterOf,
    "hasUncle": KIN.hasUncle,
    "isUncleOf": KIN.isUncleOf,
    "hasAunt": KIN.hasAunt,
    "isAuntOf": KIN.isAuntOf,
    "hasFirstCousin": KIN.hasFirstCousin,
    "isFirstCousinOf": None,
    "hasSpouse": SCHEMA.spouse,
    "hasPartner": KIN.hasPartner,
    "hasNieceOrNephew": KIN.hasNieceOrNephew,
    "hasAuntOrUncle": KIN.hasAuntOrUncle,
    "hasGreatAuntOrUncle": KIN.hasGreatAuntOrUncle,
    "hasGrandNieceOrNephew": KIN.hasGrandNieceOrNephew,
    "hasSecondCousin": KIN.hasSecondCousin,
    "hasThirdCousin": KIN.hasThirdCousin,
    "hasFirstCousinOnceRemoved": KIN.hasFirstCousinOnceRemoved,
    "hasSecondCousinOnceRemoved": KIN.hasSecondCousinOnceRemoved,
    "hasParentInLaw": KIN.hasParentInLaw,
    "hasChildInLaw": KIN.hasChildInLaw,
    "hasSiblingInLaw": KIN.hasSiblingInLaw,
}

# Recorded date phrase -> exact schema.org date, when the phrase is exact.
DATE_SPLIT = {
    URIRef(OLD + "birthDate"): SCHEMA.birthDate,
    URIRef(OLD + "deathDate"): SCHEMA.deathDate,
}


class MigrationError(ValueError):
    pass


def map_term(term):
    if isinstance(term, URIRef) and str(term).startswith(OLD):
        name = str(term)[len(OLD) :]
        if name not in MAPPING:
            raise MigrationError(f"{term} is not in the mapping table; nothing was written.")
        new = MAPPING[name]
        if new is None:
            raise MigrationError(f"{term} is dropped by D37 and may not appear in base facts or edits.")
        return new
    return term


def map_triple(triple: tuple) -> list[tuple]:
    """One old triple as one or two new triples (a date also gets its exact form)."""
    subject, predicate, obj = triple
    mapped = [(map_term(subject), map_term(predicate), map_term(obj))]
    if predicate in DATE_SPLIT and isinstance(obj, Literal):
        exact = exact_date(str(obj))
        if exact is not None:
            mapped.append((map_term(subject), DATE_SPLIT[predicate], exact))
    return mapped


def migrate_facts(graph: Graph) -> Graph:
    out = Graph()
    bind_prefixes(out)
    for triple in graph:
        for new in map_triple(triple):
            out.add(new)
    return out


def migrate_edits(graph: Graph) -> tuple[Graph, int]:
    """Additions mapped like facts; each retraction mapped and rehashed."""
    additions, retractions = split_edits(graph)
    leftovers = {s for s in graph.subjects(RDF.type, RETRACTION)} - set(retractions.values())
    if leftovers:
        raise MigrationError(f"Incomplete app:Retraction nodes: {sorted(map(str, leftovers))}")
    new_retractions: dict[tuple, URIRef] = {}
    rehashed = 0
    for old, node in retractions.items():
        hashed = node == _retraction_node(old)
        for index, new in enumerate(map_triple(old)):
            if hashed or index > 0:
                new_node = _retraction_node(new)
            else:
                new_node = node
            rehashed += new_node != node
            new_retractions[new] = new_node
    layers = Layers(base=Graph(), additions=migrate_facts(additions), retractions=new_retractions)
    return edits_graph(layers), rehashed


def leading_comments(path: Path) -> str:
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            lines.append(line)
        else:
            break
    return "\n".join(lines)


def remaining_old_terms(graph: Graph) -> int:
    return sum(1 for triple in graph for term in triple if str(term).startswith(OLD))


def _parse(path: Path) -> Graph:
    graph = Graph()
    if path.stat().st_size:
        graph.parse(path, format="turtle")
    return graph


def summary(before: Graph, after: Graph) -> str:
    split = Counter(str(p).rsplit("/", 1)[-1] for p in after.predicates() if p in DATE_SPLIT.values())
    extra = ", ".join(f"{n} schema:{name}" for name, n in sorted(split.items())) or "no exact dates"
    return f"{len(before)} -> {len(after)} triples ({extra})"


def migrate_file(path: Path, *, edits: bool, check: bool) -> None:
    before = _parse(path)
    if edits:
        after, rehashed = migrate_edits(before)
        note = f", {rehashed} retraction nodes rehashed"
    else:
        after, note = migrate_facts(before), ""
    if remaining_old_terms(after):
        raise MigrationError(f"{path}: old fhkb: terms remain after mapping.")
    print(f"{path}: {summary(before, after)}{note}")
    if not check:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(turtle_text(after, leading_comments(path)), encoding="utf-8")
        tmp.replace(path)


def migrate_folder(folder: Path, *, check: bool) -> None:
    for path in sorted(folder.glob("*.ttl")):
        if path.name == "derived.ttl":
            continue
        migrate_file(path, edits=path.name == "edits.ttl", check=check)
    if not check:
        result = materialize(folder, ROOT)
        print(f"{folder / 'derived.ttl'}: rebuilt, {result['derivedTriples']} triples")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("targets", nargs="+", type=Path, help="data folders (holding base.ttl) or single .ttl files")
    parser.add_argument("--check", action="store_true", help="report what would change and write nothing")
    args = parser.parse_args(argv)
    try:
        for target in args.targets:
            if target.is_dir():
                if not (target / "base.ttl").exists():
                    raise MigrationError(f"{target} has no base.ttl; is it a data folder?")
                migrate_folder(target, check=args.check)
            elif target.suffix == ".ttl" and target.exists():
                migrate_file(target, edits=target.name == "edits.ttl", check=args.check)
            else:
                raise MigrationError(f"{target} is neither a data folder nor a .ttl file.")
    except MigrationError as exc:
        print(f"migrate_d37: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
