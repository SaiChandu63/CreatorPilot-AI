import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from .config import settings
from .db import Base, engine, get_db
from .integrations import groq_client, hindsight_client, serialize_model
from .models import Brand, Campaign, ContentAsset, Conversation, Message, Notification, User
from .schemas import (
    BrandInput,
    CampaignInput,
    ChatInput,
    GenerateInput,
    LoginInput,
    PreferencesInput,
    RegisterInput,
    TokenOutput,
    UserOutput,
)
from .security import create_access_token, hash_password, read_access_token, verify_password

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("creatorpilot")

app = FastAPI(title=settings.app_name, version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
DbSession = Annotated[AsyncSession, Depends(get_db)]


@app.on_event("startup")
async def create_tables() -> None:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


@app.on_event("shutdown")
async def close_engine() -> None:
    await engine.dispose()


async def current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: DbSession,
) -> User:
    try:
        user_id = read_access_token(token)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account no longer exists")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_groq():
    try:
        return groq_client()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


async def with_hindsight(user: User, operation):
    client = hindsight_client()
    try:
        return await operation(client, user.memory_bank_id)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Hindsight request failed for bank %s", user.memory_bank_id)
        raise HTTPException(
            status_code=503,
            detail="Hindsight memory service is unavailable. Check HINDSIGHT_BASE_URL and the Hindsight service.",
        ) from exc
    finally:
        await client.aclose()


async def add_notification(db: AsyncSession, user_id: UUID, title: str, detail: str) -> None:
    db.add(Notification(user_id=user_id, title=title, detail=detail))


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.post("/api/auth/register", response_model=TokenOutput, status_code=201)
async def register(payload: RegisterInput, db: DbSession):
    email = payload.email.lower()
    if await db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    user_id = uuid.uuid4()
    bank_id = f"creatorpilot-{user_id.hex}"
    user = User(
        id=user_id,
        name=payload.name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        memory_bank_id=bank_id,
    )

    async def create_bank(client, memory_bank_id):
        await client.acreate_bank(
            bank_id=memory_bank_id,
            name=f"{payload.name.strip()}'s CreatorPilot brand memory",
            mission=(
                "Remember durable brand information, audience preferences, campaign learnings, "
                "content preferences, and feedback that can improve future marketing advice."
            ),
            disposition={"skepticism": 3, "literalism": 3, "empathy": 4},
        )

    await with_hindsight(user, create_bank)
    db.add(user)
    await db.commit()
    return TokenOutput(access_token=create_access_token(user_id))


@app.post("/api/auth/login", response_model=TokenOutput)
async def login(payload: LoginInput, db: DbSession):
    user = await db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    return TokenOutput(access_token=create_access_token(user.id))


@app.get("/api/auth/me", response_model=UserOutput)
async def me(user: CurrentUser):
    return user


@app.get("/api/brand")
async def get_brand(user: CurrentUser, db: DbSession):
    brand = await db.scalar(select(Brand).where(Brand.user_id == user.id))
    return serialize_model(brand) if brand else None


@app.put("/api/brand")
async def save_brand(payload: BrandInput, user: CurrentUser, db: DbSession):
    brand = await db.scalar(select(Brand).where(Brand.user_id == user.id))
    values = payload.model_dump()
    if brand is None:
        brand = Brand(user_id=user.id, **values)
        db.add(brand)
    else:
        for key, value in values.items():
            setattr(brand, key, value)
    user.onboarded = True

    memory_content = (
        f"Brand profile for {payload.business_name}. Niche: {payload.niche}. "
        f"Target audience: {payload.audience}. Preferred voice: {payload.tone}. "
        f"Offer: {payload.offer or 'Not specified'}. Platforms: {', '.join(payload.platforms) or 'Not specified'}."
    )

    async def retain_brand(client, bank_id):
        await client.aretain(
            bank_id=bank_id,
            content=memory_content,
            context="brand profile and marketing preferences",
            document_id="brand-profile",
            metadata={"source": "creatorpilot_brand_profile"},
            retain_async=False,
        )

    await with_hindsight(user, retain_brand)
    await db.commit()
    await db.refresh(brand)
    return serialize_model(brand)


