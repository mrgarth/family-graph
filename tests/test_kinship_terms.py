"""Kinship phrases and the parent-link classifier."""

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF, RDFS

from familykg.kinship import classify, pair_sentence, parse_kin_phrase, people_matching
from familykg.ns import KIN, SCHEMA


def test_parse_kin_phrases():
    cousin = parse_kin_phrase("cousins")
    assert cousin is not None
    assert (cousin.kind, cousin.degree, cousin.removal, cousin.half) == ("cousin", 1, 0, False)

    second = parse_kin_phrase("second cousins")
    assert second is not None and second.degree == 2 and second.removal == 0
    ordinal = parse_kin_phrase("2nd cousins")
    assert ordinal is not None and ordinal.degree == 2

    removed = parse_kin_phrase("first cousin once removed")
    assert removed is not None and (removed.degree, removed.removal) == (1, 1)
    twice = parse_kin_phrase("cousin twice removed")
    assert twice is not None and (twice.degree, twice.removal) == (1, 2)
    counted = parse_kin_phrase("third cousins three times removed")
    assert counted is not None and (counted.degree, counted.removal) == (3, 3)

    aunt = parse_kin_phrase("great-aunt")
    assert aunt is not None
    assert (aunt.kind, aunt.greats, aunt.sex) == ("aunt_uncle", 1, "female")
    uncle = parse_kin_phrase("great great uncle")
    assert uncle is not None and uncle.greats == 2 and uncle.sex == "male"

    grandfather = parse_kin_phrase("2nd great grandfather")
    assert grandfather is not None
    assert (grandfather.kind, grandfather.generation, grandfather.sex) == ("lineal_up", 4, "male")

    niece = parse_kin_phrase("nieces")
    assert niece is not None
    assert (niece.kind, niece.greats, niece.sex, niece.half) == ("niece_nephew", 0, "female", None)
    grandchild = parse_kin_phrase("grandchildren")
    assert grandchild is not None
    assert (grandchild.kind, grandchild.generation) == ("lineal_down", 2)

    any_cousin = parse_kin_phrase("any cousins")
    assert any_cousin is not None and any_cousin.kind == "any_cousin"
    half = parse_kin_phrase("half first cousins")
    assert half is not None and half.half is True and half.degree == 1

    assert parse_kin_phrase("nemesis") is None
    assert parse_kin_phrase("great brother") is None
    assert parse_kin_phrase("half father") is None


def test_classifier_on_a_tiny_tree():
    graph, people = _tiny_tree()
    assert _labels(graph, people["D"], people["E"]) == ["brother"]
    assert _labels(graph, people["E"], people["D"]) == ["sister"]
    assert _labels(graph, people["B"], people["C2"]) == ["half-brother"]
    assert _labels(graph, people["C"], people["D"]) == ["aunt"]
    assert _labels(graph, people["G"], people["E"]) == ["niece"]
    assert _labels(graph, people["E"], people["G"]) == ["aunt"]
    assert _labels(graph, people["D"], people["F"]) == ["first cousin"]
    assert _labels(graph, people["G"], people["H"]) == ["second cousin"]
    assert _labels(graph, people["G"], people["F"]) == ["first cousin once removed"]
    assert _labels(graph, people["F"], people["G"]) == ["first cousin once removed"]
    assert _labels(graph, people["C"], people["G"]) == ["great-aunt"]
    assert _labels(graph, people["G"], people["C"]) == ["great-niece"]
    assert _labels(graph, people["G"], people["B"]) == ["granddaughter"]
    assert _labels(graph, people["B"], people["G"]) == ["grandfather"]
    assert _labels(graph, people["A"], people["G"]) == ["great-grandfather"]
    assert _labels(graph, people["D"], people["F2"]) == ["half-first cousin"]
    assert _labels(graph, people["D"], people["W"]) == ["spouse"]
    assert _labels(graph, people["W"], people["D"]) == ["spouse"]
    assert _labels(graph, people["D"], people["Z"]) == []
    assert pair_sentence("D", "Z", []) == "No recorded blood or marriage link between D and Z."

    first = parse_kin_phrase("first cousins")
    assert first is not None
    first_labels = {label for _, label in people_matching(graph, people["D"], first).pairs}
    assert people["F"] in {person for person, _ in people_matching(graph, people["D"], first).pairs}
    assert people["F2"] not in {person for person, _ in people_matching(graph, people["D"], first).pairs}
    assert first_labels == {"first cousin"}

    half_term = parse_kin_phrase("half first cousins")
    assert half_term is not None
    half_people = {person for person, _ in people_matching(graph, people["D"], half_term).pairs}
    assert half_people == {people["F2"]}

    second = parse_kin_phrase("second cousins")
    assert second is not None
    assert {person for person, _ in people_matching(graph, people["G"], second).pairs} == {people["H"]}

    nieces = parse_kin_phrase("nieces")
    assert nieces is not None
    assert {person for person, _ in people_matching(graph, people["E"], nieces).pairs} == {people["G"]}
    assert people_matching(graph, people["E"], parse_kin_phrase("nephews")).pairs == ()

    great_aunts = parse_kin_phrase("great aunts")
    assert great_aunts is not None
    assert {person for person, _ in people_matching(graph, people["G"], great_aunts).pairs} == {people["C"]}

    grandchildren = parse_kin_phrase("grandchildren")
    assert grandchildren is not None
    grandchildren_of_b = {person for person, _ in people_matching(graph, people["B"], grandchildren).pairs}
    assert grandchildren_of_b == {people["G"]}
    grandsons = parse_kin_phrase("grandsons")
    assert grandsons is not None
    assert people_matching(graph, people["B"], grandsons).pairs == ()


