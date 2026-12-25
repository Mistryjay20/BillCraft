"""Small FastAPI facade for the isolated Supabase Auth/PostgREST prototype."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.postgrest import PostgRESTUnavailable, read_tenant_records
from app.security import InvalidAccessToken, JwksUnavailable, make_jwks_client, verify_supabase_access_token
from app.settings import Settings

bearer_scheme = HTTPBearer(auto_error=False)


def create_app(
    settings: Settings | None = None,
    *,
    jwks_client: Any | None = None,
    postgrest_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    config = settings or Settings.from_environment()
    app = FastAPI(title="BillCraft Supabase Security Prototype", version="0.1.0")
    app.state.prototype_settings = config
    app.state.jwks_client = jwks_client if jwks_client is not None else make_jwks_client(config)
    app.state.postgrest_transport = postgrest_transport
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "integration": "not-probed"}

    async def verified_bearer(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    ) -> str:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Bearer authentication required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            await verify_supabase_access_token(
                credentials.credentials,
                request.app.state.prototype_settings,
                request.app.state.jwks_client,
            )
        except InvalidAccessToken:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid access token",
                headers={"WWW-Authenticate": "Bearer"},
            ) from None
        except JwksUnavailable:
            raise HTTPException(status_code=503, detail="Authentication verification unavailable") from None
        return credentials.credentials

    @app.get("/api/tenant-records")
    async def tenant_records(
        organization_id: UUID,
        request: Request,
        user_access_token: str = Depends(verified_bearer),
    ) -> list[dict[str, Any]]:
        try:
            return await read_tenant_records(
                settings=request.app.state.prototype_settings,
                user_access_token=user_access_token,
                organization_id=organization_id,
                transport=request.app.state.postgrest_transport,
            )
        except PostgRESTUnavailable:
            raise HTTPException(status_code=502, detail="Data API request failed") from None

    return app


app = create_app()
