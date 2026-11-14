"""Gemini text generation and embedding helpers."""

import json
import re
from collections.abc import Sequence
from typing import Any

from google import genai
from google.genai import types
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
)

from core.config import EMBEDDING_DIM, GEMINI_EMBEDDING_MODEL, GEMINI_MODEL, get_secret


def _is_retryable(error: BaseException) -> bool:
    """Retry only provider errors that indicate rate limiting or temporary outage."""
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    try:
        return int(status) in (429, 503)
    except (TypeError, ValueError):
        return False


_retry_provider_error = retry(
    retry=retry_if_exception(_is_retryable),
    wait=lambda state: _provider_retry_delay(state),
    stop=stop_after_attempt(5),
    reraise=True,
)


def _provider_retry_delay(state: RetryCallState) -> float:
    """Honor provider Retry-After when available; otherwise back off up to a minute."""
    error = state.outcome.exception() if state.outcome else None
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", {})
    retry_after = headers.get("Retry-After") if headers else None
    if retry_after:
        try:
            return min(max(float(retry_after), 1.0), 120.0)
        except (TypeError, ValueError):
            pass

    details = getattr(error, "details", None)
    if isinstance(details, dict):
        error_details = details.get("error", details)
        if isinstance(error_details, dict):
            for item in error_details.get("details", []):
                if not isinstance(item, dict):
                    continue
                retry_delay = item.get("retryDelay")
                if isinstance(retry_delay, str) and retry_delay.endswith("s"):
                    try:
                        return min(max(float(retry_delay[:-1]), 1.0), 120.0)
                    except ValueError:
                        pass
    message = getattr(error, "message", None)
    if isinstance(message, str):
        match = re.search(
            r"\bretry\s+(?:in|after)\s+(\d+(?:\.\d+)?)\s*(?:sec(?:onds?)?|s)\b",
            message,
            flags=re.IGNORECASE,
        )
        if match:
            return min(max(float(match.group(1)), 1.0), 120.0)

    return min(4.0 * (2 ** max(state.attempt_number - 1, 0)), 60.0)


def _client() -> genai.Client:
    api_key = get_secret("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("Set GEMINI_API_KEY in app secrets.")
    return genai.Client(api_key=str(api_key))


@_retry_provider_error
def _generate(prompt: str, system: str | None, json_mode: bool = False) -> str:
    config = types.GenerateContentConfig(
        system_instruction=system or None,
        response_mime_type="application/json" if json_mode else None,
    )
    client = _client()
    response = client.models.generate_content(
        model=str(GEMINI_MODEL),
        contents=prompt,
        config=config,
    )
    return response.text or ""


def generate_text(prompt: str, system: str | None = None) -> str:
    """Generate a text response from Gemini."""
    return _generate(prompt, system)


@_retry_provider_error
def generate_with_tools(
    contents: Any, config: types.GenerateContentConfig
) -> types.GenerateContentResponse:
    """Generate one response while retaining Gemini tool-call metadata."""
    client = _client()
    return client.models.generate_content(
        model=str(GEMINI_MODEL),
        contents=contents,
        config=config,
    )


def generate_json(prompt: str, system: str | None = None) -> Any | None:
    """Generate JSON and return the parsed value, or None for invalid model output."""
    text = _generate(prompt, system, json_mode=True).strip()
    if text.startswith("```"):
        text = re.sub(r"\A```(?:json)?\s*|\s*```\Z", "", text, flags=re.IGNORECASE)
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None


@_retry_provider_error
def _embed_batch(texts: Sequence[str], task_type: str) -> list[list[float]]:
    config = types.EmbedContentConfig(
        task_type=task_type,
        output_dimensionality=EMBEDDING_DIM,
    )
    client = _client()
    response = client.models.embed_content(
        model=str(GEMINI_EMBEDDING_MODEL),
        contents=list(texts),
        config=config,
    )
    return [list(embedding.values or []) for embedding in response.embeddings or []]


def embed_texts(texts: Sequence[str], task_type: str) -> list[list[float]]:
    """Embed text in bounded batches using the configured 768-dimensional output."""
    embeddings: list[list[float]] = []
    for start in range(0, len(texts), 100):
        embeddings.extend(_embed_batch(texts[start : start + 100], task_type))
    return embeddings
