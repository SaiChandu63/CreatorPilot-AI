"""Stage 3 acceptance tests (1, 5, 6, 7) using FastAPI TestClient."""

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
                    json={"name": "Stage3 User", "email": "stage3@test.local", "password": "password123"},
                )
                assert r_reg.status_code == 200, r_reg.text
                # Test 1: POST /api/seed, then GET /api/stats
                r_seed = client.post("/api/seed")
                assert r_seed.status_code == 200, r_seed.text
                r_stats = client.get("/api/stats")
                assert r_stats.status_code == 200, r_stats.text
                stats = r_stats.json()
                assert stats["campaigns"] == 8, stats
                assert stats["reach"] == 36600, stats
                assert stats["engagement"] == 5.4, stats
                assert stats["patterns"]["hook"][0]["name"] == "question", stats["patterns"]
                print(
                    "PASS Test 1:",
                    {
                        "campaigns": stats["campaigns"],
                        "reach": stats["reach"],
                        "engagement": stats["engagement"],
                        "top_hook": stats["patterns"]["hook"][0],
                        "memory_engine": stats["memory_engine"],
                    },
                )

                # Test 5: POST /api/feedback (liked=false, reason) -> GET /api/memory preferences
                reason = "too repetitive and pushy"
                r_fb = client.post(
                    "/api/feedback",
                    json={
                        "kind": "script",
                        "text": "Buy now before it ends today!",
                        "liked": False,
                        "reason": reason,
                    },
                )
                assert r_fb.status_code == 200, r_fb.text
                r_mem = client.get("/api/memory")
                assert r_mem.status_code == 200, r_mem.text
                prefs = r_mem.json()["preferences"]
                assert any(reason in p["text"] for p in prefs), prefs
                print("PASS Test 5: preferences count =", len(prefs), "latest =", prefs[-1]["text"])

                # Test 6: POST /api/campaigns then /results updates /api/stats totals
                r_camp = client.post(
                    "/api/campaigns",
                    json={
                        "name": "Espresso pour slow-motion",
                        "format": "Reel",
                        "hook": "question",
                        "topic": "morning espresso",
                    },
                )
                assert r_camp.status_code == 200, r_camp.text
                camp_id = r_camp.json()["id"]
                assert r_camp.json()["reach"] is None

                r_res = client.post(
                    f"/api/campaigns/{camp_id}/results",
                    json={"reach": 4000, "engagement": 8.0, "saves": 200},
                )
                assert r_res.status_code == 200, r_res.text
                stats_after = client.get("/api/stats").json()
                assert stats_after["campaigns"] == 9, stats_after
                assert stats_after["reach"] == 40600, stats_after
                assert stats_after["engagement"] == 5.7, stats_after
                print(
                    "PASS Test 6:",
                    {
                        "campaigns": stats_after["campaigns"],
                        "reach": stats_after["reach"],
                        "engagement": stats_after["engagement"],
                    },
                )

                # Test 7: POST /api/campaigns/999/results -> 404
                r_404 = client.post(
                    "/api/campaigns/999/results",
                    json={"reach": 100, "engagement": 1.0, "saves": 5},
                )
                assert r_404.status_code == 404, r_404.text
                print("PASS Test 7: status =", r_404.status_code, "detail =", r_404.json())
        finally:
            analytics.DATA_PATH = orig_path


if __name__ == "__main__":
    run_tests()
