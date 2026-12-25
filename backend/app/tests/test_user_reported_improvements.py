"""Focused isolated tests for invitation, logo, template-category, and quotation-body changes."""

import asyncio
import base64
import hashlib
import struct
import zlib
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from app.api.v1 import files
from app.schemas.dto import MemberInviteRequest
from app.services import org_service, template_service


class FakeDb:
    def __init__(self):
        self.added = []
        self.commits = 0
        self.rollbacks = 0

    def add(self, value):
        self.added.append(value)

    def flush(self):
        pass

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def _valid_png():
    def chunk(kind, data):
        payload = kind + data
        return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)

    raw = b"\x00\x00\xff\x00\x00"
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _valid_jpeg():
    # Minimal marker sequence with a one-by-one baseline frame and scan terminator.
    return (
        b"\xff\xd8"
        + b"\xff\xe0\x00\x04\x00\x00"
        + b"\xff\xc0\x00\x0b\x08\x00\x01\x00\x01\x03\x01\x11\x00"
        + b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\x00\xff\xd9"
    )


def _valid_webp():
    chunk = b"VP8X" + (10).to_bytes(4, "little") + bytes(10)
    payload = b"WEBP" + chunk
    return b"RIFF" + len(payload).to_bytes(4, "little") + payload


def test_unknown_email_creates_hashed_pending_invitation_without_account(monkeypatch):
    org_id, actor_id = uuid4(), uuid4()
    actor = SimpleNamespace(id=actor_id, email="admin@example.test", full_name="Admin")
    repo = SimpleNamespace(
        get_user_by_email=lambda _email: None,
        get_active_invitation=lambda *_args: None,
    )
    monkeypatch.setattr(org_service, "OrgRepository", lambda _db: repo)
    monkeypatch.setattr(org_service, "_lock_org_and_authorize_member_manager", lambda *_args: "Admin")
    monkeypatch.setattr(org_service, "rls_context_scope", lambda *_args, **_kwargs: nullcontext())
    monkeypatch.setattr(org_service, "write_audit_log", lambda *_args, **_kwargs: None)
    db = FakeDb()

    result = org_service.invite_member(db, org_id, actor, MemberInviteRequest(email="new@example.test", role="Staff"))

    stored = db.added[0]
    assert result["status"] == "pending"
    assert result["email"] == "new@example.test"
    assert stored.email == "new@example.test"
    assert stored.token_hash == hashlib.sha256(result["invitationToken"].encode()).hexdigest()
    assert result["invitationToken"] != stored.token_hash
    assert stored.expires_at > datetime.now(timezone.utc)
    assert db.commits == 1
    assert not hasattr(stored, "password")


def test_existing_user_is_added_without_changing_password(monkeypatch):
    org_id, actor_id, member_id = uuid4(), uuid4(), uuid4()
    target = SimpleNamespace(id=member_id, email="registered@example.test", full_name="Registered", password_hash="existing-hash", is_active=True)
    repo = SimpleNamespace(
        get_user_by_email=lambda _email: target,
        get_membership=lambda *_args: None,
        get_active_invitation=lambda *_args: None,
    )
    monkeypatch.setattr(org_service, "OrgRepository", lambda _db: repo)
    monkeypatch.setattr(org_service, "_lock_org_and_authorize_member_manager", lambda *_args: "Admin")
    monkeypatch.setattr(org_service, "rls_context_scope", lambda *_args, **_kwargs: nullcontext())
    monkeypatch.setattr(org_service, "write_audit_log", lambda *_args, **_kwargs: None)
    db = FakeDb()

    result = org_service.invite_member(
        db, org_id, SimpleNamespace(id=actor_id), MemberInviteRequest(email=target.email, role="Staff")
    )

    assert result["status"] == "added"
    assert result["userId"] == str(member_id)
    assert target.password_hash == "existing-hash"
    assert not any(hasattr(row, "password_hash") for row in db.added)


def test_duplicate_member_and_duplicate_pending_invitation_are_rejected(monkeypatch):
    org_id, actor_id, member_id = uuid4(), uuid4(), uuid4()
    target = SimpleNamespace(id=member_id, email="member@example.test", full_name="Member", is_active=True)
    repo = SimpleNamespace(get_user_by_email=lambda _email: target, get_membership=lambda *_args: object())
    monkeypatch.setattr(org_service, "OrgRepository", lambda _db: repo)
    monkeypatch.setattr(org_service, "_lock_org_and_authorize_member_manager", lambda *_args: "Admin")
    monkeypatch.setattr(org_service, "rls_context_scope", lambda *_args, **_kwargs: nullcontext())
    with pytest.raises(HTTPException) as exc:
        org_service.invite_member(FakeDb(), org_id, SimpleNamespace(id=actor_id), MemberInviteRequest(email=target.email))
    assert exc.value.status_code == 409

    repo = SimpleNamespace(get_user_by_email=lambda _email: None, get_active_invitation=lambda *_args: object())
    monkeypatch.setattr(org_service, "OrgRepository", lambda _db: repo)
    with pytest.raises(HTTPException) as exc:
        org_service.invite_member(FakeDb(), org_id, SimpleNamespace(id=actor_id), MemberInviteRequest(email="new@example.test"))
    assert exc.value.status_code == 409


