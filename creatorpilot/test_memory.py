"""Tiny verification script for the Hindsight memory layer (Stage 1)."""

from __future__ import annotations

import os
from pprint import pprint

import memory


def main() -> None:
    memory.load_env_file()
    try:
        print("HINDSIGHT_URL:", os.getenv("HINDSIGHT_URL", "http://localhost:8888"))
        print("HINDSIGHT_API_KEY set:", bool(os.getenv("HINDSIGHT_API_KEY")))
        print("BANK:", memory.get_bank_id())

        facts_mirror: list[dict[str, str]] = []
        sample_facts = [
            "BRAND PROFILE: BITESHOOTS is a video editing and cinematic shoots studio with a modern, professional tone targeting local restaurants and cafes to get more booking enquiries (2026-12-17).",
            "CAMPAIGN RESULT: 2026-12-10 'Why your food reels look flat' (Reel, question hook) achieved 8200 reach, 8.9% engagement, 410 saves - strong winner.",
            "PREFERENCE: 2026-12-12 User rejected caption 'Limited time offer, book now!!!' because it was too salesy and they want a calm premium feel.",
        ]

        print("\n--- 1. Retaining 3 sample facts ---")
        for idx, fact in enumerate(sample_facts, start=1):
            ok = memory.retain_fact(
                fact,
                context="stage1_test",
                timestamp="2026-12-17T12:00:00Z",
                facts_mirror=facts_mirror,
            )
            print(f"Retain #{idx}: hindsight_ok={ok}, hs_ok={memory.is_hindsight_ok()}")

        query = "Which hook style works best for BITESHOOTS and what tone should we avoid?"
        print("\n--- 2. Raw recall() response ---")
        try:
            raw_recall = memory.recall_raw(query)
            print("Type:", type(raw_recall))
            pprint(raw_recall)
            print("Extracted texts:", memory.extract_recall_texts(raw_recall))
        except Exception as exc:
            print("Raw recall failed:", repr(exc))
            fallback = memory.recall_facts(query, facts_mirror=facts_mirror)
            print("Fallback recall_facts():", fallback)

        reflect_query = "Summarize what hook style wins and what tone to avoid for this brand."
        print("\n--- 3. Raw reflect() response ---")
        try:
            raw_reflect = memory.reflect_raw(reflect_query)
            print("Type:", type(raw_reflect))
            pprint(raw_reflect)
            print("Extracted text:", memory.extract_reflect_text(raw_reflect))
        except Exception as exc:
            print("Raw reflect failed:", repr(exc))

        print("\n--- 4. Empty query guard check ---")
        empty_res = memory.recall_facts("   ", facts_mirror=facts_mirror)
        print("Empty query returned count:", len(empty_res), "hs_ok:", memory.is_hindsight_ok())

        print("\n--- Summary ---")
        print("hs_ok:", memory.is_hindsight_ok())
        print("memory_engine:", memory.get_memory_engine())
    finally:
        memory.close_client()


if __name__ == "__main__":
    main()
