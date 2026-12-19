"""Provider-independent AI interface plus the Adaption AI implementation.

Adaption exposes an OpenAI-style chat-completions API:

* ``POST {base}/chat/completions``  (``Authorization: Bearer <key>``)
* ``GET  {base}/models``

This module uses only the standard library (``urllib``) so there is no extra
dependency, and every network call goes through ``AdaptionProvider._http`` so
tests can replace it with a fake (no real, billable requests in tests).

Security notes: the API key is read from the environment, is only ever placed
in the ``Authorization`` header, and never appears in logs, exceptions or the UI.
"""

from __future__ import annotations

import json
import os
import re
import socket
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List, Optional

from src.models import AIProviderResponse

DEFAULT_BASE_URL = "https://api.prod.adaptionlabs.ai/api/v1"
DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_RESPONSE_BYTES = 1_000_000  # bound what we are willing to read back


# --------------------------------------------------------------------------
# Errors (all carry user-presentable messages; none contain secrets)
# --------------------------------------------------------------------------


class AIProviderError(RuntimeError):
    """Base class: an AI provider call failed or is not configured."""


class AIConfigError(AIProviderError):
    """Missing/invalid local configuration (no key, no model)."""


class AIAuthError(AIProviderError):
    """The provider rejected the credentials (HTTP 401/403)."""


class AIRateLimitError(AIProviderError):
    """The provider asked us to slow down (HTTP 429)."""


class AIModelError(AIProviderError):
    """The configured model is unavailable (HTTP 404 / model errors)."""


class AITimeoutError(AIProviderError):
    """The request timed out."""


class AINetworkError(AIProviderError):
    """The provider could not be reached."""


class AIResponseError(AIProviderError):
    """The provider answered, but the answer was malformed or invalid."""


# --------------------------------------------------------------------------
# Abstract interface (unchanged from Phase 1)
# --------------------------------------------------------------------------


