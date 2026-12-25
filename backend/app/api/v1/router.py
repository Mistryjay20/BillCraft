"""Aggregated v1 API router assembling all modular domain sub-routers."""

from fastapi import APIRouter

from app.api.v1 import (
    auth,
    billing,
    catalog,
    documents,
    files,
    health,
    orgs,
    public_quotations,
    reports,
    templates,
)
from app.services.document_service import get_storage

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(orgs.router)
api_router.include_router(templates.router)
api_router.include_router(catalog.router)
api_router.include_router(billing.router)
api_router.include_router(documents.router)
api_router.include_router(files.router)
api_router.include_router(reports.router)
api_router.include_router(public_quotations.router)

__all__ = ["api_router", "get_storage"]