@app.get("/api/campaigns")
async def list_campaigns(user: CurrentUser, db: DbSession):
    campaigns = await db.scalars(
        select(Campaign).where(Campaign.user_id == user.id).order_by(Campaign.created_at.desc())
    )
    return [serialize_model(campaign) for campaign in campaigns]


@app.post("/api/campaigns", status_code=201)
async def create_campaign(payload: CampaignInput, user: CurrentUser, db: DbSession):
    if payload.start_date and payload.end_date and payload.end_date < payload.start_date:
        raise HTTPException(status_code=422, detail="Campaign end date must be after its start date")
    campaign = Campaign(user_id=user.id, **payload.model_dump())
    db.add(campaign)
    await db.flush()
    await add_notification(db, user.id, "Campaign created", f"{campaign.name} is ready to plan.")
    await db.commit()
    await db.refresh(campaign)

    async def retain_campaign(client, bank_id):
        await client.aretain(
            bank_id=bank_id,
            content=(
                f"Marketing campaign: {campaign.name}. Objective: {campaign.objective}. "
                f"Channel: {campaign.channel}. Status: {campaign.status}."
            ),
            context="marketing campaign",
            document_id=f"campaign-{campaign.id}",
            metadata={"source": "creatorpilot_campaign", "campaign_id": str(campaign.id)},
            retain_async=False,
        )

    await with_hindsight(user, retain_campaign)
    return serialize_model(campaign)


@app.patch("/api/campaigns/{campaign_id}")
async def update_campaign(campaign_id: UUID, payload: CampaignInput, user: CurrentUser, db: DbSession):
    campaign = await db.scalar(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == user.id)
    )
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if payload.start_date and payload.end_date and payload.end_date < payload.start_date:
        raise HTTPException(status_code=422, detail="Campaign end date must be after its start date")
    for key, value in payload.model_dump().items():
        setattr(campaign, key, value)
    await db.commit()
    await db.refresh(campaign)
    return serialize_model(campaign)


@app.post("/api/content/generate", status_code=201)
async def generate_content(payload: GenerateInput, user: CurrentUser, db: DbSession):
    brand = await db.scalar(select(Brand).where(Brand.user_id == user.id))

    async def recall_context(client, bank_id):
        return await client.arecall(
            bank_id=bank_id,
            query=f"Brand, audience, tone, offer, and past campaign preferences relevant to: {payload.prompt}",
            budget="mid",
            max_tokens=1200,
        )

    recalled = await with_hindsight(user, recall_context)
    memories = [item.text for item in recalled.results]
    brand_context = ""
    if brand:
        brand_context = (
            f"\nBrand: {brand.business_name}; niche: {brand.niche}; audience: {brand.audience}; "
            f"tone: {brand.tone}; offer: {brand.offer}; platforms: {', '.join(brand.platforms)}."
        )
    memory_context = "\nRelevant stored brand memories:\n" + "\n".join(f"- {item}" for item in memories) if memories else ""
    formats = {
        "reel": "Write an Instagram Reel script with a strong hook, scene-by-scene direction, spoken lines, and a clear CTA. Keep it shootable.",
        "caption": "Write a natural, high-quality social caption with a strong opening and a clear CTA. Avoid generic filler.",
        "hashtags": "Return a focused set of relevant hashtags grouped by broad, niche, and community tags. No explanation.",
        "ideas": "Give 5 specific, distinct campaign or content ideas with a short rationale and an actionable first step.",
    }
    try:
        response = await require_groq().chat.completions.create(
            model=settings.groq_model,
            temperature=0.75,
            max_tokens=1200,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are CreatorPilot, an experienced social marketing strategist. "
                        "Use stored facts as context, never invent brand facts, and provide immediately usable work. "
                        f"{formats[payload.kind]}{brand_context}{memory_context}"
                    ),
                },
                {"role": "user", "content": f"Platform: {payload.platform}\nRequest: {payload.prompt}"},
            ],
        )
    except Exception as exc:
        logger.exception("Groq generation failed")
        raise HTTPException(status_code=502, detail="Groq could not generate content. Please try again.") from exc
    generated = response.choices[0].message.content
    if not generated:
        raise HTTPException(status_code=502, detail="Groq returned an empty response. Please try again.")

    asset = ContentAsset(user_id=user.id, kind=payload.kind, prompt=payload.prompt, content=generated)
    db.add(asset)
    await add_notification(db, user.id, "Content generated", f"Your {payload.kind} draft is ready.")
    await db.commit()
    await db.refresh(asset)
    return {
        "id": str(asset.id),
        "kind": asset.kind,
        "content": asset.content,
        "created_at": asset.created_at,
        "memories_used": len(memories),
    }


