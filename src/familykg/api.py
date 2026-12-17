"""Local HTTP API: graph, import, edit, ask, SPARQL, settings."""

from __future__ import annotations

import threading

from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from rdflib import URIRef

from familykg.edits import EditError, PersonForm, apply_person_edit, delete_person, read_person
from familykg.exporting import ExportError, default_export_name, export_turtle
from familykg.facts import load_base_graph
from familykg.importing import ImportRefused, import_text, load_sample
from familykg.links import person_links
from familykg.materialize import MaterializeTimeout, materialize, timeout_prompt
from familykg.paths import ask_log_path, repo_root
from familykg.rag.guard import GuardError
from familykg.rag.pipeline import answer_question
from familykg.settings import load_settings, save_settings
from familykg.store import Store

app = FastAPI(title="Family graph", version="0.2.0")
_store: Store | None = None
_write_lock = threading.Lock()


def get_store() -> Store:
    global _store
    if _store is None:
        _store = Store(repo_root())
    return _store


def set_store(store: Store | None) -> None:
    """Tests point the API at a temporary data folder."""
    global _store
    _store = store


def _error(status: int, message: str, **extra) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": message, **extra})


def _timeout_body(exc: MaterializeTimeout, **extra) -> dict:
    return {
        "materialize": "timeout",
        "rounds": exc.rounds,
        "seconds": round(exc.seconds, 3),
        "budget": exc.budget,
        "prompt": timeout_prompt(exc).removesuffix(" Continue? [y/N]"),
        "error": str(exc),
        **extra,
    }


def _rematerialize(store: Store, *, time_limit: float | None | object = None, unlimited: bool = False) -> dict:
    if unlimited:
        materialize(store.data, store.root, time_limit=None)
    else:
        materialize(store.data, store.root)
    return store.load()


# --- status -----------------------------------------------------------------


@app.get("/api/health")
def health() -> dict:
    stats = get_store().stats()
    settings = load_settings()
    return {"ok": True, **stats, "model": settings.model if settings.ready else None, "provider": settings.provider}


@app.get("/api/links")
def links() -> dict:
    return {"links": person_links(get_store().graph)}


@app.post("/api/reload")
def reload_files() -> dict:
    return get_store().load()


class RematerializeRequest(BaseModel):
    noTimeLimit: bool = False


@app.post("/api/rematerialize")
def rematerialize(body: RematerializeRequest | None = None):
    store = get_store()
    unlimited = bool(body and body.noTimeLimit)
    with _write_lock:
        try:
            return _rematerialize(store, unlimited=unlimited)
        except MaterializeTimeout as exc:
            return JSONResponse(status_code=202, content={**_timeout_body(exc), "stats": store.load()})


@app.post("/api/materialize/continue")
def continue_materialize():
    """Rerun materialize with no time limit after a timeout. The run is idempotent."""
    store = get_store()
    with _write_lock:
        stats = _rematerialize(store, unlimited=True)
    return stats


# --- settings ---------------------------------------------------------------


class SettingsRequest(BaseModel):
    provider: str | None = None
    model: str | None = None
    apiKey: str | None = None
    baseUrl: str | None = None


@app.get("/api/settings")
def get_settings() -> dict:
    return load_settings().public()


@app.post("/api/settings")
def post_settings(body: SettingsRequest):
    try:
        saved = save_settings(
            provider=body.provider,
            model=body.model,
            api_key=body.apiKey if body.apiKey else None,
            base_url=body.baseUrl,
        )
    except ValueError as exc:
        return _error(400, str(exc))
    return saved.public()


# --- import -----------------------------------------------------------------


class ImportRequest(BaseModel):
    filename: str = Field(min_length=1)
    content: str
    clearEdits: bool = False


@app.post("/api/import")
def import_data(body: ImportRequest):
    store = get_store()
    with _write_lock:
        try:
            result = import_text(body.filename, body.content, store.data, store.root, clear_edits=body.clearEdits)
        except ImportRefused as exc:
            return _error(422, str(exc), violations=[v.as_dict() for v in exc.violations])
        except MaterializeTimeout as exc:
            stats = store.load()
            return JSONResponse(
                status_code=202,
                content={
                    "ok": True,
                    **_timeout_body(exc),
                    "stats": stats,
                    "saved": True,
                },
            )
        stats = store.load()
    return {"ok": True, **result.as_dict(), "stats": stats}


