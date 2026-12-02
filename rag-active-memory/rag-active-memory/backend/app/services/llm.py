"""LLM provider interface plus the Google Gemini implementation (Google Gen AI SDK).

The structured-output path asks Gemini for JSON that matches a Pydantic model's JSON schema, then
validates the text with Pydantic ourselves. A validation failure raises `LLMOutputError`, and every
caller has a safe fallback for that case.
"""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """The provider could not be reached or returned an error."""


class LLMNotConfigured(LLMError):
    pass


class LLMOutputError(LLMError):
    """The provider answered, but the output did not match the expected schema."""


class LLMProvider(ABC):
    name: str = "base"

    @property
    @abstractmethod
    def model(self) -> str: ...

    @property
    def configured(self) -> bool:
        return True

    @abstractmethod
    def generate_text(self, system: str, prompt: str, temperature: float = 0.2) -> str: ...

    @abstractmethod
    def generate_structured(self, system: str, prompt: str, schema: type[T], temperature: float = 0.0) -> T: ...

    def status(self) -> dict:
        return {"provider": self.name, "model": self.model, "configured": self.configured}


def parse_structured(raw: str, schema: type[T]) -> T:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    try:
        return schema.model_validate_json(text)
    except ValidationError as exc:
        raise LLMOutputError(f"Model output did not match {schema.__name__}: {exc.error_count()} error(s)") from exc


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model_getter: Callable[[], str], fallback_models: list[str] | None = None):
        self._api_key = api_key
        self._model_getter = model_getter
        self._fallback_models = fallback_models or []
        self.last_model_used: str | None = None
        self._client = None
        if api_key:
            from google import genai

            self._client = genai.Client(api_key=api_key)

    @property
    def model(self) -> str:
        return self._model_getter()

    @property
    def configured(self) -> bool:
        return self._client is not None

    def _call(self, system: str, prompt: str, config_extra: dict, temperature: float) -> str:
        if self._client is None:
            raise LLMNotConfigured(
                "Gemini is not configured. Set GEMINI_API_KEY in backend/.env and restart the backend."
            )
        from google.genai import errors, types

        config = types.GenerateContentConfig(system_instruction=system, temperature=temperature, **config_extra)
        # Try the selected model first; if it is overloaded (429/503), fall back to the configured alternatives.
        models = [self.model] + [m for m in self._fallback_models if m != self.model]
        last_exc: Exception | None = None
        for model in models:
            for attempt in range(2):
                try:
                    response = self._client.models.generate_content(model=model, contents=prompt, config=config)
                    if model != self.model:
                        logger.info("Used fallback model %s because %s was unavailable", model, self.model)
                    self.last_model_used = model
                    return response.text or ""
                except errors.APIError as exc:
                    last_exc = exc
                    if getattr(exc, "code", None) in (429, 500, 503):
                        if attempt == 0:
                            time.sleep(1.5)
                            continue
                        break  # overloaded: try the next model
                    raise LLMError(f"Gemini request failed: {getattr(exc, 'message', None) or exc}") from exc
                except Exception as exc:  # network errors etc.
                    raise LLMError(f"Gemini request failed: {exc}") from exc
        message = getattr(last_exc, "message", None) or str(last_exc)
        raise LLMError(f"Gemini request failed: {message}")

    def generate_text(self, system: str, prompt: str, temperature: float = 0.2) -> str:
        return self._call(system, prompt, {}, temperature)

    def generate_structured(self, system: str, prompt: str, schema: type[T], temperature: float = 0.0) -> T:
        raw = self._call(
            system,
            prompt,
            {"response_mime_type": "application/json", "response_json_schema": schema.model_json_schema()},
            temperature,
        )
        return parse_structured(raw, schema)


class MockLLMProvider(LLMProvider):
    """Deterministic provider for tests.

    `handlers` maps a schema class name (or "text") to either a value or a callable
    `(system, prompt) -> value`. Values may be dicts, JSON strings, or model instances.
    """

    name = "mock"

    def __init__(self, handlers: dict | None = None):
        self.handlers: dict = handlers or {}
        self.calls: list[dict] = []

    @property
    def model(self) -> str:
        return "mock-model"

    def _resolve(self, key: str, system: str, prompt: str):
        self.calls.append({"key": key, "system": system, "prompt": prompt})
        if key not in self.handlers:
            raise LLMError(f"MockLLMProvider has no handler for {key}")
        handler = self.handlers[key]
        return handler(system, prompt) if callable(handler) else handler

    def generate_text(self, system: str, prompt: str, temperature: float = 0.2) -> str:
        return str(self._resolve("text", system, prompt))

    def generate_structured(self, system: str, prompt: str, schema: type[T], temperature: float = 0.0) -> T:
        value = self._resolve(schema.__name__, system, prompt)
        if isinstance(value, schema):
            return value
        if isinstance(value, dict):
            value = json.dumps(value)
        return parse_structured(str(value), schema)
