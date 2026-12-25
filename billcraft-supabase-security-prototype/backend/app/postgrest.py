"""Minimal user-scoped PostgREST client; never substitutes a privileged key."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx

from app.settings import Settings


class PostgRESTUnavailable(Exception):
    """The upstream data API did not return a usable response."""


async def read_tenant_records(
    *,
    settings: Settings,
    user_access_token: str,
    organization_id: UUID,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[dict[str, Any]]:
    """Forward the verified user's original JWT for PostgREST/RLS enforcement."""
    if not settings.is_ready_for_auth() or not settings.rest_url:
        raise PostgRESTUnavailable from None

    url = f"{settings.rest_url}/tenant_records"
    headers = {
        "apikey": settings.publishable_key or "",
        "Authorization": f"Bearer {user_access_token}",
        "Accept-Profile": settings.postgrest_schema,
        "Accept": "application/json",
    }
    params = {
        "select": "id,organization_id,label",
        "organization_id": f"eq.{organization_id}",
        "order": "label.asc",
    }
    try:
        async with httpx.AsyncClient(
            transport=transport,
            timeout=settings.postgrest_timeout_seconds,
            follow_redirects=False,
        ) as client:
            response = await client.get(url, headers=headers, params=params)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        raise PostgRESTUnavailable from None

    if not isinstance(payload, list) or any(not isinstance(row, dict) for row in payload):
        raise PostgRESTUnavailable from None
    return payload
