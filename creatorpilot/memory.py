"""Hindsight memory layer with single-thread executor and local keyword fallback."""

from __future__ import annotations

import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import date
from pathlib import Path
from typing import Any

from hindsight_client import Hindsight

logger = logging.getLogger(__name__)

HINDSIGHT_TIMEOUT_SECONDS = 60.0

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "was",
    "what", "which", "with",
}

_lock = threading.Lock()
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hindsight")
_client: Hindsight | None = None
_client_config: tuple[str, str | None] | None = None
hs_ok: bool = False
_hs_probed: bool = False


def load_env_file(env_path: str | Path | None = None) -> None:
    """Load key=value pairs from .env into os.environ if not already set."""
    root = Path(__file__).resolve().parent
    candidates = [Path(env_path)] if env_path else [
        root / ".env",
        root.parent / ".env",
        root.parent / "CreatorPilot-AI" / ".env",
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


def get_bank_id() -> str:
    """Return the configured Hindsight memory bank id."""
    load_env_file()
    return (os.getenv("HINDSIGHT_BANK") or "CREATORPILOTAI").strip() or "CREATORPILOTAI"


BANK = get_bank_id()


def _get_hindsight_config() -> tuple[str, str | None]:
    """Read Hindsight connection config from environment."""
    load_env_file()
    base_url = (os.getenv("HINDSIGHT_URL") or "http://localhost:8888").strip().rstrip("/")
    if base_url.endswith("/v1"):
        base_url = base_url[:-3]
    api_key = (os.getenv("HINDSIGHT_API_KEY") or "").strip() or None
    return base_url, api_key


def _set_hs_ok(value: bool) -> None:
    """Thread-safely update the Hindsight health flag."""
    global hs_ok, _hs_probed
    with _lock:
        hs_ok = value
        _hs_probed = True


def ensure_hindsight_status() -> bool:
    """Probe Hindsight once on first status check so /api/stats is honest at startup."""
    with _lock:
        already_probed = _hs_probed
        executor = _executor
    if already_probed:
        return is_hindsight_ok()

    bank_id = get_bank_id()

    def _probe() -> Any:
        return _get_client().recall(bank_id=bank_id, query="brand", max_tokens=64)

    try:
        future = executor.submit(_probe)
        future.result(timeout=8.0)
        _set_hs_ok(True)
    except FuturesTimeoutError:
        _reset_executor(executor)
        _set_hs_ok(False)
    except Exception as exc:
        _set_hs_ok(False)
        logger.warning("Startup Hindsight probe failed; using local fallback: %s", exc)
    return is_hindsight_ok()


def _get_client() -> Hindsight:
    """Lazily initialize the Hindsight client inside the single worker thread."""
    global _client, _client_config
    config = _get_hindsight_config()
    if _client is None or _client_config != config:
        if _client is not None:
            try:
                _client.close()
            except Exception:
                pass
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


def _reset_executor(expected_executor: ThreadPoolExecutor) -> None:
    """Replace the single-thread executor if a call times out so future calls aren't wedged."""
    global _executor, _client, _client_config
    with _lock:
        if _executor is not expected_executor:
            return
        old_executor = _executor
        _executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hindsight")
        _client = None
        _client_config = None
    old_executor.shutdown(wait=False, cancel_futures=True)


def _run_in_worker(fn: Any, *args: Any, **kwargs: Any) -> Any:
    """Run a Hindsight SDK call on the dedicated single-thread executor with a 60s timeout."""
    with _lock:
        executor = _executor
    future = executor.submit(fn, *args, **kwargs)
    try:
        return future.result(timeout=HINDSIGHT_TIMEOUT_SECONDS)
    except FuturesTimeoutError:
        _reset_executor(executor)
        raise TimeoutError(f"Hindsight call timed out after {HINDSIGHT_TIMEOUT_SECONDS:.0f}s")


def get_memory_engine() -> str:
    """Return the active memory engine label for /api/stats."""
    with _lock:
        return "Hindsight" if hs_ok else "local fallback"


def is_hindsight_ok() -> bool:
    """Return whether the last Hindsight operation succeeded."""
    with _lock:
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
    facts_mirror: list[dict[str, Any]] | None = None,
    force: bool = False,
) -> bool:
    """Retain one fact in Hindsight and track sync state in the local facts mirror."""
    cleaned = (text or "").strip()
    if not cleaned:
        return False

    target_entry: dict[str, Any] | None = None
    if facts_mirror is not None:
        for entry in facts_mirror:
            if str(entry.get("text", "")).strip() == cleaned:
                target_entry = entry
                break
        if target_entry is not None and target_entry.get("synced", True) and not force:
            return is_hindsight_ok()
        if target_entry is None:
            fact_date = (timestamp or date.today().isoformat())[:10]
            target_entry = {
                "t": fact_date,
                "text": cleaned,
                "context": context,
                "timestamp": timestamp or "",
                "synced": False,
            }
            facts_mirror.append(target_entry)

    bank_id = get_bank_id()

    def _op() -> Any:
        client = _get_client()
        kwargs: dict[str, Any] = {"bank_id": bank_id, "content": cleaned}
        if context:
            kwargs["context"] = context
        if timestamp:
            kwargs["timestamp"] = timestamp
        return client.retain(**kwargs)

    try:
        _run_in_worker(_op)
        _set_hs_ok(True)
        if target_entry is not None:
            target_entry["synced"] = True
        return True
    except Exception as exc:
        _set_hs_ok(False)
        if target_entry is not None:
            target_entry["synced"] = False
        logger.warning("Hindsight retain failed; using local mirror: %s", exc)
        return False