def test_admin_cannot_create_owner_invitation(monkeypatch):
    monkeypatch.setattr(org_service, "_lock_org_and_authorize_member_manager", lambda *_args: "Admin")
    with pytest.raises(HTTPException) as exc:
        org_service.invite_member(FakeDb(), uuid4(), SimpleNamespace(id=uuid4()), MemberInviteRequest(email="new@example.test", role="Owner"))
    assert exc.value.status_code == 403


def test_acceptance_requires_matching_email_and_consumes_one_time_invite(monkeypatch):
    org_id, invitation_id, actor_id, inviter_id = uuid4(), uuid4(), uuid4(), uuid4()
    token = f"{org_id}.{invitation_id}.high-entropy-example-token-1234567890"
    invitation = SimpleNamespace(
        organization_id=org_id, id=invitation_id, token_hash=hashlib.sha256(token.encode()).hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=1), revoked_at=None, accepted_at=None,
        email="new@example.test", role="Staff", created_by=inviter_id, accepted_by=None,
    )
    repo = SimpleNamespace(
        lock_organization=lambda _org: object(),
        get_invitation_for_acceptance=lambda _org, _id, token_hash: invitation if token_hash == invitation.token_hash else None,
        get_active_member_role=lambda *_args: "Admin",
        get_membership=lambda *_args: None,
    )
    monkeypatch.setattr(org_service, "OrgRepository", lambda _db: repo)
    monkeypatch.setattr(org_service, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(org_service, "rls_context_scope", lambda *_args, **_kwargs: nullcontext())
    monkeypatch.setattr(org_service, "write_audit_log", lambda *_args, **_kwargs: None)
    db = FakeDb()
    result = org_service.accept_invitation(
        db, SimpleNamespace(id=actor_id, email="new@example.test", is_active=True),
        org_service.InvitationAcceptRequest(token=token),
    )
    assert result["status"] == "accepted"
    assert invitation.accepted_by == actor_id
    assert invitation.accepted_at is not None
    assert db.commits == 1


def test_acceptance_rejects_wrong_email_and_expired_invitation(monkeypatch):
    org_id, invitation_id, actor_id = uuid4(), uuid4(), uuid4()
    token = f"{org_id}.{invitation_id}.high-entropy-example-token-1234567890"
    invite = SimpleNamespace(
        expires_at=datetime.now(timezone.utc) + timedelta(days=1), revoked_at=None, accepted_at=None,
        email="intended@example.test", role="Staff", created_by=uuid4(),
    )
    repo = SimpleNamespace(
        lock_organization=lambda _org: object(),
        get_invitation_for_acceptance=lambda *_args: invite,
    )
    monkeypatch.setattr(org_service, "OrgRepository", lambda _db: repo)
    monkeypatch.setattr(org_service, "set_rls_context", lambda *_args, **_kwargs: None)
    with pytest.raises(HTTPException) as exc:
        org_service.accept_invitation(FakeDb(), SimpleNamespace(id=actor_id, email="other@example.test", is_active=True), org_service.InvitationAcceptRequest(token=token))
    assert exc.value.status_code == 403

    invite.email = "other@example.test"
    invite.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    with pytest.raises(HTTPException) as exc:
        org_service.accept_invitation(FakeDb(), SimpleNamespace(id=actor_id, email="other@example.test", is_active=True), org_service.InvitationAcceptRequest(token=token))
    assert exc.value.status_code == 410


class FakeLogoUpload:
    def __init__(self, filename, content_type, body):
        self.filename = filename
        self.content_type = content_type
        self.body = body
        self.sent = False

    async def read(self, _size):
        if self.sent:
            return b""
        self.sent = True
        return self.body


def test_logo_upload_accepts_verified_png_and_rejects_bad_mime_or_content(monkeypatch):
    monkeypatch.setattr(files, "_persist_org_file", lambda **kwargs: {"sizeBytes": len(kwargs["data"]), "purpose": kwargs["purpose"]})
    upload = FakeLogoUpload("brand.png", "image/png", _valid_png())
    result = asyncio.run(files.upload_form_file(upload, purpose="organization_logo", ctx=SimpleNamespace(organization_id=uuid4(), user=SimpleNamespace(id=uuid4())), db=object()))
    assert result["purpose"] == "organization_logo"

    for name, mime, content in [
        ("brand.jpg", "image/jpeg", _valid_jpeg()),
        ("brand.webp", "image/webp", _valid_webp()),
    ]:
        accepted = asyncio.run(files.upload_form_file(
            FakeLogoUpload(name, mime, content), purpose="organization_logo",
            ctx=SimpleNamespace(organization_id=uuid4(), user=SimpleNamespace(id=uuid4())), db=object(),
        ))
        assert accepted["purpose"] == "organization_logo"

    with pytest.raises(HTTPException) as exc:
        asyncio.run(files.upload_form_file(FakeLogoUpload("brand.svg", "image/svg+xml", b"<svg/>"), purpose="organization_logo", ctx=object(), db=object()))
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException) as exc:
        asyncio.run(files.upload_form_file(FakeLogoUpload("brand.png", "image/png", b"not a png"), purpose="organization_logo", ctx=object(), db=object()))
    assert exc.value.status_code == 400


