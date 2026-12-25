"""Phase 8 Quotation Lifecycle, Expiry, Follow-up, Analytics, Public Sharing & Customer Response Service."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import math
import secrets
from typing import Any
import uuid
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.deps import OrgContext, parse_uuid
from app.core.rls import set_rls_context
from app.models.entities import (
    Quotation,
    QuotationCustomerResponse,
    QuotationShareLink,
    QuotationStatusHistory,
)
from app.repositories.base import write_audit_log
from app.repositories.document_repo import (
    InvoiceRepository,
    PublicQuotationShareRepository,
    QuotationRepository,
)
from app.repositories.org_repo import OrgRepository
from app.schemas.dto import (
    PublicQuotationResponseRequest,
    QuotationFollowUpRequest,
    QuotationShareLinkCreateRequest,
)
from app.services import document_service

ALLOWED_QUOTATION_TRANSITIONS: dict[str, set[str]] = {
    "Draft": {"Sent", "Accepted", "Cancelled"},
    "Sent": {"Accepted", "Rejected", "Expired", "Cancelled"},
    "Accepted": {"Cancelled"},  # Accepted -> Converted to Invoice is exclusively via convert_quotation_to_invoice
    "Rejected": set(),
    "Expired": set(),
    "Cancelled": set(),
    "Converted to Invoice": set(),
}

TERMINAL_QUOTATION_STATUSES = {"Rejected", "Expired", "Cancelled", "Converted to Invoice"}


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _today_date() -> date:
    return datetime.now(timezone.utc).date()


def _parse_iso_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(str(val).strip()[:10])
    except ValueError:
        return None


def compute_quotation_flags(quo: Quotation) -> dict[str, Any]:
    today = _today_date()
    today_iso = today.isoformat()
    valid_d = _parse_iso_date(quo.valid_until)
    days_until_expiry = (valid_d - today).days if valid_d is not None else None

    is_active = quo.status in ("Draft", "Sent")
    is_overdue = bool(quo.status == "Sent" and valid_d is not None and valid_d < today)
    is_expiring_soon = bool(is_active and days_until_expiry is not None and 0 <= days_until_expiry <= 7)

    follow_up_d = _parse_iso_date(quo.follow_up_date)
    is_follow_up_due = bool(
        is_active
        and (
            (follow_up_d is not None and quo.follow_up_date <= today_iso)
            or quo.customer_response_status == "ChangesRequested"
        )
    )

    return {
        "daysUntilExpiry": days_until_expiry,
        "isOverdue": is_overdue,
        "isExpiringSoon": is_expiring_soon,
        "isFollowUpDue": is_follow_up_due,
        "allowedNextStatuses": (
            []
            if quo.converted_invoice_id is not None
            else sorted(ALLOWED_QUOTATION_TRANSITIONS.get(quo.status, set()))
        ),
    }


def record_quotation_history(
    db: Session,
    *,
    organization_id: uuid.UUID,
    quotation_id: uuid.UUID,
    event_type: str,
    from_status: str | None = None,
    to_status: str | None = None,
    changed_by_type: str = "user",
    changed_by_user_id: uuid.UUID | None = None,
    actor_name: str | None = None,
    reason: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> QuotationStatusHistory:
    entry = QuotationStatusHistory(
        organization_id=organization_id,
        quotation_id=quotation_id,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        changed_by_type=changed_by_type,
        changed_by_user_id=changed_by_user_id,
        actor_name=actor_name,
        reason=reason,
        metadata_json=metadata or {},
    )
    db.add(entry)
    return entry


def apply_status_timestamp(quo: Quotation, status: str, now: datetime) -> None:
    if status == "Sent" and quo.sent_at is None:
        quo.sent_at = now
    elif status == "Accepted" and quo.accepted_at is None:
        quo.accepted_at = now
    elif status == "Rejected" and quo.rejected_at is None:
        quo.rejected_at = now
    elif status == "Expired" and quo.expired_at is None:
        quo.expired_at = now
    elif status == "Cancelled" and quo.cancelled_at is None:
        quo.cancelled_at = now
    elif status == "Converted to Invoice" and quo.converted_at is None:
        quo.converted_at = now


def transition_quotation_status(
    db: Session,
    ctx: OrgContext,
    quo_id: uuid.UUID,
    *,
    target_status: str,
    reason: str | None = None,
) -> dict[str, Any]:
    if target_status == "Cancelled" and ctx.role not in {"Owner", "Admin"}:
        raise HTTPException(
            status_code=403,
            detail=f"Role '{ctx.role}' lacks permission to cancel quotations.",
        )

    quo = QuotationRepository(db, ctx.organization_id).get_by_id_for_update(quo_id)
    if not quo:
        raise HTTPException(status_code=404, detail="Quotation not found.")

    if quo.converted_invoice_id is not None or quo.status == "Converted to Invoice":
        raise HTTPException(status_code=409, detail="Converted quotations cannot change status.")

    if quo.status == target_status:
        raise HTTPException(
            status_code=409,
            detail=f"Quotation is already in '{quo.status}' status.",
        )

    allowed = ALLOWED_QUOTATION_TRANSITIONS.get(quo.status, set())
    if target_status not in allowed:
        raise HTTPException(
            status_code=409,
            detail=f"Invalid status transition from '{quo.status}' to '{target_status}'.",
        )

    now = datetime.now(timezone.utc)
    from_status = quo.status
    quo.status = target_status
    apply_status_timestamp(quo, target_status, now)

    clean_reason = reason.strip() if isinstance(reason, str) and reason.strip() else None
    if target_status == "Cancelled" and clean_reason:
        quo.cancellation_reason = clean_reason

    record_quotation_history(
        db,
        organization_id=ctx.organization_id,
        quotation_id=quo.id,
        event_type="status_changed",
        from_status=from_status,
        to_status=target_status,
        changed_by_type="user",
        changed_by_user_id=ctx.user.id,
        actor_name=ctx.user.full_name,
        reason=clean_reason,
        metadata={"quotationNumber": quo.quotation_number},
    )

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="quotation.status_updated",
        entity_type="quotation",
        entity_id=quo.id,
        metadata={
            "quotationNumber": quo.quotation_number,
            "fromStatus": from_status,
            "status": target_status,
            "reason": clean_reason,
        },
    )
    db.commit()
    return {
        "id": str(quo.id),
        "quotationNumber": quo.quotation_number,
        "fromStatus": from_status,
        "status": quo.status,
        **compute_quotation_flags(quo),
    }


def update_quotation_follow_up(
    db: Session,
    ctx: OrgContext,
    quo_id: uuid.UUID,
    payload: QuotationFollowUpRequest,
) -> dict[str, Any]:
    quo = QuotationRepository(db, ctx.organization_id).get_by_id_for_update(quo_id)
    if not quo:
        raise HTTPException(status_code=404, detail="Quotation not found.")

    if quo.status in {"Cancelled", "Converted to Invoice"} or quo.converted_invoice_id is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Follow-ups cannot be updated for '{quo.status}' quotations.",
        )

    now = datetime.now(timezone.utc)

    if payload.clearFollowUp:
        quo.follow_up_date = None
        if payload.followUpNotes is not None:
            quo.follow_up_notes = payload.followUpNotes.strip() or None
    else:
        if payload.followUpDate is not None:
            clean_date = payload.followUpDate.strip()
            if clean_date:
                if _parse_iso_date(clean_date) is None:
                    raise HTTPException(status_code=400, detail="followUpDate must be YYYY-MM-DD.")
                quo.follow_up_date = clean_date[:10]
            else:
                quo.follow_up_date = None
        if payload.followUpNotes is not None:
            quo.follow_up_notes = payload.followUpNotes.strip() or None

    if payload.markFollowedUp:
        quo.last_follow_up_at = now
        quo.follow_up_count = int(quo.follow_up_count or 0) + 1

    event_type = "follow_up_logged" if payload.markFollowedUp else "follow_up_updated"
    record_quotation_history(
        db,
        organization_id=ctx.organization_id,
        quotation_id=quo.id,
        event_type=event_type,
        from_status=quo.status,
        to_status=quo.status,
        changed_by_type="user",
        changed_by_user_id=ctx.user.id,
        actor_name=ctx.user.full_name,
        reason=quo.follow_up_notes,
        metadata={
            "followUpDate": quo.follow_up_date,
            "markFollowedUp": payload.markFollowedUp,
            "clearFollowUp": payload.clearFollowUp,
            "followUpCount": quo.follow_up_count,
        },
    )

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action=f"quotation.{event_type}",
        entity_type="quotation",
        entity_id=quo.id,
        metadata={
            "quotationNumber": quo.quotation_number,
            "followUpDate": quo.follow_up_date,
            "followUpCount": quo.follow_up_count,
        },
    )
    db.commit()
    return {
        "id": str(quo.id),
        "followUpDate": quo.follow_up_date,
        "followUpNotes": quo.follow_up_notes,
        "lastFollowUpAt": quo.last_follow_up_at.isoformat() if quo.last_follow_up_at else None,
        "followUpCount": int(quo.follow_up_count or 0),
        **compute_quotation_flags(quo),
    }


def process_expired_quotations(db: Session, ctx: OrgContext) -> dict[str, Any]:
    """Explicitly transitions overdue Sent quotations past validUntil into Expired status."""
    now = datetime.now(timezone.utc)
    today_iso = now.date().isoformat()
    q_repo = QuotationRepository(db, ctx.organization_id)
    overdue = q_repo.find_overdue_sent_for_update(today_iso)

    expired_ids: list[str] = []
    expired_numbers: list[str] = []
    for quo in overdue:
        from_status = quo.status
        quo.status = "Expired"
        apply_status_timestamp(quo, "Expired", now)
        record_quotation_history(
            db,
            organization_id=ctx.organization_id,
            quotation_id=quo.id,
            event_type="status_changed",
            from_status=from_status,
            to_status="Expired",
            changed_by_type="system",
            changed_by_user_id=ctx.user.id,
            actor_name=ctx.user.full_name,
            reason=f"Marked Expired automatically (validUntil {quo.valid_until} passed).",
            metadata={"quotationNumber": quo.quotation_number, "validUntil": quo.valid_until},
        )
        write_audit_log(
            db,
            organization_id=ctx.organization_id,
            user_id=ctx.user.id,
            action="quotation.auto_expired",
            entity_type="quotation",
            entity_id=quo.id,
            metadata={"quotationNumber": quo.quotation_number, "validUntil": quo.valid_until},
        )
        expired_ids.append(str(quo.id))
        expired_numbers.append(quo.quotation_number)

    db.commit()
    return {
        "processedCount": len(expired_ids),
        "expiredIds": expired_ids,
        "expiredNumbers": expired_numbers,
        "asOfDate": today_iso,
    }


def get_quotation_history(db: Session, ctx: OrgContext, quo_id: uuid.UUID) -> dict[str, Any]:
    q_repo = QuotationRepository(db, ctx.organization_id)
    quo = q_repo.get_by_id(quo_id)
    if not quo:
        raise HTTPException(status_code=404, detail="Quotation not found.")

    history_rows = q_repo.list_status_history(quo.id)
    response_rows = q_repo.list_responses(quo.id)

    return {
        "quotationId": str(quo.id),
        "quotationNumber": quo.quotation_number,
        "status": quo.status,
        "history": [
            {
                "id": str(h.id),
                "eventType": h.event_type,
                "fromStatus": h.from_status,
                "toStatus": h.to_status,
                "changedByType": h.changed_by_type,
                "changedByUserId": str(h.changed_by_user_id) if h.changed_by_user_id else None,
                "actorName": h.actor_name or ("Customer" if h.changed_by_type == "customer_public" else "System"),
                "reason": h.reason,
                "metadata": h.metadata_json or {},
                "createdAt": h.created_at.isoformat(),
            }
            for h in history_rows
        ],
        "responses": [
            {
                "id": str(r.id),
                "responseType": r.response_type,
                "responderName": r.responder_name,
                "responderEmail": r.responder_email,
                "comment": r.comment,
                "respondedAt": r.responded_at.isoformat(),
            }
            for r in response_rows
        ],
    }


def get_quotation_analytics(db: Session, ctx: OrgContext) -> dict[str, Any]:
    rows = QuotationRepository(db, ctx.organization_id).list_all_for_org()
    today = _today_date()
    today_iso = today.isoformat()

    status_counts = {
        "Draft": 0,
        "Sent": 0,
        "Accepted": 0,
        "Rejected": 0,
        "Expired": 0,
        "Converted to Invoice": 0,
        "Cancelled": 0,
    }

    quoted_value = Decimal("0.00")
    converted_value = Decimal("0.00")
    total_pipeline_value = Decimal("0.00")
    expiring_soon_count = 0
    overdue_count = 0
    pending_followups_count = 0
    changes_requested_count = 0

    for q in rows:
        is_converted = q.status == "Converted to Invoice" or q.converted_invoice_id is not None
        effective_status = "Converted to Invoice" if is_converted else q.status
        if effective_status in status_counts:
            status_counts[effective_status] += 1
        else:
            status_counts[effective_status] = status_counts.get(effective_status, 0) + 1

        amt = Decimal(str(q.grand_total or 0))
        if effective_status != "Cancelled":
            total_pipeline_value += amt
        if effective_status not in ("Draft", "Cancelled"):
            quoted_value += amt
        if is_converted:
            converted_value += amt

        flags = compute_quotation_flags(q)
        if flags["isExpiringSoon"]:
            expiring_soon_count += 1
        if flags["isOverdue"]:
            overdue_count += 1
        if flags["isFollowUpDue"]:
            pending_followups_count += 1
        if q.customer_response_status == "ChangesRequested" and q.status == "Sent":
            changes_requested_count += 1

    accepted_pending = status_counts["Accepted"]
    converted_count = status_counts["Converted to Invoice"]
    accepted_total = accepted_pending + converted_count
    sent_count = status_counts["Sent"]
    rejected_count = status_counts["Rejected"]
    expired_count = status_counts["Expired"]

    # Denominator for acceptance & conversion rates: all issued/active/decided quotes (excluding Draft & Cancelled)
    issued_denominator = sent_count + accepted_total + rejected_count + expired_count

    acceptance_rate = round((accepted_total / issued_denominator) * 100, 2) if issued_denominator > 0 else 0.0
    conversion_rate = round((converted_count / issued_denominator) * 100, 2) if issued_denominator > 0 else 0.0
    accepted_to_converted_rate = round((converted_count / accepted_total) * 100, 2) if accepted_total > 0 else 0.0

    return {
        "totalQuotations": len(rows),
        "draftCount": status_counts["Draft"],
        "sentCount": sent_count,
        "acceptedCount": accepted_total,
        "acceptedPendingCount": accepted_pending,
        "rejectedCount": rejected_count,
        "expiredCount": expired_count,
        "convertedCount": converted_count,
        "cancelledCount": status_counts["Cancelled"],
        "issuedDenominator": issued_denominator,
        "acceptanceRate": acceptance_rate,
        "conversionRate": conversion_rate,
        "acceptedToConvertedRate": accepted_to_converted_rate,
        "quotedValue": round(float(quoted_value), 2),
        "convertedValue": round(float(converted_value), 2),
        "totalPipelineValue": round(float(total_pipeline_value), 2),
        "expiringSoonCount": expiring_soon_count,
        "overdueCount": overdue_count,
        "pendingFollowUpsCount": pending_followups_count,
        "changesRequestedCount": changes_requested_count,
        "statusCounts": status_counts,
        "asOfDate": today_iso,
        "definitions": {
            "issuedDenominator": "Sent + Accepted + Converted to Invoice + Rejected + Expired (excludes Draft and Cancelled)",
            "acceptanceRate": "(Accepted + Converted to Invoice) / issuedDenominator * 100",
            "conversionRate": "Converted to Invoice / issuedDenominator * 100",
            "quotedValue": "Sum of grandTotal for non-Draft, non-Cancelled quotations",
            "convertedValue": "Sum of grandTotal for quotations converted into invoices",
        },
    }


def _hash_share_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def _serialize_share_link(link: QuotationShareLink, now: datetime | None = None) -> dict[str, Any]:
    ref_now = now or datetime.now(timezone.utc)
    exp = _as_utc(link.expires_at)
    is_revoked = link.revoked_at is not None
    is_expired = bool(exp is not None and exp <= ref_now)
    return {
        "id": str(link.id),
        "quotationId": str(link.quotation_id),
        "tokenPreview": link.token_preview,
        "expiresAt": exp.isoformat() if exp else None,
        "revokedAt": link.revoked_at.isoformat() if link.revoked_at else None,
        "allowPdfDownload": bool(link.allow_pdf_download),
        "accessCount": int(link.access_count or 0),
        "lastAccessedAt": link.last_accessed_at.isoformat() if link.last_accessed_at else None,
        "isRevoked": is_revoked,
        "isExpired": is_expired,
        "isActive": not is_revoked and not is_expired,
        "createdAt": link.created_at.isoformat(),
    }


def create_quotation_share_link(
    db: Session,
    ctx: OrgContext,
    quo_id: uuid.UUID,
    payload: QuotationShareLinkCreateRequest,
) -> dict[str, Any]:
    quo = QuotationRepository(db, ctx.organization_id).get_by_id_for_update(quo_id)
    if not quo:
        raise HTTPException(status_code=404, detail="Quotation not found.")

    if quo.status == "Draft":
        raise HTTPException(
            status_code=409,
            detail="Issue the quotation to Sent before creating a customer share link.",
        )
    if quo.status in {"Cancelled", "Rejected", "Expired"}:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot create a customer share link for a '{quo.status}' quotation.",
        )

    now = datetime.now(timezone.utc)
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_share_token(raw_token)
    token_preview = f"{raw_token[:6]}...{raw_token[-4:]}"
    expires_at = now + timedelta(days=int(payload.expiresInDays or 14))

    link = QuotationShareLink(
        organization_id=ctx.organization_id,
        quotation_id=quo.id,
        token_hash=token_hash,
        token_preview=token_preview,
        expires_at=expires_at,
        allow_pdf_download=bool(payload.allowPdfDownload),
        created_by=ctx.user.id,
    )
    db.add(link)
    db.flush()

    record_quotation_history(
        db,
        organization_id=ctx.organization_id,
        quotation_id=quo.id,
        event_type="share_link_created",
        from_status=quo.status,
        to_status=quo.status,
        changed_by_type="user",
        changed_by_user_id=ctx.user.id,
        actor_name=ctx.user.full_name,
        reason=f"Created customer share link ({token_preview}), expires {expires_at.date().isoformat()}",
        metadata={"shareLinkId": str(link.id), "tokenPreview": token_preview, "expiresAt": expires_at.isoformat()},
    )
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="quotation.share_link_created",
        entity_type="quotation",
        entity_id=quo.id,
        metadata={"shareLinkId": str(link.id), "tokenPreview": token_preview},
    )
    db.commit()

    serialized = _serialize_share_link(link, now)
    serialized["shareToken"] = raw_token
    serialized["sharePath"] = f"/share/quotations/{raw_token}"
    return serialized


def list_quotation_share_links(db: Session, ctx: OrgContext, quo_id: uuid.UUID) -> dict[str, Any]:
    q_repo = QuotationRepository(db, ctx.organization_id)
    quo = q_repo.get_by_id(quo_id)
    if not quo:
        raise HTTPException(status_code=404, detail="Quotation not found.")

    now = datetime.now(timezone.utc)
    links = q_repo.list_share_links(quo.id)
    return {"items": [_serialize_share_link(l, now) for l in links]}


def revoke_quotation_share_link(
    db: Session,
    ctx: OrgContext,
    quo_id: uuid.UUID,
    link_id: uuid.UUID,
) -> dict[str, Any]:
    q_repo = QuotationRepository(db, ctx.organization_id)
    quo = q_repo.get_by_id(quo_id)
    if not quo:
        raise HTTPException(status_code=404, detail="Quotation not found.")

    link = q_repo.get_share_link_by_id(quo.id, link_id)
    if not link:
        raise HTTPException(status_code=404, detail="Share link not found.")
    if link.revoked_at is not None:
        raise HTTPException(status_code=409, detail="Share link is already revoked.")

    now = datetime.now(timezone.utc)
    link.revoked_at = now
    link.revoked_by = ctx.user.id

    record_quotation_history(
        db,
        organization_id=ctx.organization_id,
        quotation_id=quo.id,
        event_type="share_link_revoked",
        from_status=quo.status,
        to_status=quo.status,
        changed_by_type="user",
        changed_by_user_id=ctx.user.id,
        actor_name=ctx.user.full_name,
        reason=f"Revoked customer share link ({link.token_preview})",
        metadata={"shareLinkId": str(link.id), "tokenPreview": link.token_preview},
    )
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="quotation.share_link_revoked",
        entity_type="quotation",
        entity_id=quo.id,
        metadata={"shareLinkId": str(link.id), "tokenPreview": link.token_preview},
    )
    db.commit()
    return _serialize_share_link(link, now)


def _validate_public_share_link(
    db: Session,
    raw_token: str,
) -> tuple[QuotationShareLink, Quotation, PublicQuotationShareRepository]:
    if not raw_token or len(raw_token.strip()) < 16:
        raise HTTPException(status_code=404, detail="Share link not found or invalid.")

    token_hash = _hash_share_token(raw_token)
    # Stage 1: bind ONLY public_token_hash (NO org_id) so RLS restricts lookup to the single matching share link
    set_rls_context(db, mode="public_quotation", public_token_hash=token_hash)

    repo = PublicQuotationShareRepository(db)
    link = repo.get_by_token_hash_for_update(token_hash)
    if not link:
        raise HTTPException(status_code=404, detail="Share link not found or invalid.")

    now = datetime.now(timezone.utc)
    if link.revoked_at is not None:
        raise HTTPException(status_code=410, detail="This share link has been revoked.")
    exp = _as_utc(link.expires_at)
    if exp is not None and exp <= now:
        raise HTTPException(status_code=410, detail="This share link has expired.")

    # Stage 2: ONLY after the share link is validated, bind the single resolved organization_id
    set_rls_context(
        db,
        org_id=link.organization_id,
        mode="public_quotation",
        public_token_hash=token_hash,
    )

    quo = QuotationRepository(db, link.organization_id).get_by_id_for_update(link.quotation_id)
    if not quo:
        raise HTTPException(status_code=404, detail="Quotation not found.")

    return link, quo, repo


def get_public_quotation(db: Session, raw_token: str) -> dict[str, Any]:
    link, quo, repo = _validate_public_share_link(db, raw_token)
    now = datetime.now(timezone.utc)
    today_iso = now.date().isoformat()

    link.access_count = int(link.access_count or 0) + 1
    link.last_accessed_at = now
    db.commit()

    snapshot = quo.snapshot_json or {}
    biz = snapshot.get("business") or {}
    cust = snapshot.get("customer") or {}
    meta = snapshot.get("meta") or {}

    is_quotation_expired = bool(
        quo.status == "Expired"
        or (quo.status in ("Draft", "Sent") and quo.valid_until and quo.valid_until < today_iso)
    )

    existing_for_link = repo.get_response_for_link(link.id)
    latest_response = existing_for_link or repo.get_latest_response_for_quotation(quo.id)

    can_respond = (
        quo.status == "Sent"
        and not is_quotation_expired
        and existing_for_link is None
    )

    sanitized_items = [
        {
            "name": it.get("name") or "",
            "code": it.get("code") or "",
            "hsnSac": it.get("hsnSac") or "",
            "unit": it.get("unit") or "Nos",
            "quantity": float(it.get("quantity") or 0),
            "unitPrice": float(it.get("unitPrice") or 0),
            "discountPercent": float(it.get("discountPercent") or 0),
            "taxableValue": float(it.get("taxableValue") or 0),
            "gstRate": float(it.get("gstRate") or 0),
            "totalTax": float(it.get("totalTax") or 0),
            "lineTotal": float(it.get("lineTotal") or 0),
        }
        for it in (snapshot.get("items") or [])
    ]

    return {
        "quotationNumber": quo.quotation_number,
        "status": quo.status,
        "isGst": bool(quo.is_gst),
        "issueDate": quo.issue_date,
        "validUntil": quo.valid_until,
        "placeOfSupply": quo.place_of_supply,
        "subtotal": float(quo.subtotal),
        "discountTotal": float(quo.discount_total),
        "taxableTotal": float(quo.taxable_total),
        "cgstTotal": float(quo.cgst_total),
        "sgstTotal": float(quo.sgst_total),
        "igstTotal": float(quo.igst_total),
        "taxTotal": float(quo.tax_total),
        "roundOff": float(quo.round_off),
        "grandTotal": float(quo.grand_total),
        "amountInWords": quo.amount_in_words or "",
        "paymentTerms": meta.get("paymentTerms") or "",
        "termsAndConditions": meta.get("termsAndConditions") or "",
        "business": {
            "businessName": biz.get("businessName") or "",
            "legalName": biz.get("legalName") or "",
            "tradeName": biz.get("tradeName") or "",
            "gstin": biz.get("gstin") or "",
            "address": biz.get("address") or "",
            "city": biz.get("city") or "",
            "state": biz.get("state") or "",
            "pincode": biz.get("pincode") or "",
            "phone": biz.get("phone") or "",
            "email": biz.get("email") or "",
            "website": biz.get("website") or "",
        },
        "customer": {
            "customerName": cust.get("customerName") or "",
            "gstin": cust.get("gstin") or "",
            "state": cust.get("state") or "",
            "billingAddress": cust.get("billingAddress") or "",
        },
        "items": sanitized_items,
        "allowPdfDownload": bool(link.allow_pdf_download),
        "isQuotationExpired": is_quotation_expired,
        "canRespond": can_respond,
        "alreadyRespondedOnLink": existing_for_link is not None,
        "customerResponseStatus": quo.customer_response_status,
        "expiresAt": _as_utc(link.expires_at).isoformat() if link.expires_at else None,
        "latestResponse": (
            {
                "responseType": latest_response.response_type,
                "responderName": latest_response.responder_name,
                "comment": latest_response.comment,
                "respondedAt": latest_response.responded_at.isoformat(),
            }
            if latest_response
            else None
        ),
    }


async def download_public_quotation_pdf(db: Session, raw_token: str) -> tuple[bytes, str]:
    link, quo, _ = _validate_public_share_link(db, raw_token)
    if not link.allow_pdf_download:
        raise HTTPException(status_code=403, detail="PDF download is disabled for this share link.")
    return await document_service.download_document_bytes_for_org(
        db,
        quo.organization_id,
        quo.id,
        kind_hint="quotation",
        actor_user_id=None,
    )


def _mask_ip(ip_addr: str | None) -> str:
    if not ip_addr:
        return ""
    clean = ip_addr.strip()
    if "." in clean:
        parts = clean.split(".")
        if len(parts) == 4:
            return f"{parts[0]}.{parts[1]}.x.x"
    if ":" in clean:
        parts = clean.split(":")
        return ":".join(parts[:3]) + "::"
    return "masked"


def respond_to_public_quotation(
    db: Session,
    raw_token: str,
    payload: PublicQuotationResponseRequest,
    *,
    client_ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    link, quo, repo = _validate_public_share_link(db, raw_token)
    now = datetime.now(timezone.utc)
    today_iso = now.date().isoformat()

    if quo.status in {"Accepted", "Rejected", "Cancelled", "Converted to Invoice"} or quo.converted_invoice_id is not None:
        raise HTTPException(
            status_code=409,
            detail=f"This quotation is already '{quo.status}' and can no longer accept responses.",
        )

    if quo.status == "Expired" or (quo.valid_until and quo.valid_until < today_iso):
        raise HTTPException(
            status_code=409,
            detail="This quotation has expired past its Valid Until date and can no longer accept responses.",
        )

    if quo.status != "Sent":
        raise HTTPException(
            status_code=409,
            detail="Only Sent quotations can receive customer responses.",
        )

    existing_for_link = repo.get_response_for_link(link.id)
    if existing_for_link is not None:
        raise HTTPException(
            status_code=409,
            detail="A response has already been submitted using this share link.",
        )

    clean_name = payload.responderName.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Responder name is required.")
    clean_email = payload.responderEmail.strip() if payload.responderEmail else None
    clean_comment = payload.comment.strip() if payload.comment else None

    if payload.responseType == "ChangesRequested" and not clean_comment:
        raise HTTPException(
            status_code=400,
            detail="Please provide a note describing the requested changes.",
        )

    resp = QuotationCustomerResponse(
        organization_id=quo.organization_id,
        quotation_id=quo.id,
        share_link_id=link.id,
        response_type=payload.responseType,
        responder_name=clean_name,
        responder_email=clean_email,
        comment=clean_comment,
        request_metadata_json={
            "maskedIp": _mask_ip(client_ip),
            "userAgent": (user_agent or "")[:200],
            "shareLinkId": str(link.id),
        },
        responded_at=now,
    )
    db.add(resp)

    quo.customer_response_status = payload.responseType
    quo.last_customer_response_at = now

    from_status = quo.status
    if payload.responseType == "Accepted":
        quo.status = "Accepted"
        apply_status_timestamp(quo, "Accepted", now)
        history_event = "customer_response"
        to_status = "Accepted"
    elif payload.responseType == "Rejected":
        quo.status = "Rejected"
        apply_status_timestamp(quo, "Rejected", now)
        history_event = "customer_response"
        to_status = "Rejected"
    else:
        history_event = "customer_changes_requested"
        to_status = quo.status

    record_quotation_history(
        db,
        organization_id=quo.organization_id,
        quotation_id=quo.id,
        event_type=history_event,
        from_status=from_status,
        to_status=to_status,
        changed_by_type="customer_public",
        changed_by_user_id=None,
        actor_name=clean_name,
        reason=clean_comment or f"Customer submitted '{payload.responseType}' via share link",
        metadata={
            "responseType": payload.responseType,
            "responderName": clean_name,
            "responderEmail": clean_email,
            "shareLinkId": str(link.id),
        },
    )

    write_audit_log(
        db,
        organization_id=quo.organization_id,
        user_id=None,
        action=f"quotation.customer_{payload.responseType.lower()}",
        entity_type="quotation",
        entity_id=quo.id,
        metadata={
            "quotationNumber": quo.quotation_number,
            "responseType": payload.responseType,
            "responderName": clean_name,
            "shareLinkId": str(link.id),
        },
    )
    db.commit()

    return {
        "quotationNumber": quo.quotation_number,
        "status": quo.status,
        "customerResponseStatus": quo.customer_response_status,
        "response": {
            "id": str(resp.id),
            "responseType": resp.response_type,
            "responderName": resp.responder_name,
            "responderEmail": resp.responder_email,
            "comment": resp.comment,
            "respondedAt": resp.responded_at.isoformat(),
        },
    }
