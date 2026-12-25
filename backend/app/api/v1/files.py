"""Authenticated, organization-scoped form attachment & signature upload/retrieval endpoints."""

import base64
import re
import struct
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import OrgContext, parse_uuid, require_org_role
from app.models.entities import DocumentFile
from app.repositories.base import write_audit_log
from app.repositories.document_repo import DocumentFileRepository
from app.services import document_service

router = APIRouter(prefix="/files", tags=["files"])

MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_SIGNATURE_BYTES = 2 * 1024 * 1024   # 2 MB
MAX_ORGANIZATION_LOGO_BYTES = settings.MAX_ORGANIZATION_LOGO_BYTES
MAX_SIGNATURE_DATA_URL_CHARS = len("data:image/jpeg;base64,") + 4 * ((MAX_SIGNATURE_BYTES + 2) // 3)

ALLOWED_FORM_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".csv", ".txt"}
ALLOWED_FORM_MIMES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "application/pdf",
    "text/csv",
    "application/csv",
    "text/plain",
}
ALLOWED_SIGNATURE_MIMES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
DATA_URI_IMG_RE = re.compile(r"^data:(image/(?:png|jpeg|jpg|webp));base64,([A-Za-z0-9+/=\s]+)$", re.IGNORECASE)


class SignatureUploadRequest(BaseModel):
    dataUrl: str = Field(max_length=MAX_SIGNATURE_DATA_URL_CHARS)
    fileName: str | None = "signature.png"


def _sanitize_filename(raw_name: str | None, fallback: str = "attachment.bin") -> str:
    base = Path(raw_name or fallback).name
    cleaned = re.sub(r"[^a-zA-Z0-9._-]", "_", base).strip("._")
    if not cleaned:
        cleaned = fallback
    return cleaned[:120]


def _verify_magic_bytes(mime_type: str, data: bytes) -> bool:
    if mime_type == "image/png":
        return (
            len(data) >= 45
            and data.startswith(b"\x89PNG\r\n\x1a\n")
            and data[8:12] == b"\x00\x00\x00\r"
            and data[12:16] == b"IHDR"
            and struct.unpack(">II", data[16:24])[0] > 0
            and struct.unpack(">II", data[16:24])[1] > 0
            and data.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82")
        )
    if mime_type in ("image/jpeg", "image/jpg"):
        if not (len(data) >= 16 and data.startswith(b"\xff\xd8\xff") and b"\xff\xd9" in data[2:]):
            return False
        # Require a frame header with non-zero dimensions, not just a claimed MIME type.
        pos = 2
        while pos + 4 < len(data):
            if data[pos] != 0xFF:
                pos += 1
                continue
            while pos < len(data) and data[pos] == 0xFF:
                pos += 1
            if pos >= len(data):
                break
            marker = data[pos]
            pos += 1
            if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
                continue
            if pos + 2 > len(data):
                break
            segment_len = int.from_bytes(data[pos:pos + 2], "big")
            if segment_len < 2 or pos + segment_len > len(data):
                break
            if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
                if segment_len < 8:
                    return False
                height = int.from_bytes(data[pos + 3:pos + 5], "big")
                width = int.from_bytes(data[pos + 5:pos + 7], "big")
                return width > 0 and height > 0
            pos += segment_len
        return False
    if mime_type == "image/webp":
        return (
            len(data) >= 30
            and data[:4] == b"RIFF"
            and int.from_bytes(data[4:8], "little") == len(data) - 8
            and data[8:12] == b"WEBP"
            and data[12:16] in {b"VP8 ", b"VP8L", b"VP8X"}
        )
    if mime_type == "application/pdf":
        return data.startswith(b"%PDF-")
    if mime_type in ("text/plain", "text/csv", "application/csv"):
        # Reject null bytes / obvious binary executables or HTML scripts
        if b"\x00" in data[:4096]:
            return False
        sample = data[:4096].decode("utf-8", errors="ignore").lower()
        if "<script" in sample or "<html" in sample:
            return False
        return True
    return False


def _persist_org_file(
    *,
    db: Session,
    ctx: OrgContext,
    data: bytes,
    file_name: str,
    mime_type: str,
    purpose: str,
) -> dict:
    file_id = uuid.uuid4()
    safe_name = _sanitize_filename(file_name, "signature.png" if purpose == "signature" else "upload.bin")
    key = f"attachments/{ctx.organization_id}/{file_id}/{safe_name}"
    storage = document_service.get_storage()
    stored_key = storage.save_bytes(key, data, mime_type)

    rec = DocumentFile(
        id=file_id,
        organization_id=ctx.organization_id,
        document_kind=purpose,
        document_id=file_id,
        document_number=purpose.upper()[:64],
        storage_driver=storage.driver_name,
        storage_key=stored_key,
        file_name=safe_name,
        mime_type=mime_type,
        size_bytes=len(data),
        created_by=ctx.user.id,
    )
    db.add(rec)
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action=f"file.{purpose}_uploaded",
        entity_type="document_file",
        entity_id=file_id,
        metadata={"fileName": safe_name, "mimeType": mime_type, "sizeBytes": len(data)},
    )
    db.commit()

    return {
        "fileId": str(file_id),
        "fileName": safe_name,
        "mimeType": mime_type,
        "sizeBytes": len(data),
        "purpose": purpose,
        "url": f"/api/v1/files/{file_id}",
    }


