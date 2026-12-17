"""Answer a question: resolve people, write SPARQL, guard it, run it, answer.

    1. Entity resolution (familykg.rag.resolve). Ambiguous → ask the user.
    2. Text-to-SPARQL: the model gets the TBox summary, the kinship vocabulary,
       the resolved IRIs as VALUES bindings, and few-shot examples.
    3. Guardrails (familykg.rag.guard), then run read-only on the graph.
       A parse error, a refused query, a runtime error or no rows is sent back
       to the model, at most MAX_RETRIES times.
    4. If SPARQL still fails: extract a 2-hop neighbourhood of the resolved
       people as Turtle and let the model answer from it (path "subgraph").
    5. The model writes a plain answer from the results only.

Every stage lands in the returned trace and in ask-log.jsonl.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from rdflib import Graph, URIRef
from rdflib.namespace import RDF, RDFS
from rdflib.plugins.sparql import prepareQuery

from familykg.llm import LLMError, NoModel, chat
from familykg.ns import KIN, SCHEMA
from familykg.paths import ask_log_path
from familykg.rag.guard import GuardError, check, run
from familykg.rag.resolve import PersonIndex, Resolution
from familykg.rag.tbox import tbox_summary, vocabulary_summary
from familykg.settings import load_settings
from familykg.store import result_json
from familykg.turtle_io import bind_prefixes, turtle_text

MAX_RETRIES = 2
SUBGRAPH_HOPS = 2
MAX_ROWS_TO_MODEL = 150
EXAMPLES = Path(__file__).parent / "examples"
_FENCE = re.compile(r"```(?:sparql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)

Chat = Callable[[str, list[dict]], str]

SPARQL_SYSTEM = """\
You write one SPARQL 1.1 query that answers a question about a family tree
stored as RDF. The query runs in rdflib on a graph where kinship has already
been materialized by an OWL 2 RL reasoner: inverses, transitive ancestors,
symmetric spouses and siblings, and every property chain below are asserted
triples, so query them directly instead of writing long property paths.

Rules
- Use only the classes, properties and functions listed here. Never invent a
  property. Prefixes schema:, kin:, person:, app:, rdf:, rdfs:, xsd:, owl:
  are predeclared, but write PREFIX lines anyway.
- Two vocabularies: schema: for schema:Person, names (schema:givenName,
  schema:familyName), birth and death places, exact dates, schema:parent,
  schema:children, schema:sibling and schema:spouse; kin: for everything
  else (kin:hasFather, kin:hasAncestor, kin:hasFirstCousin, kin:hasSex,
  kin:Marriage, kin:birthYear, kin:birthDatePhrase, ...). Use the prefix the
  ontology below gives each term.
- Dates: kin:birthDatePhrase / kin:deathDatePhrase hold the date as
  recorded ("12 Mar 1841", "ABT 1850") and are the ones to show.
  schema:birthDate / schema:deathDate exist only for exact dates. Compare and
  sort years with kin:birthYear / kin:deathYear.
- People the question names have been resolved for you. Bind them with the
  VALUES clause you are given (inside WHERE). Do not match people by name
  strings unless the question gives only a surname or a place.
- Return each person's rdfs:label as ?xLabel next to ?x, and useful years
  (kin:birthYear, kin:deathYear). Use OPTIONAL for facts that may be missing.
- SELECT for lists and facts, ASK for a plain yes/no, CONSTRUCT when the
  answer is a set of links. Add ORDER BY where order helps, and a LIMIT.
