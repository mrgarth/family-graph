"""Guardrails for SPARQL written by a model.

A query runs only if rdflib can parse it, it is a SELECT, CONSTRUCT, ASK or
DESCRIBE, it names no remote dataset (FROM / FROM NAMED) and no federated
SERVICE, and it is capped by a LIMIT. The checks read the parse tree and the
algebra, never the text with regular expressions. The LIMIT is enforced on the
algebra itself (a Slice node), so the shown text and the executed query agree.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from pyparsing import ParseException
from rdflib import Graph
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.parser import parseQuery, parseUpdate
from rdflib.plugins.sparql.parserutils import CompValue
from rdflib.plugins.sparql.sparql import Query

from familykg.ns import APP, FHKB, PERSON, SCHEMA

DEFAULT_LIMIT = 200
MAX_LIMIT = 1000
TIMEOUT_SECONDS = 20.0

ALLOWED = {
    "SelectQuery": "select",
    "ConstructQuery": "construct",
    "AskQuery": "ask",
    "DescribeQuery": "describe",
}

INIT_NS = {
    "fhkb": FHKB,
    "person": PERSON,
    "app": APP,
    "schema": SCHEMA,
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "owl": "http://www.w3.org/2002/07/owl#",
    "skos": "http://www.w3.org/2004/02/skos/core#",
}


class GuardError(ValueError):
    """The query may not run. The message is written to be fed back to the model."""


@dataclass
class Checked:
    text: str
    kind: str
    prepared: Query
    limit: int | None
    notes: list[str] = field(default_factory=list)


def _walk(node):
    if isinstance(node, CompValue):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, (list, tuple)):
        for item in node:
            yield from _walk(item)


def _value(node: CompValue, key: str):
    # CompValue.get returns the key itself for a missing key, so test membership.
    return node[key] if key in node else None


def check(query: str, *, default_limit: int = DEFAULT_LIMIT, max_limit: int = MAX_LIMIT) -> Checked:
    text = (query or "").strip()
    if not text:
        raise GuardError("The query is empty.")
    try:
        parsed = parseQuery(text)
    except ParseException as exc:
        try:
            parseUpdate(text)
        except ParseException:
            raise GuardError(f"The query does not parse: {exc}") from exc
        raise GuardError("Only read queries may run. SPARQL Update (INSERT, DELETE, LOAD, CLEAR, DROP, ...) is refused.") from exc
    body = parsed[1]
    kind = ALLOWED.get(getattr(body, "name", ""))
    if kind is None:
        raise GuardError(f"Only SELECT, CONSTRUCT, ASK or DESCRIBE may run, not {getattr(body, 'name', 'this')}.")
    if "datasetClause" in body:
        raise GuardError("FROM and FROM NAMED are refused: the query runs on the local graph only.")
    for node in _walk(body):
        if node.name == "ServiceGraphPattern":
            raise GuardError("SERVICE is refused: the query runs on the local graph only.")
    try:
        prepared = prepareQuery(text, initNs=INIT_NS)
    except Exception as exc:  # noqa: BLE001 - algebra errors (unknown prefix, bad aggregate) come in many types
        raise GuardError(f"The query does not compile: {exc}") from exc

    notes: list[str] = []
    limit: int | None = None
    if kind != "ask":
        top = prepared.algebra["p"]
        is_slice = isinstance(top, CompValue) and top.name == "Slice"
        if is_slice and _value(top, "length") is not None:
            limit = int(top["length"])
            if limit > max_limit:
                top["length"] = max_limit
                notes.append(f"LIMIT {limit} lowered to {max_limit}.")
                limit = max_limit
        else:
            start = int(_value(top, "start") or 0) if is_slice else 0
            inner = top["p"] if is_slice else top
            prepared.algebra["p"] = CompValue("Slice", p=inner, start=start, length=default_limit)
            limit = default_limit
            notes.append(f"No LIMIT was given; LIMIT {default_limit} was added.")
            if "valuesClause" not in body:
                text = text.rstrip() + f"\nLIMIT {default_limit}"
    return Checked(text=text, kind=kind, prepared=prepared, limit=limit, notes=notes)


class QueryTimeout(RuntimeError):
    """Raised inside the query when its time is up."""


class _DeadlineGraph(Graph):
    """The same store and namespaces, but every triple lookup checks a deadline.

    rdflib has no way to cancel a running query, and a Python thread cannot be
    killed. But every step of SPARQL evaluation, property paths included, reads
    the graph through ``triples()``. Checking the clock there makes an
    over-long query raise inside its own thread at its next lookup, so the work
    really stops instead of running on after the caller has given up. A single
    pure-Python step that never touches the graph (an app:isKin call, a sort)
    still finishes that step first.
    """

    def __init__(self, base: Graph, deadline: float):
        super().__init__(store=base.store, identifier=base.identifier, namespace_manager=base.namespace_manager)
        self._deadline = deadline

    def triples(self, triple):  # type: ignore[override]
        if time.monotonic() > self._deadline:
            raise QueryTimeout()
        for found in super().triples(triple):
            if time.monotonic() > self._deadline:
                raise QueryTimeout()
            yield found


def run(graph: Graph, checked: Checked, timeout: float = TIMEOUT_SECONDS):
    """Execute on ``graph`` with a time limit. Raises GuardError when the limit is hit.

    The query runs in a worker thread on a view of the graph that stops the
    evaluation itself once the deadline passes (see _DeadlineGraph). The join
    below waits a little longer than the deadline as a backstop.
    """
    box: dict = {}
    bounded = _DeadlineGraph(graph, time.monotonic() + timeout)

    def work() -> None:
        try:
            result = bounded.query(checked.prepared)
            if checked.kind in {"select"}:
                box["rows"] = list(result)
                box["vars"] = list(result.vars or [])
            elif checked.kind == "ask":
                box["ask"] = bool(result.askAnswer)
            box["result"] = result
        except QueryTimeout:
            box["timeout"] = True
        except Exception as exc:  # noqa: BLE001
            box["error"] = exc

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(timeout + 5)
    message = (
        f"The query took longer than {timeout:.0f} seconds and was stopped. "
        "Narrow it, or avoid unbounded property paths over every person."
    )
    if thread.is_alive() or box.get("timeout"):
        raise GuardError(message)
    if "error" in box:
        raise GuardError(f"The query failed while running: {box['error']}")
    return box
