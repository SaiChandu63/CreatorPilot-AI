from groq import AsyncGroq
from hindsight_client import Hindsight

from .config import settings


def groq_client() -> AsyncGroq:
    if not settings.groq_api_key:
        raise RuntimeError("Groq is not configured. Set GROQ_API_KEY on the backend.")
    return AsyncGroq(api_key=settings.groq_api_key)


def hindsight_client() -> Hindsight:
    return Hindsight(
        base_url=settings.hindsight_base_url,
        api_key=settings.hindsight_api_key or None,
        timeout=30.0,
    )


def serialize_model(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if isinstance(value, list):
        return [serialize_model(item) for item in value]
    return value
