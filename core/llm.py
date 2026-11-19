"""Text generation and embedding helpers for configured providers."""

import json
import re
from collections.abc import Sequence
from typing import Any

import requests
from google import genai
from google.genai import types
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
)

from core.config import (
    EMBEDDING_DIM,
    GEMINI_EMBEDDING_MODEL,
    GEMINI_MODEL,
    GROQ_MODEL,
    get_secret,
)


_GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"


def using_groq() -> bool:
    """Prefer Groq for generation when its API key is configured."""
    return bool(get_secret("GROQ_API_KEY"))


def _is_retryable(error: BaseException) -> bool:
    """Retry rate limits, but surface provider outages without a long wait."""
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    if status is None:
        status = getattr(getattr(error, "response", None), "status_code", None)
    try:
        return int(status) == 429
    except (TypeError, ValueError):
        return False


_retry_provider_error = retry(
    retry=retry_if_exception(_is_retryable),
    wait=lambda state: _provider_retry_delay(state),
    stop=stop_after_attempt(3),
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
    return genai.Client(
        api_key=str(api_key),
        http_options=types.HttpOptions(
            timeout=30_000,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def _groq_chat_completion(
    messages: list[dict[str, Any]],
    *,
    json_mode: bool = False,
    tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    api_key = get_secret("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("Set GROQ_API_KEY in app secrets.")
    payload: dict[str, Any] = {
        "model": str(GROQ_MODEL),
        "messages": messages,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    response = requests.post(
        _GROQ_CHAT_COMPLETIONS_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()
    choices = result.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("Groq returned no chat completion.")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise RuntimeError("Groq returned an invalid chat completion.")
    return message


@_retry_provider_error
def _generate(prompt: str, system: str | None, json_mode: bool = False) -> str:
    if using_groq():
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        message = _groq_chat_completion(messages, json_mode=json_mode)
        return str(message.get("content") or "")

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
    """Generate text with Groq when configured, otherwise use Gemini."""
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


@_retry_provider_error
def generate_groq_with_tools(
    messages: list[dict[str, Any]], tools: list[dict[str, Any]]
) -> dict[str, Any]:
    """Generate one Groq response with OpenAI-compatible function tools."""
    return _groq_chat_completion(messages, tools=tools)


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