@router.post("/upload", status_code=201)
async def upload_form_file(
    file: UploadFile = File(...),
    purpose: str = Query(default="form_upload"),
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    normalized_purpose = purpose if purpose in {"signature", "organization_logo"} else "form_upload"
    raw_name = _sanitize_filename(file.filename, "upload.bin")
    ext = Path(raw_name).suffix.lower()
    content_type = (file.content_type or "application/octet-stream").split(";")[0].strip().lower()
    if content_type == "image/jpg":
        content_type = "image/jpeg"

    if normalized_purpose == "signature":
        if ext not in {".png", ".jpg", ".jpeg", ".webp"} or content_type not in ALLOWED_SIGNATURE_MIMES:
            raise HTTPException(status_code=400, detail="Signatures must be PNG, JPEG, or WEBP images.")
    elif normalized_purpose == "organization_logo":
        expected_mimes = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
        if ext not in expected_mimes or content_type != expected_mimes.get(ext):
            raise HTTPException(status_code=400, detail="Organization logos must be matching PNG, JPEG, or WEBP image files.")
    else:
        if ext not in ALLOWED_FORM_EXTENSIONS or content_type not in ALLOWED_FORM_MIMES:
            raise HTTPException(
                status_code=400,
                detail="Unsupported file type. Allowed formats: PNG, JPG, WEBP, PDF, CSV, TXT.",
            )

    limit = (
        MAX_SIGNATURE_BYTES if normalized_purpose == "signature"
        else MAX_ORGANIZATION_LOGO_BYTES if normalized_purpose == "organization_logo"
        else MAX_ATTACHMENT_BYTES
    )
    chunks: list[bytes] = []
    total_read = 0
    while True:
        chunk = await file.read(65536)
        if not chunk:
            break
        total_read += len(chunk)
        if total_read > limit:
            raise HTTPException(status_code=413, detail=f"File exceeds maximum allowed size of {limit // (1024 * 1024)} MiB.")
        chunks.append(chunk)
    content = b"".join(chunks)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file cannot be empty.")

    if not _verify_magic_bytes(content_type, content):
        raise HTTPException(status_code=400, detail="File contents do not match the declared file type or contain unsafe content.")

    return _persist_org_file(
        db=db,
        ctx=ctx,
        data=content,
        file_name=raw_name,
        mime_type=content_type,
        purpose=normalized_purpose,
    )


@router.post("/signature", status_code=201)
def upload_signature_data_url(
    payload: SignatureUploadRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    raw_url = (payload.dataUrl or "").strip()
    match = DATA_URI_IMG_RE.match(raw_url)
    if not match:
        raise HTTPException(status_code=400, detail="Invalid signature image data URL. Expected base64 PNG, JPEG, or WEBP.")

    mime_type = match.group(1).lower()
    if mime_type == "image/jpg":
        mime_type = "image/jpeg"

    try:
        raw_bytes = base64.b64decode(match.group(2), validate=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed base64 signature payload.")

    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Signature image cannot be empty.")
    if len(raw_bytes) > MAX_SIGNATURE_BYTES:
        raise HTTPException(status_code=413, detail="Signature image exceeds 2 MB limit.")
    if not _verify_magic_bytes(mime_type, raw_bytes):
        raise HTTPException(status_code=400, detail="Signature image bytes do not match declared image format.")

    ext = ".png" if mime_type == "image/png" else ".webp" if mime_type == "image/webp" else ".jpg"
    fname = _sanitize_filename(payload.fileName or f"signature{ext}", f"signature{ext}")
    if not fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
        fname = f"{fname}{ext}"

    return _persist_org_file(
        db=db,
        ctx=ctx,
        data=raw_bytes,
        file_name=fname,
        mime_type=mime_type,
        purpose="signature",
    )


@router.get("/{file_id}")
def get_org_file(
    file_id: str,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    fid = parse_uuid(file_id, "fileId")
    rec = DocumentFileRepository(db, ctx.organization_id).get_file_by_id(fid)
    if not rec:
        raise HTTPException(status_code=404, detail="File not found")

    data = document_service.get_storage().read_bytes(rec.storage_key)
    if data is None:
        raise HTTPException(status_code=404, detail="File content unavailable in storage")

    safe_dl = _sanitize_filename(rec.file_name, "attachment")
    return Response(
        content=data,
        media_type=rec.mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'inline; filename="{safe_dl}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=300",
        },
    )
