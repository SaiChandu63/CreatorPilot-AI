"""Data persistence, campaign analytics patterns(), deterministic summaries, and demo seed."""

from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterator

_BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = (
    Path(os.getenv("CREATORPILOT_DATA_DIR", "/tmp/creatorpilot")) / "data.json"
    if os.getenv("VERCEL")
    else _BASE_DIR / "data.json"
)
_data_lock = threading.RLock()


@contextmanager
def data_lock() -> Iterator[None]:
    """Serialize read-modify-write transactions on data.json."""
    with _data_lock:
        yield

EMPTY_BRAND: dict[str, str] = {
    "name": "",
    "type": "",
    "tone": "",
    "audience": "",
    "goals": "",
}

SEED_BRAND: dict[str, str] = {
    "name": "BITESHOOTS",
    "type": "video editing and cinematic shoots",
    "tone": "Modern, professional",
    "audience": "local restaurants and cafes",
    "goals": "get more booking enquiries",
}

SEED_CAMPAIGNS: list[dict[str, Any]] = [
    {
        "id": 1,
        "name": "Why your food reels look flat",
        "format": "Reel",
        "hook": "question",
        "topic": "food reel lighting and framing",
        "date": "2026-12-01",
        "reach": 8200,
        "engagement": 8.9,
        "saves": 410,
    },
    {
        "id": 2,
        "name": "5 lighting tips for cafes",
        "format": "Reel",
        "hook": "tip-list",
        "topic": "cafe video lighting",
        "date": "2026-12-03",
        "reach": 3100,
        "engagement": 4.2,
        "saves": 120,
    },
    {
        "id": 3,
        "name": "Summer package 20% off",
        "format": "Post",
        "hook": "promo",
        "topic": "seasonal shoot discount",
        "date": "2026-12-05",
        "reach": 1500,
        "engagement": 2.1,
        "saves": 20,
    },
    {
        "id": 4,
        "name": "Behind the scenes at a bakery shoot",
        "format": "Reel",
        "hook": "story",
        "topic": "bakery cinematic shoot BTS",
        "date": "2026-12-07",
        "reach": 4800,
        "engagement": 6.0,
        "saves": 230,
    },
    {
        "id": 5,
        "name": "Is your menu photo costing you orders?",
        "format": "Reel",
        "hook": "question",
        "topic": "restaurant menu visuals",
        "date": "2026-12-09",
        "reach": 9100,
        "engagement": 9.4,
        "saves": 470,
    },
    {
        "id": 6,
        "name": "Book a shoot this month",
        "format": "Post",
        "hook": "promo",
        "topic": "monthly booking promo",
        "date": "2026-12-11",
        "reach": 1300,
        "engagement": 1.9,
        "saves": 15,
    },
    {
        "id": 7,
        "name": "Edit with me: before and after",
        "format": "Reel",
        "hook": "story",
        "topic": "color grade and edit breakdown",
        "date": "2026-12-13",
        "reach": 5200,
        "engagement": 6.3,
        "saves": 260,
    },
    {
        "id": 8,
        "name": "3 mistakes in restaurant videos",
        "format": "Reel",
        "hook": "tip-list",
        "topic": "common restaurant video mistakes",
        "date": "2026-12-15",
        "reach": 3400,
        "engagement": 4.5,
        "saves": 150,
    },
]

SEED_PREFERENCE = {
    "kind": "caption",
    "text": "Limited time offer, book now!!!",
    "liked": False,
    "reason": "too salesy, we want a calm premium feel",
    "date": "2026-12-12",
}


def default_data() -> dict[str, Any]:
    """Return a fresh empty data structure."""
    return {
        "brand": dict(EMPTY_BRAND),
        "campaigns": [],
        "facts": [],
    }


