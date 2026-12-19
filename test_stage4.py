"""Stage 4 verification: seed demo data, call /api/script, /api/caption, and /api/chat."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

import analytics
import main


def run_tests() -> None:
    orig_path = analytics.DATA_PATH
    with tempfile.TemporaryDirectory() as tmpdir:
        analytics.DATA_PATH = Path(tmpdir) / "data.json"
        try:
            with TestClient(main.app) as client:
                r_reg = client.post(
                    "/api/auth/register",
                    json={"name": "Stage4 User", "email": "stage4@test.local", "password": "password123"},
                )
                assert r_reg.status_code == 200, r_reg.text
                r_seed = client.post("/api/seed")
                assert r_seed.status_code == 200, r_seed.text
                seed_stats = r_seed.json()
                print("Seed status:", r_seed.status_code, "memory_engine:", seed_stats["memory_engine"])

                r_script = client.post(
                    "/api/script",
                    json={"topic": "restaurant food videos", "tone": "", "language": "English"},
                )
                assert r_script.status_code == 200, r_script.text
                script_data = r_script.json()
                print("\n=== POST /api/script (model:", script_data.get("model"), ") ===")
                print(script_data["text"])

                r_caption = client.post(
                    "/api/caption",
                    json={"topic": "restaurant food videos", "tone": "", "language": "English"},
                )
                assert r_caption.status_code == 200, r_caption.text
                caption_data = r_caption.json()
                print("\n=== POST /api/caption (model:", caption_data.get("model"), ") ===")
                print(caption_data["text"])

                r_chat = client.post(
                    "/api/chat",
                    json={"message": "What kind of Instagram Reel should we film next for a cafe client?"},
                )
                assert r_chat.status_code == 200, r_chat.text
                chat_data = r_chat.json()
                print("\n=== POST /api/chat (model:", chat_data.get("model"), ") ===")
                print(chat_data["text"])
        finally:
            analytics.DATA_PATH = orig_path


if __name__ == "__main__":
    run_tests()
