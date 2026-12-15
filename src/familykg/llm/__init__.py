"""The one place that talks to a language model."""

from familykg.llm.client import LLMError, NoModel, chat

__all__ = ["LLMError", "NoModel", "chat"]