class SampleRequest(BaseModel):
    clearEdits: bool = False


@app.post("/api/load-sample")
def load_sample_data(body: SampleRequest | None = None):
    store = get_store()
    with _write_lock:
        try:
            result = load_sample(store.data, store.root, clear_edits=bool(body and body.clearEdits))
        except MaterializeTimeout as exc:
            stats = store.load()
            return JSONResponse(
                status_code=202,
                content={"ok": True, **_timeout_body(exc), "stats": stats, "saved": True},
            )
        stats = store.load()
    return {"ok": True, **result.as_dict(), "stats": stats}


@app.get("/api/export")
def export_data():
    store = get_store()
    try:
        text = export_turtle(store.data, store.root)
    except ExportError as exc:
        return _error(422, str(exc), violations=[v.as_dict() for v in exc.violations])
    filename = default_export_name()
    return Response(
        content=text,
        media_type="text/turtle; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --- people -----------------------------------------------------------------


@app.get("/api/person")
def get_person(id: str):
    store = get_store()
    graph = load_base_graph(store.data)
    record = read_person(graph, URIRef(id))
    if not record["label"] and not record["givenName"]:
        return _error(404, f"No person {id}.")
    return record


class PersonRequest(BaseModel):
    id: str | None = None
    label: str = ""
    givenName: str = ""
    familyName: str = ""
    sex: str | None = None
    birthDate: str = ""
    birthPlace: str = ""
    deathDate: str = ""
    deathPlace: str = ""
    father: str | None = None
    mother: str | None = None
    spouses: list[str] = []
    alsoKnownAs: list[str] = []


@app.post("/api/person")
def save_person(body: PersonRequest):
    store = get_store()
    with _write_lock:
        try:
            saved = apply_person_edit(PersonForm.from_dict(body.model_dump()), store.data, store.root)
        except EditError as exc:
            return _error(422, str(exc), violations=[v.as_dict() for v in exc.violations])
        try:
            stats = _rematerialize(store)
        except MaterializeTimeout as exc:
            stats = store.load()
            record = read_person(load_base_graph(store.data), saved.person)
            return JSONResponse(
                status_code=202,
                content={
                    "ok": True,
                    **_timeout_body(exc),
                    "person": record,
                    "added": saved.added,
                    "removed": saved.removed,
                    "stats": stats,
                    "saved": True,
                },
            )
    record = read_person(load_base_graph(store.data), saved.person)
    return {"ok": True, "person": record, "added": saved.added, "removed": saved.removed, "stats": stats}


@app.delete("/api/person")
def remove_person(id: str):
    store = get_store()
    with _write_lock:
        try:
            removed = delete_person(id, store.data)
        except EditError as exc:
            return _error(404, str(exc))
        try:
            stats = _rematerialize(store)
        except MaterializeTimeout as exc:
            return JSONResponse(
                status_code=202,
                content={"ok": True, **_timeout_body(exc), "removed": removed, "stats": store.load(), "saved": True},
            )
    return {"ok": True, "removed": removed, "stats": stats}


# --- questions and SPARQL ---------------------------------------------------


class SparqlRequest(BaseModel):
    query: str = Field(min_length=1)


@app.post("/api/sparql")
def sparql(body: SparqlRequest):
    try:
        return get_store().query(body.query)
    except GuardError as exc:
        return JSONResponse(status_code=400, content={"kind": "error", "error": str(exc)})


class AskRequest(BaseModel):
    question: str = Field(min_length=1)
    choices: dict[str, str] = {}


@app.post("/api/ask")
def ask(body: AskRequest) -> dict:
    store = get_store()
    trace = answer_question(store.graph, body.question.strip(), choices=body.choices, data=store.data)
    trace["links"] = person_links(store.graph)
    return trace


@app.get("/api/ask-log")
def ask_log(limit: int = 50) -> dict:
    import json

    path = ask_log_path(get_store().data)
    if not path.exists():
        return {"entries": []}
    lines = path.read_text(encoding="utf-8").splitlines()[-max(1, min(limit, 500)) :]
    entries = []
    for line in reversed(lines):
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    return {"entries": entries}
