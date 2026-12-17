"""Hindsight memory layer with single-thread executor and local keyword fallback."""

from __future__ import annotations

import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import date
from pathlib import Path
from typing import Any

from hindsight_client import Hindsight

logger = logging.getLogger(__name__)

BANK = "brand-main"
HINDSIGHT_TIMEOUT_SECONDS = 60.0

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "was",
    "what", "which", "with",
}

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hindsight")
_client: Hindsight | None = None
_client_config: tuple[str, str | None] | None = None
hs_ok: bool = False


def load_env_file(env_path: str | Path | None = None) -> None:
    """Load key=value pairs from .env into os.environ if not already set."""
    candidates = [Path(env_path)] if env_path else [
        Path(__file__).resolve().parent / ".env",
        Path(__file__).resolve().parent.parent / ".env",
    ]
    for path in candidates:
        if not path.is_file():
            continue
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
        break


def _get_hindsight_config() -> tuple[str, str | None]:
    """Read Hindsight connection config from environment."""
    load_env_file()
    base_url = (os.getenv("HINDSIGHT_URL") or "http://localhost:8888").strip().rstrip("/")
    if base_url.endswith("/v1"):
        base_url = base_url[:-3]
    api_key = (os.getenv("HINDSIGHT_API_KEY") or "").strip() or None
    return base_url, api_key


def _get_client() -> Hindsight:
    """Lazily initialize the Hindsight client inside the single worker thread."""
    global _client, _client_config
    config = _get_hindsight_config()
    if _client is None or _client_config != config:
        base_url, api_key = config
        kwargs: dict[str, Any] = {
            "base_url": base_url,
            "timeout": HINDSIGHT_TIMEOUT_SECONDS,
        }
        if api_key:
            kwargs["api_key"] = api_key
        _client = Hindsight(**kwargs)
        _client_config = config
    return _client


def _reset_executor() -> None:
    """Replace the single-thread executor if a call times out so future calls aren't wedged."""
    global _executor, _client, _client_config
    old_executor = _executor
    _executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hindsight")
    _client = None
    _client_config = None
    old_executor.shutdown(wait=False, cancel_futures=True)


def _run_in_worker(fn: Any, *args: Any, **kwargs: Any) -> Any:
    """Run a Hindsight SDK call on the dedicated single-thread executor with a 60s timeout."""
    future = _executor.submit(fn, *args, **kwargs)
    try:
        return future.result(timeout=HINDSIGHT_TIMEOUT_SECONDS)
    except FuturesTimeoutError:
        _reset_executor()
        raise TimeoutError(f"Hindsight call timed out after {HINDSIGHT_TIMEOUT_SECONDS:.0f}s")


def get_memory_engine() -> str:
    """Return the active memory engine label for /api/stats."""
    return "Hindsight" if hs_ok else "local fallback"


def is_hindsight_ok() -> bool:
    """Return whether the last Hindsight operation succeeded."""
    return hs_ok


def extract_recall_texts(response: Any) -> list[str]:
    """Safely extract plain text strings from a Hindsight recall response."""
    if response is None:
        return []
    items = getattr(response, "results", None)
    if items is None and isinstance(response, dict):
        items = response.get("results")
    if items is None and isinstance(response, list):
        items = response
    if not items:
        return []

    texts: list[str] = []
    for item in items:
        text: Any = None
        if isinstance(item, str):
            text = item
        elif isinstance(item, dict):
            text = item.get("text") or item.get("content")
        else:
            text = getattr(item, "text", None) or getattr(item, "content", None)
        if text is not None:
            cleaned = str(text).strip()
            if cleaned and cleaned not in texts:
                texts.append(cleaned)
    return texts


def extract_reflect_text(response: Any) -> str:
    """Safely extract synthesized text from a Hindsight reflect response."""
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, dict):
        return str(response.get("text") or "").strip()
    return str(getattr(response, "text", "") or "").strip()


def _tokenize(text: str) -> set[str]:
    """Tokenize text into meaningful lowercase keywords."""
    tokens = set(re.findall(r"[a-z0-9]+", text.lower()))
    return {t for t in tokens if len(t) > 1 and t not in _STOPWORDS}


