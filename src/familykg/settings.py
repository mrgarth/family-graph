"""Model settings in the repository's .env file.

Keys:

    FAMILYKG_LLM_PROVIDER   anthropic (default) or openai (any OpenAI-compatible API)
    FAMILYKG_LLM_MODEL      default claude-sonnet-5-5 for anthropic
    FAMILYKG_LLM_API_KEY    the key; ANTHROPIC_API_KEY is used when this is empty
    FAMILYKG_LLM_BASE_URL   only for openai, e.g. https://api.openai.com/v1

Values in .env win over the process environment, so a key saved from the
System status tab takes effect at once. The key never leaves the server
unmasked: ``public()`` is what the API returns.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from familykg.paths import env_path

PROVIDERS = ("anthropic", "openai")
DEFAULT_PROVIDER = "anthropic"
DEFAULT_MODELS = {"anthropic": "claude-sonnet-5-5", "openai": ""}
KEYS = {
    "provider": "FAMILYKG_LLM_PROVIDER",
    "model": "FAMILYKG_LLM_MODEL",
    "api_key": "FAMILYKG_LLM_API_KEY",
    "base_url": "FAMILYKG_LLM_BASE_URL",
}


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    api_key: str
    base_url: str

    @property
    def ready(self) -> bool:
        if not self.api_key or not self.model:
            return False
        return self.provider == "anthropic" or bool(self.base_url)

    def public(self) -> dict:
        return {
            "provider": self.provider,
            "model": self.model,
            "baseUrl": self.base_url,
            "keySet": bool(self.api_key),
            "keyMasked": mask(self.api_key),
            "ready": self.ready,
        }


def mask(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 12:
        return "…" + key[-2:]
    return f"{key[:7]}…{key[-4:]}"


def read_env(path: Path | None = None) -> dict[str, str]:
    path = path or env_path()
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def load_settings(path: Path | None = None) -> Settings:
    file = read_env(path)

    def get(name: str) -> str:
        return (file.get(name) or os.environ.get(name) or "").strip()

    provider = get(KEYS["provider"]).lower() or DEFAULT_PROVIDER
    if provider not in PROVIDERS:
        provider = DEFAULT_PROVIDER
    key = get(KEYS["api_key"])
    if not key and provider == "anthropic":
        key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    model = get(KEYS["model"]) or DEFAULT_MODELS[provider]
    return Settings(provider, model, key, get(KEYS["base_url"]).rstrip("/"))


def save_settings(
    *,
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    path: Path | None = None,
) -> Settings:
    """Write the given fields to .env, keeping every other line. None leaves a field alone."""
    path = path or env_path()
    if provider is not None and provider not in PROVIDERS:
        raise ValueError(f"provider must be one of {', '.join(PROVIDERS)}")
    for name, value in (("model", model), ("api_key", api_key), ("base_url", base_url)):
        if value is not None and any(c in value for c in "\n\r"):
            raise ValueError(f"{name} may not contain a line break")
    updates = {
        KEYS["provider"]: provider,
        KEYS["model"]: model,
        KEYS["api_key"]: api_key,
        KEYS["base_url"]: base_url,
    }
    updates = {k: v.strip() for k, v in updates.items() if v is not None}
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else [
        "# Model settings for the family graph. Written by the System status tab.",
        "# This file holds an API key: it is git-ignored. Never commit it.",
    ]
    seen: set[str] = set()
    out: list[str] = []
    for line in lines:
        name = line.split("=", 1)[0].strip().removeprefix("export ").strip() if "=" in line and not line.lstrip().startswith("#") else None
        if name in updates:
            out.append(f"{name}={updates[name]}")
            seen.add(name)
        else:
            out.append(line)
    for name, value in updates.items():
        if name not in seen:
            out.append(f"{name}={value}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return load_settings(path)