def retain_batch_facts(
    items: list[dict[str, str]],
    facts_mirror: list[dict[str, Any]] | None = None,
) -> bool:
    """Retain multiple facts in a single Hindsight batch call, updating facts_mirror sync state."""
    prepared: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []
    for raw in items:
        cleaned = (raw.get("text") or "").strip()
        if not cleaned:
            continue
        ctx = (raw.get("context") or "").strip()
        ts = (raw.get("timestamp") or "").strip()
        entry: dict[str, Any] = {
            "t": (ts or date.today().isoformat())[:10],
            "text": cleaned,
            "context": ctx,
            "timestamp": ts,
            "synced": False,
        }
        entries.append(entry)
        if facts_mirror is not None:
            facts_mirror.append(entry)
        batch_item: dict[str, Any] = {"content": cleaned}
        if ctx:
            batch_item["context"] = ctx
        if ts:
            batch_item["timestamp"] = ts
        prepared.append(batch_item)

    if not prepared:
        return False

    bank_id = get_bank_id()

    def _op() -> Any:
        return _get_client().retain_batch(bank_id=bank_id, items=prepared)

    try:
        _run_in_worker(_op)
        _set_hs_ok(True)
        for entry in entries:
            entry["synced"] = True
        return True
    except Exception as exc:
        _set_hs_ok(False)
        logger.warning("Hindsight batch retain failed; using local mirror: %s", exc)
        return False


def sync_pending_facts(facts_mirror: list[dict[str, Any]]) -> bool:
    """Push any locally mirrored facts marked synced=False to Hindsight.

    Returns True if facts_mirror was modified (so the caller should save data.json).
    """
    pending = [
        f for f in facts_mirror
        if f.get("synced") is False and str(f.get("text", "")).strip()
    ]
    if not pending:
        return False

    batch_items: list[dict[str, Any]] = []
    for f in pending:
        item: dict[str, Any] = {"content": str(f["text"]).strip()}
        if f.get("context"):
            item["context"] = str(f["context"])
        if f.get("timestamp"):
            item["timestamp"] = str(f["timestamp"])
        batch_items.append(item)

    bank_id = get_bank_id()

    def _op() -> Any:
        return _get_client().retain_batch(bank_id=bank_id, items=batch_items)

    try:
        _run_in_worker(_op)
        _set_hs_ok(True)
        for f in pending:
            f["synced"] = True
        return True
    except Exception as exc:
        _set_hs_ok(False)
        logger.warning("Hindsight pending sync failed: %s", exc)
        return False


def clear_bank() -> bool:
    """Best-effort clear of all memories in the configured Hindsight bank (e.g. before /api/seed)."""
    bank_id = get_bank_id()

    def _clear() -> Any:
        from hindsight_client.hindsight_client import _run_async

        client = _get_client()
        return _run_async(client._memory_api.clear_bank_memories(bank_id=bank_id))

    try:
        _run_in_worker(_clear)
        _set_hs_ok(True)
        return True
    except Exception as exc:
        logger.warning("Hindsight clear_bank skipped/failed: %s", exc)
        return False


def recall_raw(query: str) -> Any:
    """Run raw Hindsight recall inside the single-thread executor (raises on failure)."""
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        raise ValueError("Recall query must not be empty.")

    bank_id = get_bank_id()

    def _op() -> Any:
        return _get_client().recall(bank_id=bank_id, query=cleaned_query)

    resp = _run_in_worker(_op)
    _set_hs_ok(True)
    return resp


def recall_facts(
    query: str,
    facts_mirror: list[dict[str, Any]] | None = None,
    limit: int = 8,
) -> list[str]:
    """Recall relevant facts from Hindsight, falling back to local keyword overlap on error."""
    if not (query or "").strip():
        return local_recall("", facts_mirror or [], limit=limit)
    try:
        resp = recall_raw(query)
        texts = extract_recall_texts(resp)
        _set_hs_ok(True)
        return texts[:limit]
    except Exception as exc:
        _set_hs_ok(False)
        logger.warning("Hindsight recall failed; using local fallback: %s", exc)
        return local_recall(query, facts_mirror or [], limit=limit)


def reflect_raw(query: str) -> Any:
    """Run raw Hindsight reflect inside the single-thread executor (raises on failure)."""
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        raise ValueError("Reflect query must not be empty.")

    bank_id = get_bank_id()

    def _op() -> Any:
        return _get_client().reflect(bank_id=bank_id, query=cleaned_query)

    resp = _run_in_worker(_op)
    _set_hs_ok(True)
    return resp


def reflect_insights(query: str) -> str | None:
    """Synthesize insights via Hindsight reflect, returning None on failure."""
    if not (query or "").strip():
        return None
    try:
        resp = reflect_raw(query)
        text = extract_reflect_text(resp)
        if text:
            _set_hs_ok(True)
            return text
        _set_hs_ok(False)
        return None
    except Exception as exc:
        _set_hs_ok(False)
        logger.warning("Hindsight reflect failed: %s", exc)
        return None


def close_client() -> None:
    """Close the Hindsight client inside its dedicated worker thread on shutdown."""
    def _close() -> None:
        global _client, _client_config, _hs_probed
        if _client is not None:
            try:
                _client.close()
            finally:
                _client = None
                _client_config = None
                _hs_probed = False
        else:
            _hs_probed = False

    with _lock:
        executor = _executor
    try:
        executor.submit(_close).result(timeout=5)
    except Exception:
        pass
