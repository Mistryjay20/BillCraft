"""System health, PostgreSQL connectivity, storage health, and readiness endpoints."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.database import check_database_connectivity
from app.services import document_service

router = APIRouter()


@router.get("/health")
def health():
    return {
        "status": "ok",
        "service": "billcraft-fastapi",
        "version": "1.0.0",
        "environment": settings.ENVIRONMENT,
        "storageDriver": settings.STORAGE_DRIVER,
    }


@router.get("/health/db")
def health_db():
    ok, detail = check_database_connectivity()
    payload = {
        "status": "ok" if ok else "unavailable",
        "dialect": "postgresql",
        "detail": detail,
    }
    if not ok:
        return JSONResponse(status_code=503, content=payload)
    return payload


@router.get("/health/storage")
def health_storage():
    driver_name = settings.STORAGE_DRIVER
    try:
        driver = document_service.get_storage()
        driver_name = getattr(driver, "driver_name", driver_name)
        ok, detail = driver.check_health()
    except Exception:
        ok, detail = False, "Storage initialization failed"
    if not ok and not settings.expose_error_details:
        detail = "Storage unavailable"
    payload = {
        "status": "ok" if ok else "unavailable",
        "driver": driver_name,
        "detail": detail,
    }
    if not ok:
        return JSONResponse(status_code=503, content=payload)
    return payload


@router.get("/health/ready")
def health_ready():
    db_ok, db_detail = check_database_connectivity()
    driver_name = settings.STORAGE_DRIVER
    try:
        driver = document_service.get_storage()
        driver_name = getattr(driver, "driver_name", driver_name)
        storage_ok, storage_detail = driver.check_health()
    except Exception:
        storage_ok, storage_detail = False, "Storage initialization failed"

    if not storage_ok and not settings.expose_error_details:
        storage_detail = "Storage unavailable"

    overall_ok = db_ok and storage_ok
    payload = {
        "status": "ready" if overall_ok else "degraded",
        "environment": settings.ENVIRONMENT,
        "checks": {
            "database": {"status": "ok" if db_ok else "unavailable", "detail": db_detail},
            "storage": {"status": "ok" if storage_ok else "unavailable", "driver": driver_name, "detail": storage_detail},
        },
    }
    if not overall_ok:
        return JSONResponse(status_code=503, content=payload)
    return payload
