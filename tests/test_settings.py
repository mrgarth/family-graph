"""Model settings in .env: defaults, saving, masking."""

from __future__ import annotations

from familykg import settings as settings_mod
from familykg.settings import load_settings, mask, read_env, save_settings


def _clean(monkeypatch):
    for name in ("FAMILYKG_LLM_PROVIDER", "FAMILYKG_LLM_MODEL", "FAMILYKG_LLM_API_KEY", "FAMILYKG_LLM_BASE_URL", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_defaults_without_a_file(tmp_path, monkeypatch):
    _clean(monkeypatch)
    s = load_settings(tmp_path / ".env")
    assert (s.provider, s.model, s.api_key, s.ready) == ("anthropic", "claude-sonnet-5-5", "", False)


def test_anthropic_key_from_the_environment(tmp_path, monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-from-env-1234")
    assert load_settings(tmp_path / ".env").ready


def test_save_keeps_other_lines_and_masks(tmp_path, monkeypatch):
    _clean(monkeypatch)
    env = tmp_path / ".env"
    env.write_text("# mine\nOTHER=1\nFAMILYKG_LLM_MODEL=old\n")
    saved = save_settings(api_key="sk-ant-fake-0123-WXYZ", model="claude-sonnet-5-5", path=env)
    text = env.read_text()
    assert "# mine" in text and "OTHER=1" in text and "FAMILYKG_LLM_MODEL=claude-sonnet-5-5" in text
    assert text.count("FAMILYKG_LLM_MODEL") == 1
    public = saved.public()
    assert public["keyMasked"] == "sk-ant-…WXYZ" and "fake-0123" not in str(public)
    assert oct(env.stat().st_mode)[-3:] == "600"


def test_openai_compatible_needs_a_base_url(tmp_path, monkeypatch):
    _clean(monkeypatch)
    env = tmp_path / ".env"
    s = save_settings(provider="openai", api_key="k-123456789012345", model="gpt-x", path=env)
    assert not s.ready
    s = save_settings(base_url="https://llm.example.org/v1/", path=env)
    assert s.ready and s.base_url == "https://llm.example.org/v1"


def test_bad_values_are_refused(tmp_path):
    import pytest

    with pytest.raises(ValueError):
        save_settings(provider="local-llm", path=tmp_path / ".env")
    with pytest.raises(ValueError):
        save_settings(api_key="a\nFAMILYKG_LLM_BASE_URL=evil", path=tmp_path / ".env")


def test_read_env_handles_quotes_and_export(tmp_path):
    env = tmp_path / ".env"
    env.write_text('export A="x y"\nB=\'z\'\n#C=1\n')
    assert read_env(env) == {"A": "x y", "B": "z"}


def test_mask():
    assert mask("") == ""
    assert mask("short") == "…rt"
    assert settings_mod.mask("sk-ant-0123456789abcdef") == "sk-ant-…cdef"