def load_data() -> dict[str, Any]:
    """Read structured application state from data.json."""
    with _data_lock:
        if not DATA_PATH.is_file():
            return default_data()
        try:
            raw = json.loads(DATA_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default_data()

        brand = dict(EMPTY_BRAND)
        if isinstance(raw.get("brand"), dict):
            for key in EMPTY_BRAND:
                brand[key] = str(raw["brand"].get(key) or "")
        campaigns = raw.get("campaigns") if isinstance(raw.get("campaigns"), list) else []
        facts = raw.get("facts") if isinstance(raw.get("facts"), list) else []
        return {
            "brand": brand,
            "campaigns": campaigns,
            "facts": facts,
        }


def save_data(data: dict[str, Any]) -> None:
    """Persist structured application state to data.json atomically."""
    with _data_lock:
        DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = DATA_PATH.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(DATA_PATH)


def _group_stats(campaigns: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """Compute average engagement, average reach, and count grouped by a campaign field."""
    buckets: dict[str, list[dict[str, Any]]] = {}
    for camp in campaigns:
        if camp.get("reach") is None or camp.get("engagement") is None:
            continue
        group_val = str(camp.get(key) or "").strip()
        if not group_val:
            continue
        buckets.setdefault(group_val, []).append(camp)

    rows: list[dict[str, Any]] = []
    for name, items in buckets.items():
        count = len(items)
        avg_eng = sum(float(c["engagement"]) for c in items) / count
        avg_reach = sum(float(c["reach"]) for c in items) / count
        rows.append(
            {
                "name": name,
                "engagement": round(avg_eng, 1),
                "reach": round(avg_reach),
                "count": count,
            }
        )

    rows.sort(key=lambda r: (r["engagement"], r["reach"], r["count"]), reverse=True)
    return rows


def compute_patterns(campaigns: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Compute hook and format performance patterns from campaigns that have results."""
    return {
        "hook": _group_stats(campaigns, "hook"),
        "format": _group_stats(campaigns, "format"),
    }


def compute_stats(data: dict[str, Any], memory_engine: str) -> dict[str, Any]:
    """Build the /api/stats payload from stored campaigns and facts."""
    campaigns = data.get("campaigns", [])
    with_results = [
        c for c in campaigns if c.get("reach") is not None and c.get("engagement") is not None
    ]
    total_reach = sum(int(c["reach"]) for c in with_results)
    avg_engagement = (
        round(sum(float(c["engagement"]) for c in with_results) / len(with_results), 1)
        if with_results
        else 0.0
    )
    return {
        "campaigns": len(campaigns),
        "reach": total_reach,
        "engagement": avg_engagement,
        "memories": len(data.get("facts", [])),
        "patterns": compute_patterns(campaigns),
        "memory_engine": memory_engine,
    }


def deterministic_insights(data: dict[str, Any], patterns: dict[str, list[dict[str, Any]]]) -> str:
    """Summarize best vs worst hooks/formats and preferences when Hindsight/Groq are unavailable."""
    hooks = patterns.get("hook", [])
    formats = patterns.get("format", [])
    if not hooks:
        return (
            "No campaign results recorded yet. Add campaigns and log their reach, "
            "engagement, and saves to see what hooks and formats perform best."
        )

    best_hook = hooks[0]
    worst_hook = hooks[-1]
    lines = [
        f"Best hook: '{best_hook['name']}' averaging {best_hook['engagement']}% engagement "
        f"and {best_hook['reach']} reach across {best_hook['count']} campaign(s)."
    ]
    if len(hooks) > 1:
        lines.append(
            f"Weakest hook: '{worst_hook['name']}' averaging {worst_hook['engagement']}% engagement "
            f"and {worst_hook['reach']} reach across {worst_hook['count']} campaign(s) — consider dropping it."
        )
    if formats:
        best_fmt = formats[0]
        lines.append(
            f"Top format: '{best_fmt['name']}' averaging {best_fmt['engagement']}% engagement "
            f"({best_fmt['count']} campaign(s))."
        )
    prefs = [
        str(f.get("text", "")).strip()
        for f in data.get("facts", [])
        if str(f.get("text", "")).startswith("PREFERENCE")
    ]
    if prefs:
        lines.append(f"Latest remembered preference: {prefs[-1]}")
    return "\n".join(lines)


def format_brand_fact(brand: dict[str, str], on_date: str | None = None) -> str:
    """Format a brand profile as a dated sentence-style fact for memory retention."""
    d = on_date or date.today().isoformat()
    return (
        f"BRAND PROFILE: {d} {brand.get('name', '').strip()} is a "
        f"{brand.get('type', '').strip()} business with a {brand.get('tone', '').strip()} tone, "
        f"targeting {brand.get('audience', '').strip()}, with the goal to {brand.get('goals', '').strip()}."
    )


def format_campaign_planned_fact(campaign: dict[str, Any]) -> str:
    """Format a newly created campaign as a dated sentence-style fact."""
    topic = str(campaign.get("topic") or "general").strip()
    return (
        f"CAMPAIGN PLANNED: {campaign['date']} '{campaign['name']}' "
        f"({campaign['format']}, {campaign['hook']} hook, topic: {topic})."
    )


def format_campaign_result_fact(campaign: dict[str, Any]) -> str:
    """Format campaign performance metrics as a dated sentence-style fact."""
    return (
        f"CAMPAIGN RESULT: {campaign['date']} '{campaign['name']}' "
        f"({campaign['format']}, {campaign['hook']} hook) achieved "
        f"{campaign['reach']} reach, {campaign['engagement']}% engagement, {campaign['saves']} saves."
    )


def format_preference_fact(
    kind: str, text: str, liked: bool, reason: str, on_date: str | None = None
) -> str:
    """Format user approval/rejection feedback as a dated PREFERENCE fact."""
    d = on_date or date.today().isoformat()
    verdict = "approved" if liked else "rejected"
    snippet = " ".join(text.strip().split())[:140]
    why = reason.strip() or ("matched brand voice" if liked else "did not match brand style")
    return f"PREFERENCE: {d} User {verdict} {kind} '{snippet}' because {why}."
