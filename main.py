"""CreatorPilot AI FastAPI application."""

from __future__ import annotations

import copy
import json
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any, Literal

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field, field_validator

import analytics
import auth
import llm
import memory

STATIC_INDEX = Path(__file__).resolve().parent / "static" / "index.html"

INSIGHTS_QUERY = (
    "Compare this brand's best and worst campaigns. Which hooks, formats and topics "
    "work, what should it stop doing, and what does the audience want?"
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    memory.load_env_file()
    yield
    llm.close_http_client()
    memory.close_client()


app = FastAPI(title="CreatorPilot AI", lifespan=lifespan)


def _strip_required(v: str) -> str:
    cleaned = v.strip()
    if not cleaned:
        raise ValueError("Field must not be empty")
    return cleaned


class BrandIn(BaseModel):
    name: str = Field(..., min_length=1)
    type: str = Field(default="")
    tone: str = Field(default="")
    audience: str = Field(default="")
    goals: str = Field(default="")

    @field_validator("name")
    @classmethod
    def check_name(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("type", "tone", "audience", "goals")
    @classmethod
    def clean_optional(cls, v: str) -> str:
        return v.strip()


class GenerateIn(BaseModel):
    topic: str = Field(..., min_length=1)
    tone: str = Field(default="")
    language: str = Field(default="English")
    use_memory: bool = Field(default=True)

    @field_validator("topic")
    @classmethod
    def check_topic(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("tone", "language")
    @classmethod
    def clean_text(cls, v: str) -> str:
        return v.strip()


class ChatIn(BaseModel):
    message: str = Field(..., min_length=1)

    @field_validator("message")
    @classmethod
    def check_message(cls, v: str) -> str:
        return _strip_required(v)


class FeedbackIn(BaseModel):
    kind: str = Field(default="content", min_length=1)
    text: str = Field(..., min_length=1)
    liked: bool
    reason: str = Field(default="")

    @field_validator("kind", "text")
    @classmethod
    def check_non_empty(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str) -> str:
        return v.strip()


class CampaignIn(BaseModel):
    name: str = Field(..., min_length=1)
    format: Literal["Reel", "Post", "Story"]
    hook: Literal["question", "tip-list", "story", "promo"]
    topic: str = Field(default="")

    @field_validator("name")
    @classmethod
    def check_name(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("topic")
    @classmethod
    def clean_topic(cls, v: str) -> str:
        return v.strip()


class CampaignResultsIn(BaseModel):
    reach: int = Field(..., ge=0)
    engagement: float = Field(..., ge=0.0, le=100.0)
    saves: int = Field(..., ge=0)


class RegisterIn(BaseModel):
    name: str = Field(..., min_length=1)
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=6)

    @field_validator("name")
    @classmethod
    def check_name(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return auth.normalize_email(v)


class LoginIn(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return v.strip().lower()


def _generate_with_memory(
    data: dict[str, Any],
    recall_query: str,
    task: str,
    *,
    use_memory: bool = True,
) -> dict[str, Any]:
    """Recall relevant facts, compute hook performance, and invoke Groq."""
    has_brand_state = bool(
        (data["brand"].get("name") or "").strip()
        or data["campaigns"]
        or data["facts"]
    )
    if use_memory and has_brand_state:
        recalled = memory.recall_facts(recall_query, facts_mirror=data["facts"], limit=8)
        brand = data["brand"]
        patterns = analytics.compute_patterns(data["campaigns"])
    else:
        recalled = []
        brand = dict(analytics.EMPTY_BRAND)
        patterns = {"hook": [], "format": []}

    system_prompt, user_prompt = llm.build_generation_prompt(
        brand=brand,
        recalled_memories=recalled,
        hook_performance=patterns,
        task=task,
    )
    text, model_used = llm.call_groq(system_prompt, user_prompt)
    return {"text": text, "model": model_used, "memories": recalled}


@app.get("/", response_model=None)
def serve_home():
    if STATIC_INDEX.is_file():
        return FileResponse(STATIC_INDEX)
    return HTMLResponse(
        "<!doctype html><html><body><h1>CreatorPilot AI API</h1>"
        "<p>Backend running. UI will be served from static/index.html.</p></body></html>"
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


def _session_response(user: dict[str, Any], token: str) -> JSONResponse:
    resp = JSONResponse({"ok": True, "user": user, "token": token})
    resp.set_cookie(
        key=auth.SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=auth.SESSION_TTL_SECONDS,
        path="/",
    )
    return resp


@app.get("/api/auth/me")
def auth_me(user: dict[str, Any] | None = Depends(auth.optional_user)) -> dict[str, Any]:
    return {"authenticated": user is not None, "user": user}


@app.post("/api/auth/register")
def auth_register(payload: RegisterIn) -> JSONResponse:
    try:
        user = auth.register_user(payload.name, payload.email, payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    token = auth.create_session(user)
    return _session_response(user, token)


@app.post("/api/auth/login")
def auth_login(payload: LoginIn) -> JSONResponse:
    user = auth.authenticate_user(payload.email, payload.password)
    token = auth.create_session(user)
    return _session_response(user, token)


@app.post("/api/auth/logout")
def auth_logout(
    cp_session: str | None = Cookie(default=None),
    authorization: str | None = Header(default=None),
) -> JSONResponse:
    token = auth.extract_token(cp_session, authorization)
    auth.revoke_session(token)
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(key=auth.SESSION_COOKIE_NAME, path="/")
    return resp


@app.get("/api/brand")
def get_brand(_user: dict[str, Any] = Depends(auth.require_user)) -> dict[str, str]:
    return analytics.load_data()["brand"]


@app.post("/api/brand")
def save_brand(
    payload: BrandIn,
    _user: dict[str, Any] = Depends(auth.require_user),
) -> dict[str, str]:
    brand = payload.model_dump()
    fact = analytics.format_brand_fact(brand)
    with analytics.data_lock():
        data = analytics.load_data()
        data["brand"] = brand
        memory.retain_fact(fact, context="brand_profile", facts_mirror=data["facts"])
        memory.sync_pending_facts(data["facts"])
        analytics.save_data(data)
    return brand


@app.post("/api/script")
def create_script(
    payload: GenerateIn,
    _user: dict[str, Any] = Depends(auth.require_user),
) -> dict[str, Any]:
    data = analytics.load_data()
    brand_tone = data["brand"].get("tone") if payload.use_memory else ""
    tone = payload.tone or brand_tone or "natural"
    language = payload.language or "English"
    task = (
        f"Write a 25-second Reel script about '{payload.topic}' in {language} using a {tone} tone. "
        "Include: Hook, Beat 1, Beat 2, Beat 3, and CTA. "
        "End with one final line starting with 'Why: ' naming which remembered fact shaped this output."
    )
    recall_query = f"Reel script {payload.topic} {tone} winning hook style preferences"
    return _generate_with_memory(data, recall_query, task, use_memory=payload.use_memory)


@app.post("/api/caption")
def create_caption(
    payload: GenerateIn,
    _user: dict[str, Any] = Depends(auth.require_user),
) -> dict[str, Any]:
    data = analytics.load_data()
    brand_tone = data["brand"].get("tone") if payload.use_memory else ""
    tone = payload.tone or brand_tone or "natural"
    language = payload.language or "English"
    task = (
        f"Write a social media caption about '{payload.topic}' in {language} using a {tone} tone, "
        "followed by exactly 8 relevant hashtags. "
        "End with one final line starting with 'Why: ' naming which remembered fact shaped this output."
    )
    recall_query = f"caption {payload.topic} {tone} preferences tone hook"
    return _generate_with_memory(data, recall_query, task, use_memory=payload.use_memory)


@app.post("/api/chat")
def chat_assistant(
    payload: ChatIn,
    _user: dict[str, Any] = Depends(auth.require_user),
) -> dict[str, Any]:
    data = analytics.load_data()
    task = (
        f"Answer the user's marketing question concisely and practically:\n{payload.message}\n\n"
        "End with one final line starting with 'Why: ' naming which remembered fact shaped this output."
    )
    return _generate_with_memory(data, payload.message, task, use_memory=True)


@app.post("/api/feedback")
def submit_feedback(
    payload: FeedbackIn,
    _user: dict[str, Any] = Depends(auth.require_user),
) -> dict[str, Any]:
    fact = analytics.format_preference_fact(
        payload.kind, payload.text, payload.liked, payload.reason
    )
    with analytics.data_lock():
        data = analytics.load_data()
        memory.retain_fact(fact, context="preference", facts_mirror=data["facts"])
        memory.sync_pending_facts(data["facts"])
        analytics.save_data(data)
    return {
        "ok": True,
        "fact": fact,
        "memory_engine": memory.get_memory_engine(),
    }


@app.get("/api/campaigns")
def list_campaigns(_user: dict[str, Any] = Depends(auth.require_user)) -> list[dict[str, Any]]:
    return analytics.load_data()["campaigns"]


@app.post("/api/campaigns")
def create_campaign(
    payload: CampaignIn,
    _user: dict[str, Any] = Depends(auth.require_user),
) -> dict[str, Any]:
    with analytics.data_lock():
        data = analytics.load_data()
        campaigns = data["campaigns"]
        next_id = max((int(c.get("id", 0)) for c in campaigns), default=0) + 1
        campaign = {
            "id": next_id,
            "name": payload.name,
            "format": payload.format,
            "hook": payload.hook,
            "topic": payload.topic,
            "date": date.today().isoformat(),
            "reach": None,
            "engagement": None,
            "saves": None,
        }
        campaigns.append(campaign)
        fact = analytics.format_campaign_planned_fact(campaign)
        memory.retain_fact(fact, context="campaign_planned", facts_mirror=data["facts"])
        memory.sync_pending_facts(data["facts"])
        analytics.save_data(data)
    return campaign


@app.post("/api/campaigns/{campaign_id}/results")
def update_campaign_results(
    campaign_id: int,
    payload: CampaignResultsIn,
    _user: dict[str, Any] = Depends(auth.require_user),
) -> dict[str, Any]:
    with analytics.data_lock():
        data = analytics.load_data()
        target = next((c for c in data["campaigns"] if int(c.get("id", -1)) == campaign_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail=f"Campaign {campaign_id} not found")

        target["reach"] = payload.reach
        target["engagement"] = round(float(payload.engagement), 2)
        target["saves"] = payload.saves

        fact = analytics.format_campaign_result_fact(target)
        memory.retain_fact(fact, context="campaign_result", facts_mirror=data["facts"])
        memory.sync_pending_facts(data["facts"])
        analytics.save_data(data)
    return target


@app.get("/api/stats")
def get_stats(_user: dict[str, Any] = Depends(auth.require_user)) -> dict[str, Any]:
    if memory.ensure_hindsight_status():
        with analytics.data_lock():
            data = analytics.load_data()
            if memory.sync_pending_facts(data["facts"]):
                analytics.save_data(data)
    else:
        data = analytics.load_data()
    return analytics.compute_stats(data, memory.get_memory_engine())


@app.get("/api/insights")
def get_insights(_user: dict[str, Any] = Depends(auth.require_user)) -> dict[str, Any]:
    data = analytics.load_data()
    patterns = analytics.compute_patterns(data["campaigns"])
    if not data["campaigns"] and not data["facts"]:
        return {"patterns": patterns, "reflection": analytics.deterministic_insights(data, patterns)}

    reflection = memory.reflect_insights(INSIGHTS_QUERY)
    if not reflection and data["facts"]:
        facts_text = "\n".join(f"- {f.get('text', '')}" for f in data["facts"])
        prompt = (
            f"Brand: {json.dumps(data['brand'], ensure_ascii=False)}\n"
            f"Measured patterns: {json.dumps(patterns, ensure_ascii=False)}\n"
            f"Remembered facts:\n{facts_text}\n\n"
            f"Task: {INSIGHTS_QUERY}"
        )
        groq_text, model_used = llm.call_groq(llm.RULES, prompt)
        if model_used != "demo-mode":
            reflection = groq_text

    if not reflection:
        reflection = analytics.deterministic_insights(data, patterns)

    return {"patterns": patterns, "reflection": reflection}


@app.get("/api/memory")
def get_memory(_user: dict[str, Any] = Depends(auth.require_user)) -> dict[str, Any]:
    data = analytics.load_data()
    preferences = [
        f for f in data["facts"] if str(f.get("text", "")).startswith("PREFERENCE")
    ]
    return {
        "brand": data["brand"],
        "campaigns": data["campaigns"],
        "preferences": preferences,
        "facts": data["facts"],
    }


@app.post("/api/seed")
def seed_demo_data(_user: dict[str, Any] = Depends(auth.require_user)) -> dict[str, Any]:
    with analytics.data_lock():
        data = analytics.default_data()
        data["brand"] = copy.deepcopy(analytics.SEED_BRAND)
        data["campaigns"] = copy.deepcopy(analytics.SEED_CAMPAIGNS)

        seed_items = [
            {
                "text": analytics.format_brand_fact(data["brand"], on_date="2026-12-01"),
                "context": "brand_profile",
                "timestamp": "2026-12-01T10:00:00Z",
            },
            *[
                {
                    "text": analytics.format_campaign_result_fact(camp),
                    "context": "campaign_result",
                    "timestamp": f"{camp['date']}T12:00:00Z",
                }
                for camp in data["campaigns"]
            ],
        ]
        pref = analytics.SEED_PREFERENCE
        seed_items.append(
            {
                "text": analytics.format_preference_fact(
                    pref["kind"], pref["text"], pref["liked"], pref["reason"], on_date=pref["date"]
                ),
                "context": "preference",
                "timestamp": f"{pref['date']}T15:00:00Z",
            }
        )

        memory.clear_bank()
        memory.retain_batch_facts(seed_items, facts_mirror=data["facts"])
        analytics.save_data(data)
    return analytics.compute_stats(data, memory.get_memory_engine())
