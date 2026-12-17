from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class LoginInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenOutput(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOutput(BaseModel):
    id: UUID
    name: str
    email: EmailStr
    onboarded: bool

    model_config = ConfigDict(from_attributes=True)


class BrandInput(BaseModel):
    business_name: str = Field(min_length=2, max_length=160)
    niche: str = Field(min_length=2, max_length=160)
    audience: str = Field(min_length=2, max_length=2000)
    tone: str = Field(min_length=2, max_length=100)
    offer: str = Field(default="", max_length=2000)
    platforms: list[str] = Field(default_factory=list, max_length=8)


class CampaignInput(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    objective: str = Field(default="", max_length=3000)
    channel: str = Field(default="Instagram", max_length=80)
    status: Literal["draft", "active", "completed"] = "draft"
    start_date: datetime | None = None
    end_date: datetime | None = None


class GenerateInput(BaseModel):
    kind: Literal["reel", "caption", "hashtags", "ideas"]
    prompt: str = Field(min_length=3, max_length=3000)
    platform: str = Field(default="Instagram", max_length=80)


class ChatInput(BaseModel):
    message: str = Field(min_length=1, max_length=6000)
    conversation_id: UUID | None = None


class PreferencesInput(BaseModel):
    email_notifications: bool = True
    weekly_digest: bool = True
    default_platform: str = Field(default="Instagram", max_length=80)


class MessageOutput(BaseModel):
    id: UUID
    role: str
    content: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
