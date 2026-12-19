"""Groq OpenAI-compatible REST client with primary/fallback models and demo fallback."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from typing import Any

import httpx

from memory import load_env_file

logger = logging.getLogger(__name__)

_http_lock = threading.Lock()
_http_client: httpx.Client | None = None

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
PRIMARY_MODEL = "openai/gpt-oss-120b"
FALLBACK_MODEL = "openai/gpt-oss-20b"
GROQ_TIMEOUT_SECONDS = 45.0

RULES = (
    "Use the brand's voice. Reuse hook styles that measurably won for this brand. "
    "Never repeat styles listed as PREFERENCE rejections. Never invent statistics; "
    "only cite numbers provided in the context. End with one line 'Why: ...' "
    "naming which remembered fact shaped this output."
)


def _strip_think_tags(text: str) -> str:
    """Remove any <think>...</think> reasoning tags and normalize leading **Why:** formatting."""
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    cleaned = re.sub(r"(?im)^\*{1,2}why:\*{1,2}\s*", "Why: ", cleaned)
    return cleaned.strip()


def _extract_completion_text(payload: Any) -> str:
    """Extract and validate assistant text from a chat completions JSON response."""
    if not isinstance(payload, dict):
        raise ValueError("Malformed Groq response: expected JSON object")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("Malformed Groq response: missing choices")
    first = choices[0]
    if not isinstance(first, dict):
        raise ValueError("Malformed Groq response: invalid choice entry")
    message = first.get("message")
    if not isinstance(message, dict):
        raise ValueError("Malformed Groq response: missing message")
    if message.get("tool_calls") or message.get("function_call"):
        raise ValueError("Unexpected tool/function call in plain chat completion")
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Malformed Groq response: empty content")
    cleaned = _strip_think_tags(content)
    if not cleaned:
        raise ValueError("Malformed Groq response: empty content after stripping think tags")
    return cleaned


def _get_http_client() -> httpx.Client:
    """Return a shared, thread-safe httpx.Client for Groq connection pooling."""
    global _http_client
    with _http_lock:
        if _http_client is None or _http_client.is_closed:
            _http_client = httpx.Client(timeout=GROQ_TIMEOUT_SECONDS)
        return _http_client


def close_http_client() -> None:
    """Close the shared Groq httpx.Client on application shutdown."""
    global _http_client
    with _http_lock:
        if _http_client is not None and not _http_client.is_closed:
            _http_client.close()
        _http_client = None


def _call_model(
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float,
    max_tokens: int,
) -> str:
    """Execute one plain chat completion request against Groq REST API."""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    client = _get_http_client()
    response = client.post(GROQ_URL, headers=headers, json=body)
    response.raise_for_status()
    payload = response.json()
    return _extract_completion_text(payload)


def _demo_fallback_text(user_prompt: str, reason: str) -> str:
    """Return clearly labelled demo-mode output when Groq cannot answer."""
    preview = " ".join(user_prompt.strip().split())[:160]
    return (
        f"[Demo Mode — Groq unavailable: {reason}]\n"
        "Here is a safe placeholder response based on your request:\n"
        f"- Request summary: {preview}\n"
        "- Recommendation: Lead with a clear audience question hook, keep the tone calm and value-focused, and close with a soft invitation.\n"
        "Why: Returned demo-mode fallback because no live Groq model response was available."
    )


def build_generation_prompt(
    *,
    brand: dict[str, Any],
    recalled_memories: list[str],
    hook_performance: dict[str, Any] | list[dict[str, Any]],
    task: str,
) -> tuple[str, str]:
    """Build (system_prompt, user_prompt) combining RULES, brand JSON, memories, performance, and task."""
    system_prompt = RULES
    memories_block = "\n".join(f"- {m}" for m in recalled_memories) if recalled_memories else "- (none yet)"
    user_prompt = (
        f"Brand profile JSON:\n{json.dumps(brand, ensure_ascii=False, indent=2)}\n\n"
        f"Recalled memories:\n{memories_block}\n\n"
        f"Measured hook performance (from real campaign results):\n"
        f"{json.dumps(hook_performance, ensure_ascii=False, indent=2)}\n\n"
        f"Task:\n{task.strip()}"
    )
    return system_prompt, user_prompt


def call_groq(
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.6,
    max_tokens: int = 1600,
    demo_text: str | None = None,
) -> tuple[str, str]:
    """Call Groq primary model, fall back to secondary model, then labelled demo text.

    Returns (reply_text, model_used) where model_used is PRIMARY_MODEL, FALLBACK_MODEL, or 'demo-mode'.
    """
    load_env_file()
    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not api_key:
        logger.warning("GROQ_API_KEY is missing; returning demo-mode text.")
        return (demo_text or _demo_fallback_text(user_prompt, "GROQ_API_KEY not set")), "demo-mode"

    last_error = ""
    for model in (PRIMARY_MODEL, FALLBACK_MODEL):
        try:
            text = _call_model(
                api_key,
                model,
                system_prompt,
                user_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return text, model
        except Exception as exc:
            last_error = f"{model}: {exc}"
            logger.warning("Groq call failed on %s: %s", model, exc)

    return (demo_text or _demo_fallback_text(user_prompt, last_error)), "demo-mode"
