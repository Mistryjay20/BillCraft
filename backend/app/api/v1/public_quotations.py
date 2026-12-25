"""Public token-gated quotation view, PDF download, and customer response endpoints."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.schemas.dto import PublicQuotationResponseRequest
from app.services import quotation_lifecycle_service

router = APIRouter(prefix="/public/quotations", tags=["public-quotations"])


@router.get("/{token}")
@limiter.limit(settings.RATE_LIMIT_PUBLIC)
def get_public_quotation(
    request: Request,
    token: str,
    db: Session = Depends(get_db),
):
    return quotation_lifecycle_service.get_public_quotation(db, token)


@router.get("/{token}/pdf")
@limiter.limit(settings.RATE_LIMIT_PUBLIC)
async def download_public_quotation_pdf(
    request: Request,
    token: str,
    db: Session = Depends(get_db),
):
    data, file_name = await quotation_lifecycle_service.download_public_quotation_pdf(db, token)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/{token}/respond")
@limiter.limit(settings.RATE_LIMIT_PUBLIC)
def respond_to_public_quotation(
    token: str,
    payload: PublicQuotationResponseRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return quotation_lifecycle_service.respond_to_public_quotation(
        db,
        token,
        payload,
        client_ip=client_ip,
        user_agent=user_agent,
    )