def local_recall(query: str, facts: list[dict[str, Any]], limit: int = 8) -> list[str]:
    """Score local mirror facts by keyword overlap and return the most relevant texts."""
    if not facts:
        return []
    q_tokens = _tokenize(query)
    scored: list[tuple[int, int, str]] = []
    for idx, fact in enumerate(facts):
        text = str(fact.get("text", "")).strip()
        if not text:
            continue
        f_tokens = _tokenize(text)
        overlap = len(q_tokens & f_tokens)
        # Boost preference and result facts slightly so key guidance surfaces reliably.
        if text.startswith("PREFERENCE:") or text.startswith("CAMPAIGN RESULT:"):
            overlap += 1
        scored.append((overlap, idx, text))

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    seen: set[str] = set()
    results: list[str] = []
    for _, _, text in scored:
        if text not in seen:
            seen.add(text)
            results.append(text)
        if len(results) >= limit:
            break
    return results


def retain_fact(
    text: str,
    context: str = "",
    timestamp: str | None = None,
    facts_mirror: list[dict[str, str]] | None = None,
) -> bool:
    """Retain one fact in Hindsight and optionally append to the local facts mirror."""
    global hs_ok
    cleaned = (text or "").strip()
    if not cleaned:
        return False

    if facts_mirror is not None:
        existing = {str(f.get("text", "")).strip() for f in facts_mirror}
        if cleaned not in existing:
            fact_date = (timestamp or date.today().isoformat())[:10]
            facts_mirror.append({"t": fact_date, "text": cleaned})

    def _op() -> Any:
        client = _get_client()
        kwargs: dict[str, Any] = {"bank_id": BANK, "content": cleaned}
        if context:
            kwargs["context"] = context
        if timestamp:
            kwargs["timestamp"] = timestamp
        return client.retain(**kwargs)

    try:
        _run_in_worker(_op)
        hs_ok = True
        return True
    except Exception as exc:
        hs_ok = False
        logger.warning("Hindsight retain failed; using local mirror: %s", exc)
        return False


def recall_raw(query: str) -> Any:
    """Run raw Hindsight recall inside the single-thread executor (raises on failure)."""
    global hs_ok
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        return None

    def _op() -> Any:
        return _get_client().recall(bank_id=BANK, query=cleaned_query)

    resp = _run_in_worker(_op)
    hs_ok = True
    return resp


def recall_facts(
    query: str,
    facts_mirror: list[dict[str, Any]] | None = None,
    limit: int = 8,
) -> list[str]:
    """Recall relevant facts from Hindsight, falling back to local keyword overlap on error."""
    global hs_ok
    try:
        resp = recall_raw(query)
        texts = extract_recall_texts(resp)
        hs_ok = True
        return texts[:limit]
    except Exception as exc:
        hs_ok = False
        logger.warning("Hindsight recall failed; using local fallback: %s", exc)
        return local_recall(query, facts_mirror or [], limit=limit)


def reflect_raw(query: str) -> Any:
    """Run raw Hindsight reflect inside the single-thread executor (raises on failure)."""
    global hs_ok
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        return None

    def _op() -> Any:
        return _get_client().reflect(bank_id=BANK, query=cleaned_query)

    resp = _run_in_worker(_op)
    hs_ok = True
    return resp


def reflect_insights(query: str) -> str | None:
    """Synthesize insights via Hindsight reflect, returning None on failure."""
    global hs_ok
    try:
        resp = reflect_raw(query)
        text = extract_reflect_text(resp)
        if text:
            hs_ok = True
            return text
        hs_ok = False
        return None
    except Exception as exc:
        hs_ok = False
        logger.warning("Hindsight reflect failed: %s", exc)
        return None


def close_client() -> None:
    """Close the Hindsight client inside its dedicated worker thread on shutdown."""
    global _client, _client_config
    if _client is not None:
        client = _client
        _client = None
        _client_config = None
        try:
            _executor.submit(client.close).result(timeout=5)
        except Exception:
            pass