- Use ASK only when the question is yes/no about people it names ("Is A
  B's cousin?"). A yes/no question about whether anyone or anything exists
  ("Did anyone marry twice?", "Was someone born in X?") is a SELECT that
  lists who or what, so the answer can say yes and name them.
- Read only: never INSERT, DELETE, LOAD, SERVICE or FROM.
- A person with no kin:deathDatePhrase and no kin:deathYear is presumed living.
- "Born in X" / "died in X": match CONTAINS(LCASE(STR(?place)), "x").
- kin:hasFullSibling, kin:hasFirstCousin and the chains built on them cover
  full-blood relatives only. Half-siblings are kin:hasHalfSibling. For any
  other relationship (half-cousins, great-great-, cousins removed further
  than the properties name) use the app functions.
- For "how is A related to B" use app:kinship in both directions.
- For a parent-child tree (ancestors, descendants) return ?child ?childLabel
  ?parent ?parentLabel rows so the app can draw it.

App functions (SPARQL extension functions)
- app:kinship(?a, ?b) → string: what ?a is to ?b, e.g. "second cousin once
  removed", "half-brother", "great-grandmother", "spouse"; several links are
  joined with "; "; "" when no link is recorded.
- app:isKin(?a, ?b, "term") → boolean: true when ?a is ?b's <term>. Terms:
  parent, father, mother, child, son, daughter, grandparent, grandson,
  great-grandmother, sibling, brother, sister, half-sister, uncle, aunt,
  great-aunt, niece, nephew, great-nephew, cousin (= first cousin), second
  cousin, third cousin once removed, half first cousin, any cousin, spouse.
  Expensive: test candidates from one schema:Person pattern, not a cross join.

Reply with exactly one ```sparql fenced block. After it, one line starting
"Why:" that says in plain words what the query does.

## Ontology (TBox)
{tbox}

## Kinship vocabulary (SKOS concepts and the property each points to)
{vocabulary}

## Examples
{examples}
"""

ANSWER_SYSTEM = """\
You answer a question about a family tree using only the query results you are
given. Write a short plain-language answer (one to four sentences, or a short
list). Name people by their labels, e.g. "Ada Quillfeather (1922)". Do not add
facts that are not in the results. If the results are empty, say that the tree
records no one who matches. If a result looks limited (LIMIT reached), say so.
Do not mention SPARQL, IRIs or variable names."""

SUBGRAPH_SYSTEM = """\
You answer a question about a family tree. A database query could not answer
it, so you are given the neighbourhood of the people named in the question as
RDF Turtle (base facts and materialized kinship, using schema.org and kin: terms).
Answer only from these triples. Start with: "I could not answer this with a
query, so I read the family graph around {names} directly." Then answer in
one to four plain sentences. If the triples do not contain the answer, say so.
Name people by their rdfs:label."""


NO_FALLBACK_ANSWER = (
    "I could not answer this with a query. The question names no one in the tree, so I did not fall back to "
    "reading the graph directly: that would mean sending the whole family tree to the model. Try naming a "
    "person, or rephrasing the question."
)


@dataclass
class Attempt:
    sparql: str
    why: str = ""
    error: str | None = None
    rows: int | None = None
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"sparql": self.sparql, "why": self.why, "error": self.error, "rows": self.rows, "notes": self.notes}


def few_shot_examples() -> str:
    blocks = []
    for path in sorted(EXAMPLES.glob("*.rq")):
        blocks.append(f"```sparql\n{path.read_text(encoding='utf-8').strip()}\n```")
    return "\n\n".join(blocks)


def sparql_system_prompt() -> str:
    return SPARQL_SYSTEM.format(tbox=tbox_summary(), vocabulary=vocabulary_summary(), examples=few_shot_examples())


def values_block(resolution: Resolution, graph: Graph) -> str:
    if not resolution.people and not resolution.surnames:
        return "The question names no specific person."
    lines = []
    for n, mention in enumerate([m for m in resolution.mentions if m.resolved], start=1):
        label = graph.value(URIRef(mention.resolved), RDFS.label)
        lines.append(f'VALUES ?person{n} {{ <{mention.resolved}> }}   # "{mention.text}" = {label}')
    for surname in resolution.surnames:
        lines.append(f'# "{surname}" is a family name shared by several people: filter on schema:familyName.')
    return "\n".join(lines)


def sparql_user_message(question: str, resolution: Resolution, graph: Graph) -> str:
    return f"Question: {question}\n\nResolved people (use these IRIs):\n{values_block(resolution, graph)}"


def extract_sparql(reply: str) -> tuple[str, str]:
    match = _FENCE.search(reply)
    query = (match.group(1) if match else reply).strip()
    why = ""
    found = re.search(r"^\s*Why:\s*(.+)$", reply, re.MULTILINE)
    if found:
        why = found.group(1).strip()
    return query, why


def results_text(result: dict) -> str:
    kind = result.get("kind")
    if kind == "ask":
        return f"ASK result: {'yes' if result['boolean'] else 'no'}"
    if kind == "construct":
        rows = result["triples"][:MAX_ROWS_TO_MODEL]
        lines = [f"{r['s']['label']} | {r['p']['label']} | {r['o']['label']}" for r in rows]
        more = len(result["triples"]) - len(rows)
        return "\n".join(lines + ([f"... {more} more triples"] if more > 0 else [])) or "(no triples)"
    variables = [v for v in result.get("variables", [])]
    rows = result.get("rows", [])
    if not rows:
        return "(no rows)"
    shown = rows[:MAX_ROWS_TO_MODEL]
    lines = [" | ".join(variables)]
    for row in shown:
        lines.append(" | ".join(row[v]["label"] if v in row else "" for v in variables))
    if len(rows) > len(shown):
        lines.append(f"... {len(rows) - len(shown)} more rows")
    # Warn about a cut-off list only when the guard imposed the LIMIT. A LIMIT
    # the model chose ("the oldest", "the top 5", LIMIT 1) is part of the answer.
    if result.get("notes") and result.get("limit") and len(rows) >= result["limit"]:
        lines.append(f"(only the first {result['limit']} rows were returned; there may be more)")
    return "\n".join(lines)


def _nonempty(result: dict) -> bool:
    kind = result.get("kind")
    if kind == "ask":
        return True
    if kind == "construct":
        return bool(result.get("triples"))
    return bool(result.get("rows"))


_KIN_PATH = "(schema:parent|schema:children|schema:spouse|kin:hasFullSibling|kin:hasHalfSibling)"
_NEIGHBOURS = {
    hops: prepareQuery(
        "SELECT DISTINCT ?n WHERE { "
        + " UNION ".join(["{ BIND(?start AS ?n) }"] + ["{ ?start " + "/".join([_KIN_PATH] * k) + " ?n }" for k in range(1, hops + 1)])
        + " }",
        initNs={"kin": KIN, "schema": SCHEMA},
    )
    for hops in (1, 2, 3)
}


def neighbourhood(graph: Graph, people: list[str], hops: int = SUBGRAPH_HOPS) -> Graph:
    """People within ``hops`` parent/child/spouse/sibling steps, with their facts and kinship."""
    nodes: set = set()
    for person in people:
        nodes |= {row[0] for row in graph.query(_NEIGHBOURS[hops], initBindings={"start": URIRef(person)})}
    sub = Graph()
    bind_prefixes(sub)
    keep_literals = {RDFS.label, KIN.birthDatePhrase, KIN.birthYear, SCHEMA.birthPlace, KIN.deathDatePhrase, KIN.deathYear, SCHEMA.deathPlace, SCHEMA.familyName, SCHEMA.givenName, SCHEMA.alternateName}
    for node in nodes:
        for s, p, o in graph.triples((node, None, None)):
            if p in keep_literals or p in (RDF.type, KIN.hasSex) or (isinstance(o, URIRef) and o in nodes and str(p).startswith((str(KIN), str(SCHEMA)))):
                sub.add((s, p, o))
        for marriage in graph.subjects(KIN.hasPartner, node):
            for triple in graph.triples((marriage, None, None)):
                sub.add(triple)
    return sub


def log_entry(data: Path | None, entry: dict) -> None:
    if data is None:
        return
    path = ask_log_path(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _default_chat(system: str, messages: list[dict]) -> str:
    return chat(system, messages)


def answer_question(
    graph: Graph,
    question: str,
    *,
    choices: dict[str, str] | None = None,
    data: Path | None = None,
    chat_fn: Chat | None = None,
    model_name: str | None = None,
) -> dict:
    started = time.monotonic()
    chat_fn = chat_fn or _default_chat
    settings = load_settings()
    model_name = model_name or (settings.model if settings.ready else None)
    index = PersonIndex(graph)
    resolution = index.resolve(question, choices)
    trace: dict = {
        "question": question,
        "resolution": resolution.as_dict(),
        "attempts": [],
        "path": None,
        "sparql": None,
        "result": None,
        "subgraph": None,
        "answer": None,
        "model": model_name,
        "prompt": None,
    }

    def finish(status: str, **extra) -> dict:
        trace.update(status=status, seconds=round(time.monotonic() - started, 2), **extra)
        log_entry(
            data,
            {
                "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "question": question,
                "status": status,
                "path": trace["path"],
                "model": model_name,
                "people": resolution.people,
                "surnames": resolution.surnames,
                "attempts": trace["attempts"],
                "answer": trace["answer"],
                "seconds": trace["seconds"],
                "error": trace.get("error"),
            },
        )
        return trace

    if resolution.ambiguous:
        first = resolution.ambiguous[0]
        trace["clarify"] = {
            "mention": first.text,
            "message": f"Which {first.text} do you mean? {len(first.candidates)} people match.",
            "candidates": [c.as_dict() for c in first.candidates],
        }
        return finish("ambiguous")
    if not settings.ready and chat_fn is _default_chat:
        trace["error"] = "No model is configured. Add an API key on the System status tab, or write SPARQL yourself."
        return finish("no_model")

    system = sparql_system_prompt()
    user = sparql_user_message(question, resolution, graph)
    trace["prompt"] = {"system": system, "user": user}
    messages: list[dict] = [{"role": "user", "content": user}]
    last_query = None
    try:
        for attempt_no in range(MAX_RETRIES + 1):
            reply = chat_fn(system, messages)
            query, why = extract_sparql(reply)
            attempt = Attempt(query, why)
            trace["attempts"].append(attempt.as_dict())
            feedback = None
            try:
                checked = check(query)
                attempt.notes = checked.notes
                result = result_json(graph, checked, run(graph, checked))
                attempt.rows = len(result.get("rows") or result.get("triples") or []) if result["kind"] != "ask" else 1
                confirmed_empty = query == last_query and not resolution.people
                if _nonempty(result) or confirmed_empty:
                    # An empty result the model stands by is an answer when the
                    # question names nobody ("who was born in X?"). With named
                    # people it falls through to the subgraph fallback.
                    trace["attempts"][-1] = attempt.as_dict()
                    trace.update(path="sparql", sparql=checked.text, result=result)
                    break
                if query == last_query:
                    attempt.error = "no rows (model kept the same query)"
                    trace["attempts"][-1] = attempt.as_dict()
                    break
                feedback = (
                    "The query ran but returned no rows. Check the property directions and names against the "
                    "ontology, and whether the relationship needs app:isKin. If you are sure the answer is "
                    "empty, reply with exactly the same query."
                )
                attempt.error = "no rows"
            except GuardError as exc:
                attempt.error = str(exc)
                feedback = f"The query was refused or failed: {exc}\nWrite a corrected query."
            trace["attempts"][-1] = attempt.as_dict()
            last_query = query
            messages += [{"role": "assistant", "content": reply}, {"role": "user", "content": feedback}]

        if trace["path"] == "sparql":
            answer = chat_fn(
                ANSWER_SYSTEM,
                [{"role": "user", "content": f"Question: {question}\n\nQuery results:\n{results_text(trace['result'])}"}],
            )
            trace["answer"] = answer.strip()
            return finish("answered")

        if not resolution.people:
            # The fallback reads the neighbourhood of the people named. With no
            # one named it would be the whole tree, so it is refused instead
            # (R11; nothing is sent to the model).
            trace["path"] = "none"
            trace["answer"] = NO_FALLBACK_ANSWER
            return finish("unanswered")
        sub = neighbourhood(graph, resolution.people)
        names = ", ".join(str(graph.value(URIRef(p), RDFS.label)) for p in resolution.people)
        text = turtle_text(sub)
        trace["subgraph"] = {"triples": len(sub), "hops": SUBGRAPH_HOPS, "turtle": text}
        trace["path"] = "subgraph"
        answer = chat_fn(
            SUBGRAPH_SYSTEM.format(names=names),
            [{"role": "user", "content": f"Question: {question}\n\nTriples:\n{text}"}],
        )
        trace["answer"] = answer.strip()
        return finish("answered")
    except NoModel as exc:
        trace["error"] = str(exc)
        return finish("no_model")
    except LLMError as exc:
        trace["error"] = str(exc)
        return finish("error")
