import httpx
from fastapi import HTTPException
import uuid
from app.database.config import settings
from app.utils.redis import redis_client


async def oauth_route():
    payload = {
        "grant_type": settings.ClientCredential,
        "client_id": settings.Source,
        "audience": settings.Resource,
        "client_secret": settings.ClientSecret,
        "scope": "store:read",
    }