@app.get("/api/content")
async def list_content(user: CurrentUser, db: DbSession):
    assets = await db.scalars(
        select(ContentAsset).where(ContentAsset.user_id == user.id).order_by(ContentAsset.created_at.desc()).limit(50)
    )
    return [serialize_model(asset) for asset in assets]


@app.get("/api/chat/conversations")
async def list_conversations(user: CurrentUser, db: DbSession):
    conversations = await db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(50)
    )
    return [serialize_model(conversation) for conversation in conversations]


@app.get("/api/chat/conversations/{conversation_id}")
async def get_conversation(conversation_id: UUID, user: CurrentUser, db: DbSession):
    conversation = await db.scalar(
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {
        "id": str(conversation.id),
        "title": conversation.title,
        "messages": [serialize_model(message) for message in conversation.messages],
    }


@app.post("/api/chat")
async def chat(payload: ChatInput, user: CurrentUser, db: DbSession):
    if payload.conversation_id:
        conversation = await db.scalar(
            select(Conversation)
            .options(selectinload(Conversation.messages))
            .where(Conversation.id == payload.conversation_id, Conversation.user_id == user.id)
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        conversation = Conversation(user_id=user.id, title=payload.message[:72].strip())
        db.add(conversation)
        await db.flush()

    async def recall_context(client, bank_id):
        return await client.arecall(
            bank_id=bank_id,
            query=payload.message,
            budget="mid",
            max_tokens=1200,
        )

    recalled = await with_hindsight(user, recall_context)
    brand = await db.scalar(select(Brand).where(Brand.user_id == user.id))
    brand_context = (
        f"Business: {brand.business_name}. Niche: {brand.niche}. Audience: {brand.audience}. "
        f"Voice: {brand.tone}. Offer: {brand.offer}."
        if brand else "The user has not completed their brand profile yet."
    )
    memory_context = "\nRelevant Hindsight memories:\n" + "\n".join(
        f"- {item.text}" for item in recalled.results
    ) if recalled.results else "\nNo directly relevant memories were found."

    history = [
        {"role": message.role, "content": message.content}
        for message in conversation.messages[-12:]
    ]
    try:
        response = await require_groq().chat.completions.create(
            model=settings.groq_model,
            temperature=0.65,
            max_tokens=1200,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are CreatorPilot AI, a practical marketing partner for creators and small businesses. "
                        "Give specific, concise, brand-aware recommendations. Never claim access to live social analytics. "
                        f"{brand_context}{memory_context}"
                    ),
                },
                *history,
                {"role": "user", "content": payload.message},
            ],
        )
    except Exception as exc:
        logger.exception("Groq chat completion failed")
        raise HTTPException(status_code=502, detail="Groq could not answer this message. Please try again.") from exc
    answer = response.choices[0].message.content
    if not answer:
        raise HTTPException(status_code=502, detail="Groq returned an empty response. Please try again.")

    async def retain_exchange(client, bank_id):
        await client.aretain(
            bank_id=bank_id,
            content=f"User: {payload.message}\nCreatorPilot: {answer}",
            context="marketing assistant conversation",
            document_id=f"chat-{uuid.uuid4()}",
            metadata={"source": "creatorpilot_chat", "conversation_id": str(conversation.id)},
            retain_async=False,
        )

    await with_hindsight(user, retain_exchange)
    user_message = Message(conversation_id=conversation.id, role="user", content=payload.message)
    assistant_message = Message(conversation_id=conversation.id, role="assistant", content=answer)
    db.add_all([user_message, assistant_message])
    conversation.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return {
        "conversation_id": str(conversation.id),
        "user_message": serialize_model(user_message),
        "assistant_message": serialize_model(assistant_message),
        "memories_used": len(recalled.results),
    }