class AIProvider(ABC):
    """Abstract interface for LLM backends used by DealPilot."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable name of the configured provider."""

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when the provider has required runtime configuration."""

    @abstractmethod
    def generate_text(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.2,
    ) -> AIProviderResponse:
        """Generate a plain-text completion for the given prompt."""

    @abstractmethod
    def generate_structured(
        self,
        prompt: str,
        schema: Dict[str, Any],
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.0,
    ) -> AIProviderResponse:
        """Generate structured JSON output conforming to ``schema``."""

    def describe(self) -> str:
        """Short label for the UI, e.g. ``Adaption AI · <model>``."""
        return self.provider_name


class UnconfiguredAIProvider(AIProvider):
    """Safe default provider used when no credentials/model are configured."""

    def __init__(self, reason: str = "No AI provider is configured.") -> None:
        self.reason = reason

    @property
    def provider_name(self) -> str:
        return "unconfigured"

    def is_configured(self) -> bool:
        return False

    def generate_text(self, prompt: str, *, system_prompt: Optional[str] = None, temperature: float = 0.2) -> AIProviderResponse:
        raise AIConfigError(self.reason)

    def generate_structured(
        self, prompt: str, schema: Dict[str, Any], *, system_prompt: Optional[str] = None, temperature: float = 0.0
    ) -> AIProviderResponse:
        raise AIConfigError(self.reason)


# --------------------------------------------------------------------------
# Adaption provider
# --------------------------------------------------------------------------

HttpFn = Callable[[str, str, Optional[Dict[str, Any]], float], Dict[str, Any]]


def extract_json_object(text: str) -> Dict[str, Any]:
    """Pull the first JSON object out of model text (tolerates code fences)."""
    if not text or not text.strip():
        raise AIResponseError("The model returned an empty response.")
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end <= start:
            raise AIResponseError("The model response did not contain a JSON object.") from None
        try:
            data = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AIResponseError(f"The model response was not valid JSON ({exc.msg}).") from None
    if not isinstance(data, dict):
        raise AIResponseError("The model response JSON was not an object.")
    return data


class AdaptionProvider(AIProvider):
    """Adaption AI via its OpenAI-style HTTP API (no SDK dependency)."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: Optional[float] = None,
        http: Optional[HttpFn] = None,
    ) -> None:
        self._api_key = (api_key if api_key is not None else os.getenv("ADAPTION_API_KEY", "")).strip()
        self.model = (model if model is not None else os.getenv("ADAPTION_MODEL", "")).strip()
        self.base_url = (base_url or os.getenv("ADAPTION_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        if timeout is None:
            try:
                timeout = float(os.getenv("ADAPTION_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS))
            except ValueError:
                timeout = DEFAULT_TIMEOUT_SECONDS
        self.timeout = max(1.0, min(120.0, timeout))
        self._http: HttpFn = http or self._urllib_http

    # -- interface --------------------------------------------------------

    @property
    def provider_name(self) -> str:
        return "Adaption AI"

    def describe(self) -> str:
        return f"Adaption AI · {self.model}" if self.model else "Adaption AI"

    def is_configured(self) -> bool:
        return bool(self._api_key and self.model)

    def __repr__(self) -> str:  # never leak the key
        return f"AdaptionProvider(model={self.model!r}, configured={self.is_configured()})"

    def generate_text(
        self, prompt: str, *, system_prompt: Optional[str] = None, temperature: float = 0.2
    ) -> AIProviderResponse:
        data = self._chat(prompt, system_prompt, temperature)
        return self._envelope(data, structured=None)

    def generate_structured(
        self,
        prompt: str,
        schema: Dict[str, Any],
        *,
        system_prompt: Optional[str] = None,
        temperature: float = 0.0,
    ) -> AIProviderResponse:
        sys_prompt = (system_prompt or "") + (
            "\n\nReturn ONLY one JSON object that matches this JSON schema. "
            "No prose, no markdown fences.\nSchema:\n" + json.dumps(schema, separators=(",", ":"))
        )
        data = self._chat(prompt, sys_prompt.strip(), temperature, structured=True)
        text = self._content(data)
        return self._envelope(data, structured=extract_json_object(text))

    def list_models(self) -> List[str]:
        """Return available model IDs (``GET /models``). Needs only the API key."""
        if not self._api_key:
            raise AIConfigError("ADAPTION_API_KEY is not set.")
        data = self._http("GET", f"{self.base_url}/models", None, self.timeout)
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise AIResponseError("Unexpected /models response shape.")
        return [str(i["id"]) for i in items if isinstance(i, dict) and i.get("id")]

    # -- internals --------------------------------------------------------

    def _chat(self, prompt: str, system_prompt: Optional[str], temperature: float, *, structured: bool = False) -> Dict[str, Any]:
        if not self._api_key:
            raise AIConfigError("ADAPTION_API_KEY is not set. Add it to your .env file.")
        if not self.model:
            raise AIConfigError(
                "ADAPTION_MODEL is not set. Run `python -m src.ai_provider models` to list valid model IDs."
            )
        messages: List[Dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": max(0.0, min(2.0, float(temperature))),
            "max_tokens": 1500,
        }
        if structured:
            payload["response_format"] = {"type": "json_object"}
        return self._http("POST", f"{self.base_url}/chat/completions", payload, self.timeout)

    @staticmethod
    def _content(data: Dict[str, Any]) -> str:
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise AIResponseError("The provider response had no message content.") from None
        if not isinstance(content, str) or not content.strip():
            raise AIResponseError("The provider returned an empty message.")
        return content

    def _envelope(self, data: Dict[str, Any], structured: Optional[Dict[str, Any]]) -> AIProviderResponse:
        usage = data.get("usage") if isinstance(data, dict) else None
        return AIProviderResponse(
            text=self._content(data),
            structured_data=structured,
            provider_name=self.provider_name,
            model_name=str(data.get("model") or self.model) if isinstance(data, dict) else self.model,
            raw_metadata={"usage": usage} if isinstance(usage, dict) else {},
        )

    def _urllib_http(self, method: str, url: str, payload: Optional[Dict[str, Any]], timeout: float) -> Dict[str, Any]:
        if not url.lower().startswith("https://"):
            raise AIConfigError("Refusing to send credentials over a non-HTTPS URL.")
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=body,
            method=method,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "dealpilot/0.2",
            },
        )
        # Do not forward the bearer token if the service redirects.
        req.add_unredirected_header("Authorization", f"Bearer {self._api_key}")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (https enforced above)
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            raise _map_http_error(exc.code) from None
        except (socket.timeout, TimeoutError):
            raise AITimeoutError(f"The AI request timed out after {timeout:.0f}s.") from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise AITimeoutError(f"The AI request timed out after {timeout:.0f}s.") from None
            raise AINetworkError("Could not reach the AI provider (network error).") from None
        except OSError:
            raise AINetworkError("Could not reach the AI provider (network error).") from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise AIResponseError("The provider response was unexpectedly large.")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise AIResponseError("The provider returned a non-JSON response.") from None
        if not isinstance(data, dict):
            raise AIResponseError("The provider returned an unexpected response shape.")
        return data


def _map_http_error(code: int) -> AIProviderError:
    if code in (401, 403):
        return AIAuthError("The AI provider rejected the credentials (check ADAPTION_API_KEY).")
    if code == 404:
        return AIModelError("The configured model was not found (check ADAPTION_MODEL against /models).")
    if code == 429:
        return AIRateLimitError("The AI provider rate limit was hit — wait a moment and retry.")
    if code == 408:
        return AITimeoutError("The AI request timed out.")
    if 500 <= code < 600:
        return AINetworkError(f"The AI provider had a server error (HTTP {code}).")
    return AIResponseError(f"The AI provider returned HTTP {code}.")


# --------------------------------------------------------------------------
# Factory
# --------------------------------------------------------------------------


def get_ai_provider() -> AIProvider:
    """Return an Adaption provider when key + model are set, else an unconfigured one.

    Never raises and never makes a network call.
    """
    key = os.getenv("ADAPTION_API_KEY", "").strip()
    model = os.getenv("ADAPTION_MODEL", "").strip()
    if key and model:
        return AdaptionProvider(api_key=key, model=model)
    if key and not model:
        return UnconfiguredAIProvider(
            "ADAPTION_MODEL is not set. Run `python -m src.ai_provider models` to list valid model IDs."
        )
    return UnconfiguredAIProvider("ADAPTION_API_KEY is not set — live AI is unavailable (local engine still works).")


def _main(argv: List[str]) -> int:  # pragma: no cover - manual utility
    """``python -m src.ai_provider models`` lists model IDs (a free GET, no inference)."""
    from dotenv import load_dotenv

    load_dotenv()
    if argv[:1] != ["models"]:
        print("usage: python -m src.ai_provider models")
        return 2
    try:
        for model_id in AdaptionProvider().list_models():
            print(model_id)
    except AIProviderError as exc:
        print(f"error: {exc}")
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    import sys

    raise SystemExit(_main(sys.argv[1:]))
