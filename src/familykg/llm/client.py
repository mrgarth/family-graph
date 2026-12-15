"""Chat with the configured model: Anthropic (default) or any OpenAI-compatible API.

Anthropic goes through the official ``anthropic`` SDK. An OpenAI-compatible
server is called over HTTP at ``<base_url>/chat/completions``.
"""

from __future__ import annotations

import anthropic
import httpx

from familykg.settings import Settings, load_settings

TIMEOUT_SECONDS = 120
MAX_TOKENS = 8000
# Models that accept server-side refusal fallbacks ("default" routing).
_FALLBACK_MODELS = {"claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-fable-5-2"}


class LLMError(RuntimeError):
    """The model could not be reached or did not answer usefully."""


class NoModel(LLMError):
    """No API key (or no model / base URL) is configured."""


def chat(system: str, messages: list[dict], *, settings: Settings | None = None, max_tokens: int = MAX_TOKENS) -> str:
    """System prompt plus alternating user/assistant messages in, reply text out.

    The system prompt is the stable part (ontology, vocabulary, examples), so it
    is marked for prompt caching on Anthropic.
    """
    settings = settings or load_settings()
    if not settings.ready:
        raise NoModel("No model is configured. Add an API key on the System status tab.")
    if settings.provider == "anthropic":
        return _anthropic(settings, system, messages, max_tokens)
    return _openai(settings, system, messages, max_tokens)


def _anthropic(settings: Settings, system: str, messages: list[dict], max_tokens: int) -> str:
    client = anthropic.Anthropic(api_key=settings.api_key, timeout=TIMEOUT_SECONDS, max_retries=2)
    params = dict(
        model=settings.model,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=messages,
    )
    try:
        if settings.model in _FALLBACK_MODELS:
            response = client.beta.messages.create(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params
            )
        else:
            response = client.messages.create(**params)
    except anthropic.AuthenticationError as exc:
        raise LLMError("The API key was refused. Check it on the System status tab.") from exc
    except anthropic.NotFoundError as exc:
        raise LLMError(f"The model {settings.model!r} was not found.") from exc
    except anthropic.RateLimitError as exc:
        raise LLMError("The model is rate-limited. Try again in a minute.") from exc
    except anthropic.APIStatusError as exc:
        raise LLMError(f"The model API returned {exc.status_code}: {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise LLMError("Could not reach the model API. Check the network connection.") from exc
    if response.stop_reason == "refusal":
        raise LLMError("The model declined to answer this request.")
    text = "".join(block.text for block in response.content if block.type == "text")
    if not text.strip():
        raise LLMError("The model returned no text.")
    return text


def _openai(settings: Settings, system: str, messages: list[dict], max_tokens: int) -> str:
    url = settings.base_url + "/chat/completions"
    payload = {
        "model": settings.model,
        "max_tokens": max_tokens,
        "messages": [{"role": "system", "content": system}, *messages],
    }
    try:
        response = httpx.post(
            url,
            headers={"Authorization": f"Bearer {settings.api_key}"},
            json=payload,
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return str(response.json()["choices"][0]["message"]["content"])
    except httpx.HTTPStatusError as exc:
        raise LLMError(f"The model API returned {exc.response.status_code}: {exc.response.text[:300]}") from exc
    except Exception as exc:  # noqa: BLE001 - transport and shape failures are reported alike
        raise LLMError(f"The model call failed: {exc}") from exc