@app.get("/api/memory")
async def list_memories(user: CurrentUser, query: str | None = None):
    async def get_memories(client, bank_id):
        return await client.alist_memories(
            bank_id=bank_id,
            search_query=query,
            limit=50,
            offset=0,
        )

    response = await with_hindsight(user, get_memories)
    return serialize_model(response)


@app.post("/api/memory/recall")
async def recall_memory(payload: dict, user: CurrentUser):
    query = str(payload.get("query", "")).strip()
    if not query or len(query) > 1000:
        raise HTTPException(status_code=422, detail="Enter a search question up to 1000 characters")

    async def recall(client, bank_id):
        return await client.arecall(bank_id=bank_id, query=query, budget="mid", max_tokens=1800)

    response = await with_hindsight(user, recall)
    return serialize_model(response)


@app.get("/api/analytics")
async def analytics(user: CurrentUser, db: DbSession):
    since = datetime.now(timezone.utc) - timedelta(days=7)
    campaign_count = await db.scalar(select(func.count()).select_from(Campaign).where(Campaign.user_id == user.id)) or 0
    active_campaigns = await db.scalar(
        select(func.count()).select_from(Campaign).where(
            Campaign.user_id == user.id, Campaign.status == "active"
        )
    ) or 0
    content_count = await db.scalar(select(func.count()).select_from(ContentAsset).where(ContentAsset.user_id == user.id)) or 0
    recent_content = await db.scalar(
        select(func.count()).select_from(ContentAsset).where(
            ContentAsset.user_id == user.id, ContentAsset.created_at >= since
        )
    ) or 0
    chat_count = await db.scalar(
        select(func.count()).select_from(Conversation).where(Conversation.user_id == user.id)
    ) or 0
    activity = await db.execute(
        select(func.date(ContentAsset.created_at).label("day"), func.count().label("count"))
        .where(ContentAsset.user_id == user.id, ContentAsset.created_at >= since)
        .group_by(func.date(ContentAsset.created_at))
        .order_by(func.date(ContentAsset.created_at))
    )
    return {
        "source": "workspace_activity",
        "external_metrics_connected": False,
        "campaigns_total": campaign_count,
        "campaigns_active": active_campaigns,
        "content_total": content_count,
        "content_last_7_days": recent_content,
        "conversations_total": chat_count,
        "content_activity": [{"date": str(row.day), "count": row.count} for row in activity],
    }


@app.get("/api/settings")
async def get_settings(user: CurrentUser):
    return {
        "email_notifications": user.preferences.get("email_notifications", True),
        "weekly_digest": user.preferences.get("weekly_digest", True),
        "default_platform": user.preferences.get("default_platform", "Instagram"),
    }


@app.put("/api/settings")
async def save_settings(payload: PreferencesInput, user: CurrentUser, db: DbSession):
    user.preferences = payload.model_dump()
    await db.commit()
    return payload.model_dump()


@app.get("/api/notifications")
async def notifications(user: CurrentUser, db: DbSession):
    items = await db.scalars(
        select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(30)
    )
    return [serialize_model(item) for item in items]


@app.patch("/api/notifications/{notification_id}/read")
async def mark_notification_read(notification_id: UUID, user: CurrentUser, db: DbSession):
    item = await db.scalar(
        select(Notification).where(Notification.id == notification_id, Notification.user_id == user.id)
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    item.read = True
    await db.commit()
    return {"id": str(item.id), "read": True}