def test_a_more_distant_path_is_named():
    graph = Graph()
    names = {}
    for name, sex in {
        "A": "male",
        "B": "male",
        "P": "male",
        "Q": "female",
        "M1": "female",
        "M2": "male",
        "GP1": "male",
        "GP2": "female",
        "U": "female",
        "V": "male",
        "GGP": "male",
        "GGM": "female",
    }.items():
        names[name] = _person(graph, name, sex)
    _child(graph, names["P"], names["GP1"], names["GP2"])
    _child(graph, names["Q"], names["GP1"], names["GP2"])
    _child(graph, names["U"], names["GGP"], names["GGM"])
    _child(graph, names["V"], names["GGP"], names["GGM"])
    _child(graph, names["A"], names["P"], names["M1"])
    _child(graph, names["B"], names["Q"], names["M2"])
    _child(graph, names["M1"], names["U"])
    _child(graph, names["M2"], names["V"])

    kin = classify(graph, names["A"], names["B"])
    assert [item.label for item in kin] == ["first cousin"]
    assert kin[0].also == ("second cousin",)
    sentence = pair_sentence("A", "B", kin)
    assert sentence == "A is B's first cousin. A more distant link is also recorded: second cousin."


def test_first_cousins_match_the_materialized_chain(sample_store):
    from conftest import P

    graph = sample_store.graph
    term = parse_kin_phrase("first cousins")
    assert term is not None
    matched = {person for person, _label in people_matching(graph, P["robert"], term).pairs}
    assert matched == set(graph.objects(P["robert"], KIN.hasFirstCousin)) == {P["catherine"]}


def _labels(graph: Graph, left: URIRef, right: URIRef) -> list[str]:
    return [kinship.label for kinship in classify(graph, left, right)]


def _tiny_tree() -> tuple[Graph, dict[str, URIRef]]:
    graph = Graph()
    sexes = {
        "A": "male",
        "M": "female",
        "B": "male",
        "C": "female",
        "C2": "male",
        "X": "female",
        "R": "female",
        "S": "male",
        "T": "female",
        "U": "male",
        "Y": "female",
        "D": "male",
        "E": "female",
        "F": "male",
        "G": "female",
        "H": "male",
        "F2": "female",
        "W": "female",
        "Z": "male",
    }
    people = {name: _person(graph, name, sex) for name, sex in sexes.items()}
    _child(graph, people["B"], people["A"], people["M"])
    _child(graph, people["C"], people["A"], people["M"])
    _child(graph, people["C2"], people["A"], people["X"])
    _child(graph, people["D"], people["B"], people["R"])
    _child(graph, people["E"], people["B"], people["R"])
    _child(graph, people["F"], people["C"], people["S"])
    _child(graph, people["G"], people["D"], people["T"])
    _child(graph, people["H"], people["F"], people["U"])
    _child(graph, people["F2"], people["C2"], people["Y"])
    graph.add((people["D"], SCHEMA.spouse, people["W"]))
    return graph, people


def _person(graph: Graph, name: str, sex: str | None) -> URIRef:
    iri = URIRef(f"http://ex/{name}")
    graph.add((iri, RDF.type, SCHEMA.Person))
    graph.add((iri, RDFS.label, Literal(name)))
    if sex == "male":
        graph.add((iri, KIN.hasSex, KIN.male))
    elif sex == "female":
        graph.add((iri, KIN.hasSex, KIN.female))
    return iri


def _child(graph: Graph, child: URIRef, *parents: URIRef) -> None:
    for parent in parents:
        graph.add((child, SCHEMA.parent, parent))


def _one(graph: Graph, label: str) -> URIRef:
    hits = [person for person in graph.subjects(RDFS.label, Literal(label)) if isinstance(person, URIRef)]
    assert len(hits) == 1, label
    return hits[0]
