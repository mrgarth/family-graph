"""The HTTP API end to end on a temporary data folder."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from familykg import api, settings
from familykg.store import Store

from conftest import P


@pytest.fixture()
def client(tmp_path, monkeypatch):
    for name in ("FAMILYKG_LLM_API_KEY", "ANTHROPIC_API_KEY", "FAMILYKG_LLM_PROVIDER", "FAMILYKG_LLM_MODEL", "FAMILYKG_LLM_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env"
    monkeypatch.setattr(settings, "env_path", lambda root=None: env)
    api.set_store(Store(data=tmp_path / "user-data"))
    yield TestClient(api.app)
    api.set_store(None)


def test_fresh_install_is_empty(client):
    body = client.get("/api/health").json()
    assert body["empty"] is True and body["people"] == 0 and body["model"] is None
    assert client.get("/api/links").json() == {"links": []}


def test_load_sample_then_explore(client):
    body = client.post("/api/load-sample").json()
    assert body["people"] == 40 and body["stats"]["empty"] is False
    links = client.get("/api/links").json()["links"]
    assert len(links) == 40 and any(l["label"] == "Ada Quillfeather (1922)" for l in links)


def test_export_downloads_turtle(client):
    client.post("/api/load-sample")
    response = client.get("/api/export")
    assert response.status_code == 200
    assert "text/turtle" in response.headers["content-type"]
    assert "family-tree-" in response.headers["content-disposition"]
    assert "schema:Person" in response.text
    assert "app:Retraction" not in response.text.split("@prefix", 1)[-1]


def test_invalid_turtle_is_refused_with_violations(client):
    text = ("@prefix schema: <https://schema.org/> . @prefix kin: <https://w3id.org/family-graph/kin/> . @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
            "<urn:a> a schema:Person ; rdfs:label \"A\" ; kin:hasFather <urn:a> .")
    response = client.post("/api/import", json={"filename": "bad.ttl", "content": text})
    assert response.status_code == 422
    body = response.json()
    assert "does not conform" in body["error"]
    assert any("own ancestor" in v["text"] for v in body["violations"])
    assert client.get("/api/health").json()["empty"] is True


def test_edit_a_person(client):
    client.post("/api/load-sample")
    person = client.get("/api/person", params={"id": str(P["ada"])}).json()
    person["birthPlace"] = "Ottawa, Ontario, Canada"
    saved = client.post("/api/person", json=person).json()
    assert saved["person"]["birthPlace"] == "Ottawa, Ontario, Canada" and saved["stats"]["editTriples"] == 1
    person["father"] = str(P["robert"])
    refused = client.post("/api/person", json=person)
    assert refused.status_code == 422 and refused.json()["violations"]


def test_settings_never_return_the_key(client):
    key = "sk-ant-SECRET42-9z9z"
    body = client.post("/api/settings", json={"apiKey": key, "model": "claude-sonnet-5-5"}).json()
    assert body["keySet"] and body["keyMasked"] == "sk-ant-…9z9z"
    for path in ("/api/settings", "/api/health"):
        assert "SECRET42" not in client.get(path).text
    # An empty key field leaves the saved key alone.
    assert client.post("/api/settings", json={"apiKey": "", "model": "other"}).json()["keySet"]
    assert client.post("/api/settings", json={"provider": "local-llm"}).status_code == 400


def test_sparql_endpoint_is_guarded(client):
    client.post("/api/load-sample")
    ok = client.post("/api/sparql", json={"query": "SELECT ?x WHERE { ?x a schema:Person }"}).json()
    assert len(ok["rows"]) == 40
    refused = client.post("/api/sparql", json={"query": "DELETE WHERE { ?s ?p ?o }"})
    assert refused.status_code == 400 and "Only read queries" in refused.json()["error"]


def test_ask_without_a_model_explains(client):
    client.post("/api/load-sample")
    body = client.post("/api/ask", json={"question": "Who are Ada Quillfeather's second cousins?"}).json()
    assert body["status"] == "no_model" and body["resolution"]["people"] == [str(P["ada"])]
    ambiguous = client.post("/api/ask", json={"question": "Who is Thomas?"}).json()
    assert ambiguous["status"] == "ambiguous"
    log = client.get("/api/ask-log").json()["entries"]
    assert [e["status"] for e in log] == ["ambiguous", "no_model"]
