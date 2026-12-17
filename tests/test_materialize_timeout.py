"""Time budget, continue prompt, and no partial derived.ttl."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from familykg import api, materialize as materialize_mod, settings
from familykg.importing import load_sample
from familykg.materialize import MaterializeTimeout, materialize, timeout_prompt
from familykg.paths import derived_path
from familykg.store import Store

from conftest import P


def test_tiny_budget_raises_and_leaves_derived_untouched(sample_data):
    before = derived_path(sample_data).read_bytes()
    with pytest.raises(MaterializeTimeout) as caught:
        materialize(sample_data, time_limit=0)
    assert caught.value.rounds >= 1
    assert "Continue? [y/N]" in timeout_prompt(caught.value)
    assert derived_path(sample_data).read_bytes() == before


def test_cli_non_tty_fails_with_a_clear_message(sample_data, monkeypatch, capsys):
    from familykg import __main__ as cli

    monkeypatch.setenv("FAMILYKG_DATA_DIR", str(sample_data))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    monkeypatch.setattr(sys, "argv", ["familykg", "materialize", "--max-seconds", "0"])
    before = derived_path(sample_data).read_bytes()
    with pytest.raises(SystemExit) as caught:
        cli.main()
    assert caught.value.code == 1
    err = capsys.readouterr().out
    assert "still running after 0 s" in err
    assert "--no-time-limit" in err
    assert derived_path(sample_data).read_bytes() == before


def test_cli_tty_continue_reruns_without_a_budget(sample_data, monkeypatch, capsys):
    from familykg import __main__ as cli

    monkeypatch.setenv("FAMILYKG_DATA_DIR", str(sample_data))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: "y")
    monkeypatch.setattr(sys, "argv", ["familykg", "materialize", "--max-seconds", "0"])
    cli.main()
    out = capsys.readouterr().out
    assert "Materialized" in out
    assert derived_path(sample_data).exists()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    for name in ("FAMILYKG_LLM_API_KEY", "ANTHROPIC_API_KEY", "FAMILYKG_LLM_PROVIDER", "FAMILYKG_LLM_MODEL", "FAMILYKG_LLM_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env"
    monkeypatch.setattr(settings, "env_path", lambda root=None: env)
    data = tmp_path / "user-data"
    load_sample(data)
    api.set_store(Store(data=data))
    monkeypatch.setattr(materialize_mod, "DEFAULT_TIME_LIMIT", 0)
    yield TestClient(api.app), data
    api.set_store(None)


def test_api_timeout_state_and_continue(client):
    http, data = client
    before = derived_path(data).read_bytes()
    person = http.get("/api/person", params={"id": str(P["ada"])}).json()
    person["birthPlace"] = "Ottawa, Ontario, Canada"
    saved = http.post("/api/person", json=person)
    assert saved.status_code == 202
    body = saved.json()
    assert body["materialize"] == "timeout"
    assert body["saved"] is True
    assert body["person"]["birthPlace"] == "Ottawa, Ontario, Canada"
    assert isinstance(body["rounds"], int) and body["rounds"] >= 1
    assert "seconds" in body
    assert derived_path(data).read_bytes() == before
    continued = http.post("/api/materialize/continue")
    assert continued.status_code == 200
    assert continued.json()["derivedTriples"] > 0
    assert derived_path(data).stat().st_size > 0


def test_api_import_timeout_keeps_previous_derived(client):
    http, data = client
    before = derived_path(data).read_bytes()
    text = Path("sample-data/family.ttl").read_text(encoding="utf-8")
    response = http.post("/api/import", json={"filename": "family.ttl", "content": text})
    assert response.status_code == 202
    body = response.json()
    assert body["materialize"] == "timeout" and body["saved"] is True
    assert derived_path(data).read_bytes() == before
    assert (data / "base.ttl").exists()
