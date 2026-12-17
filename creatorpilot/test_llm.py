"""Tiny verification script for the Groq LLM layer (Stage 2)."""

from __future__ import annotations

import os

import llm
from memory import load_env_file


def main() -> None:
    load_env_file()
    print("GROQ_API_KEY set:", bool(os.getenv("GROQ_API_KEY")))
    print("Primary model:", llm.PRIMARY_MODEL)
    print("Fallback model:", llm.FALLBACK_MODEL)

    brand = {
        "name": "BITESHOOTS",
        "type": "video editing and cinematic shoots",
        "tone": "Modern, professional",
        "audience": "local restaurants and cafes",
        "goals": "get more booking enquiries",
    }
    memories = [
        "CAMPAIGN RESULT: 'Is your menu photo costing you orders?' (Reel, question hook) got 9100 reach, 9.4% engagement, 470 saves.",
        "PREFERENCE: User rejected 'Limited time offer, book now!!!' because it was too salesy; wants a calm premium feel.",
    ]
    hook_perf = [
        {"name": "question", "avg_engagement": 9.15, "avg_reach": 8650, "count": 2},
        {"name": "promo", "avg_engagement": 2.0, "avg_reach": 1400, "count": 2},
    ]
    task = "Write a 2-sentence test hook idea for a cafe Reel in a calm, premium tone."

    system_prompt, user_prompt = llm.build_generation_prompt(
        brand=brand,
        recalled_memories=memories,
        hook_performance=hook_perf,
        task=task,
    )
    reply, model_used = llm.call_groq(system_prompt, user_prompt)

    print("\n--- Model Used ---")
    print(model_used)
    print("\n--- Reply ---")
    print(reply)


if __name__ == "__main__":
    main()