def test_logo_upload_rejects_file_over_20_mib():
    oversize = b"x" * (files.MAX_ORGANIZATION_LOGO_BYTES + 1)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(files.upload_form_file(FakeLogoUpload("brand.png", "image/png", oversize), purpose="organization_logo", ctx=object(), db=object()))
    assert exc.value.status_code == 413


def test_template_categories_are_inferred_for_legacy_types_and_filter_server_side(monkeypatch):
    assert template_service.document_category("quotation") == "quotation"
    assert template_service.document_category("payment_receipt") == "payment_receipt"
    assert template_service.document_category("older_custom_doc") == "other"
    now = datetime.now(timezone.utc)
    templates = [
        SimpleNamespace(id=uuid4(), organization_id=uuid4(), name="Q", description="", document_type="quotation", paper_size="A4", current_version=1, is_archived=False, created_at=now, updated_at=now),
        SimpleNamespace(id=uuid4(), organization_id=uuid4(), name="I", description="", document_type="gst_invoice", paper_size="A4", current_version=1, is_archived=False, created_at=now, updated_at=now),
    ]

    class Repo:
        def __init__(self, *_args): pass
        def list_templates(self, **_kwargs): return templates
        def get_version(self, *_args): return None

    monkeypatch.setattr(template_service, "TemplateRepository", Repo)
    result = template_service.list_templates(object(), SimpleNamespace(organization_id=uuid4()), category="quotation")
    assert [item["category"] for item in result["items"]] == ["quotation"]
    with pytest.raises(HTTPException) as exc:
        template_service.list_templates(object(), SimpleNamespace(organization_id=uuid4()), category="quotation", document_type="gst_invoice")
    assert exc.value.status_code == 400


def test_quotation_snapshot_persists_freeform_content_and_pdf_markup_is_safe():
    from app.document_engine.html_renderer import _render_quotation_body_content, render_document_html
    from app.services.billing_service import _build_snapshot

    snapshot = _build_snapshot(
        biz=SimpleNamespace(
            business_name="Sample Co", legal_name="Sample Co", trade_name="Sample Co", business_type="LLC",
            gstin="", pan="", phone="", email="", website="", address="", city="", state="Gujarat",
            state_code="24", pincode="", logo_url="", upi_id="", bank_details="", default_terms="",
            authorized_signatory_name="", authorized_signatory_designation="", signature_url="",
        ),
        settings_row=None,
        cust=SimpleNamespace(id="customer-1", business_name="Customer", customer_name="Contact", phone="", email="", gstin="", billing_address="", shipping_address="", state="Gujarat", pincode=""),
        issue_date="2026-12-17", due_or_valid_date="2026-12-31", place_of_supply="Gujarat", is_gst=False,
        calc={"items": [], "subtotal": 0, "totalDiscount": 0, "taxableTotal": 0, "cgstTotal": 0, "sgstTotal": 0, "igstTotal": 0, "totalTax": 0, "roundOff": 0, "grandTotal": 0, "amountInWords": "Zero Only", "taxBreakdowns": []},
        resolved_custom={}, notes="", template_version_num=1, is_quotation=True,
        body_content="# Scope\nBuild the service\n- Setup\n- Support <script>alert(1)</script>",
    )
    assert snapshot["meta"]["bodyContent"].startswith("# Scope")
    html = _render_quotation_body_content(snapshot["meta"]["bodyContent"])
    assert "<h3" in html and "<ul" in html and "<li>Setup</li>" in html
    assert "&lt;script&gt;" in html and "<script>" not in html
    rendered = render_document_html(
        document_number="QUO-1",
        paper_config={"size": "A4"},
        document_elements=[{
            "id": "quote-body", "type": "paragraph", "bindingKey": "quotation_body_content",
            "content": "{{quotation_body_content}}", "x": 10, "y": 15, "width": 150, "height": 100,
        }],
        snapshot=snapshot,
    )
    assert "<h3" in rendered and "<li>Support &lt;script&gt;" in rendered


def test_freeform_only_quotation_tax_calculation_is_zero_and_valid():
    from app.services.tax_service import calculate_document_taxes

    totals = calculate_document_taxes(
        is_gst=False, business_state="Gujarat", place_of_supply="Gujarat", items=[],
        document_discount=0, round_off_enabled=True,
    )
    assert totals["items"] == []
    assert totals["grandTotal"] == 0

