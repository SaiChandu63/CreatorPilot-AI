"""Comprehensive acceptance test suite (Section 10 tests 1-9 + Section 9 error checks)."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

import analytics
import main
import memory


def _register_and_login(client: TestClient, email: str = "demo@biteshoots.test") -> dict[str, object]:
    """Verify unauthenticated protection, register a user, and keep session cookie active."""
    assert client.get("/api/stats").status_code == 401
    me_before = client.get("/api/auth/me").json()
    assert me_before["authenticated"] is False

    r_reg = client.post(
        "/api/auth/register",
        json={"name": "Alex Demo", "email": email, "password": "password123"},
    )
    assert r_reg.status_code == 200, r_reg.text
    assert client.get("/api/auth/me").json()["authenticated"] is True
    return r_reg.json()


def run_test_2_hindsight_stopped() -> dict[str, object]:
    """Test 2: With Hindsight unreachable, all endpoints return 200 and memory_engine == 'local fallback'."""
    orig_path = analytics.DATA_PATH
    orig_url = os.environ.get("HINDSIGHT_URL")
    orig_key = os.environ.get("HINDSIGHT_API_KEY")

    with tempfile.TemporaryDirectory() as tmpdir:
        analytics.DATA_PATH = Path(tmpdir) / "data.json"
        memory.close_client()
        os.environ["HINDSIGHT_URL"] = "http://127.0.0.1:19999"
        os.environ["HINDSIGHT_API_KEY"] = ""
        memory._set_hs_ok(False)
        statuses: dict[str, int] = {}
        try:
            with TestClient(main.app) as client:
                _register_and_login(client, "offline@biteshoots.test")
                statuses["GET /"] = client.get("/").status_code
                statuses["POST /api/seed"] = client.post("/api/seed").status_code
                statuses["GET /api/brand"] = client.get("/api/brand").status_code
                statuses["POST /api/brand"] = client.post(
                    "/api/brand",
                    json={
                        "name": "BITESHOOTS",
                        "type": "video editing and cinematic shoots",
                        "tone": "Modern, professional",
                        "audience": "local restaurants and cafes",
                        "goals": "get more booking enquiries",
                    },
                ).status_code
                statuses["GET /api/campaigns"] = client.get("/api/campaigns").status_code
                r_camp = client.post(
                    "/api/campaigns",
                    json={
                        "name": "Local fallback test reel",
                        "format": "Reel",
                        "hook": "question",
                        "topic": "coffee lighting",
                    },
                )
                statuses["POST /api/campaigns"] = r_camp.status_code
                cid = r_camp.json()["id"]
                statuses["POST /api/campaigns/{id}/results"] = client.post(
                    f"/api/campaigns/{cid}/results",
                    json={"reach": 2500, "engagement": 6.5, "saves": 90},
                ).status_code
                statuses["POST /api/feedback"] = client.post(
                    "/api/feedback",
                    json={"kind": "caption", "text": "Hurry buy now!", "liked": False, "reason": "too pushy"},
                ).status_code
                statuses["POST /api/script"] = client.post(
                    "/api/script", json={"topic": "cafe lighting", "tone": "", "language": "English"}
                ).status_code
                statuses["POST /api/caption"] = client.post(
                    "/api/caption", json={"topic": "cafe lighting", "tone": "", "language": "English"}
                ).status_code
                statuses["POST /api/chat"] = client.post(
                    "/api/chat", json={"message": "What hook works best?"}
                ).status_code
                r_ins = client.get("/api/insights")
                statuses["GET /api/insights"] = r_ins.status_code
                statuses["GET /api/memory"] = client.get("/api/memory").status_code
                r_stats = client.get("/api/stats")
                statuses["GET /api/stats"] = r_stats.status_code
                engine = r_stats.json()["memory_engine"]
                assert all(code == 200 for code in statuses.values()), statuses
                assert engine == "local fallback", engine
                assert bool(r_ins.json().get("reflection", "").strip())
                return {"statuses": statuses, "memory_engine": engine}
        finally:
            memory.close_client()
            if orig_url is None:
                os.environ.pop("HINDSIGHT_URL", None)
            else:
                os.environ["HINDSIGHT_URL"] = orig_url
            if orig_key is None:
                os.environ.pop("HINDSIGHT_API_KEY", None)
            else:
                os.environ["HINDSIGHT_API_KEY"] = orig_key
            analytics.DATA_PATH = orig_path


def run_live_tests() -> dict[str, object]:
    """Run Tests 1, 3, 4, 5, 6, 7, 8 (HTTP), 9, plus empty/validation checks."""
    memory.load_env_file()
    orig_path = analytics.DATA_PATH
    results: dict[str, object] = {}

    with tempfile.TemporaryDirectory() as tmpdir:
        analytics.DATA_PATH = Path(tmpdir) / "data.json"
        try:
            with TestClient(main.app) as client:
                # Auth flow test: register, duplicate 409, wrong password 401, logout -> 401, login -> 200
                _register_and_login(client, "creator@biteshoots.test")
                r_dup = client.post(
                    "/api/auth/register",
                    json={"name": "Dup", "email": "creator@biteshoots.test", "password": "password123"},
                )
                assert r_dup.status_code == 409, r_dup.text
                r_bad_pw = client.post(
                    "/api/auth/login",
                    json={"email": "creator@biteshoots.test", "password": "wrongpassword"},
                )
                assert r_bad_pw.status_code == 401, r_bad_pw.text
                r_out = client.post("/api/auth/logout")
                assert r_out.status_code == 200, r_out.text
                assert client.get("/api/stats").status_code == 401
                assert client.get("/api/auth/me").json()["authenticated"] is False
                r_in = client.post(
                    "/api/auth/login",
                    json={"email": "creator@biteshoots.test", "password": "password123"},
                )
                assert r_in.status_code == 200, r_in.text
                assert client.get("/api/auth/me").json()["authenticated"] is True
                results["auth_flow"] = {
                    "register": 200,
                    "duplicate_email": r_dup.status_code,
                    "bad_password": r_bad_pw.status_code,
                    "logout_revoked": True,
                    "login": r_in.status_code,
                }

                # Empty state + validation check (Section 9)
                empty_stats = client.get("/api/stats").json()
                empty_insights = client.get("/api/insights").json()
                bad_camp = client.post("/api/campaigns", json={"name": "", "format": "Reel", "hook": "question"})
                empty_insights_ok = "No campaign results" in empty_insights["reflection"]
                assert empty_stats["campaigns"] == 0
                assert empty_insights_ok, empty_insights
                assert bad_camp.status_code == 422
                results["empty_and_validation"] = {
                    "empty_campaigns": empty_stats["campaigns"],
                    "empty_insights_ok": empty_insights_ok,
                    "invalid_campaign_status": bad_camp.status_code,
                }

                # Test 9 (Before): script on empty brand
                r_before = client.post(
                    "/api/script",
                    json={"topic": "restaurant food videos", "tone": "", "language": "English"},
                )
                assert r_before.status_code == 200, r_before.text
                before_data = r_before.json()

                # Test 1: Seed + Stats
                r_seed = client.post("/api/seed")
                assert r_seed.status_code == 200, r_seed.text
                r_stats = client.get("/api/stats")
                assert r_stats.status_code == 200, r_stats.text
                stats = r_stats.json()
                assert stats["campaigns"] == 8, stats
                assert stats["reach"] == 36600, stats
                assert stats["engagement"] == 5.4, stats
                assert stats["patterns"]["hook"][0]["name"] == "question", stats["patterns"]
                results["test_1"] = {
                    "campaigns": stats["campaigns"],
                    "reach": stats["reach"],
                    "engagement": stats["engagement"],
                    "top_hook": stats["patterns"]["hook"][0]["name"],
                }

                # Test 3: Hindsight running -> memory_engine == "Hindsight" and non-empty reflection
                r_ins = client.get("/api/insights")
                assert r_ins.status_code == 200, r_ins.text
                reflection = r_ins.json().get("reflection", "").strip()
                stats_after_ins = client.get("/api/stats").json()
                assert stats_after_ins["memory_engine"] == "Hindsight", stats_after_ins
                assert len(reflection) > 0
                results["test_3"] = {
                    "memory_engine": stats_after_ins["memory_engine"],
                    "reflection_len": len(reflection),
                    "reflection_preview": reflection[:220],
                }

                # Test 4 & Test 9 (After): Seeded script with GROQ_API_KEY
                r_after = client.post(
                    "/api/script",
                    json={"topic": "restaurant food videos", "tone": "", "language": "English"},
                )
                assert r_after.status_code == 200, r_after.text
                after_data = r_after.json()
                after_text = after_data["text"].strip()
                lines = [ln.strip() for ln in after_text.splitlines() if ln.strip()]
                last_line = lines[-1] if lines else ""
                lower_after = after_text.lower()
                salesy_markers = ["limited time offer", "book now!!!", "hurry", "act fast", "buy now"]
                has_salesy = any(m in lower_after for m in salesy_markers)
                has_question_or_qhook = ("?" in after_text) or ("question" in lower_after)
                assert after_data["model"] != "demo-mode", after_data
                assert has_question_or_qhook, after_text
                assert last_line.lower().startswith("why:"), last_line
                assert not has_salesy, after_text
                results["test_4"] = {
                    "model": after_data["model"],
                    "has_question_hook": has_question_or_qhook,
                    "ends_with_why": last_line,
                    "has_salesy": has_salesy,
                }
                remembered_markers = (
                    "biteshoots",
                    "calm",
                    "premium",
                    "sales",
                    "food reels",
                    "8,200",
                    "8200",
                    "9,100",
                    "9100",
                    "9.4",
                    "9.2",
                    "question",
                )
                assert len(before_data.get("memories", [])) == 0, before_data
                assert "biteshoots" not in before_data["text"].lower(), before_data["text"]
                assert len(after_data.get("memories", [])) > 0, after_data
                assert any(m in lower_after for m in remembered_markers), after_text
                results["test_9"] = {
                    "before_memories": len(before_data.get("memories", [])),
                    "before_mentions_biteshoots": "biteshoots" in before_data["text"].lower(),
                    "before_preview": before_data["text"][:160],
                    "after_memories": len(after_data.get("memories", [])),
                    "after_mentions_biteshoots": "biteshoots" in lower_after,
                    "after_preview": after_text[:200],
                }

                # Test 5: POST /api/feedback (liked=false) -> GET /api/memory preferences
                reason = "too pushy and generic"
                r_fb = client.post(
                    "/api/feedback",
                    json={
                        "kind": "script",
                        "text": "Limited offer! Book right now!",
                        "liked": False,
                        "reason": reason,
                    },
                )
                assert r_fb.status_code == 200, r_fb.text
                prefs = client.get("/api/memory").json()["preferences"]
                assert any(reason in p["text"] for p in prefs), prefs
                results["test_5"] = {"preferences_count": len(prefs), "latest": prefs[-1]["text"]}

                # Test 6: POST /api/campaigns then /results updates /api/stats totals
                r_camp = client.post(
                    "/api/campaigns",
                    json={
                        "name": "Morning pour question reel",
                        "format": "Reel",
                        "hook": "question",
                        "topic": "coffee pour",
                    },
                )
                assert r_camp.status_code == 200, r_camp.text
                cid = r_camp.json()["id"]
                r_res = client.post(
                    f"/api/campaigns/{cid}/results",
                    json={"reach": 4000, "engagement": 8.0, "saves": 200},
                )
                assert r_res.status_code == 200, r_res.text
                stats_updated = client.get("/api/stats").json()
                assert stats_updated["campaigns"] == 9, stats_updated
                assert stats_updated["reach"] == 40600, stats_updated
                assert stats_updated["engagement"] == 5.7, stats_updated
                results["test_6"] = {
                    "campaigns": stats_updated["campaigns"],
                    "reach": stats_updated["reach"],
                    "engagement": stats_updated["engagement"],
                }

                # Test 7: POST /api/campaigns/999/results -> 404
                r_404 = client.post(
                    "/api/campaigns/999/results",
                    json={"reach": 100, "engagement": 1.0, "saves": 5},
                )
                assert r_404.status_code == 404, r_404.text
                results["test_7"] = {"status": r_404.status_code, "detail": r_404.json()}

                # Test 8 (HTTP check): GET /
                r_home = client.get("/")
                assert r_home.status_code == 200
                assert "CREATORPILOT" in r_home.text
                results["test_8_http"] = {"status": r_home.status_code, "bytes": len(r_home.text)}
        finally:
            analytics.DATA_PATH = orig_path

    return results


def main_run() -> None:
    t2 = run_test_2_hindsight_stopped()
    print("PASS TEST 2:", t2)
    live = run_live_tests()
    for k, v in live.items():
        print(f"PASS {k.upper()}:", v)


if __name__ == "__main__":
    main_run()
