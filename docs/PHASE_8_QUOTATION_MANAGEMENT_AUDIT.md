# BillCraft — Phase 8: Quotation Management & Business Lifecycle Audit

**Date:** 2026-11-14  
**Scope:** FastAPI + PostgreSQL backend, Alembic migrations, React frontend (`QuotationsPage.jsx`, `QuotationDetailPage.jsx`, public customer quotation view), RBAC, and automated integration tests.

---

## 1. Inspected Files

### Backend
- `backend/app/models/entities.py` (`Quotation`, `QuotationItem`, `DocumentFile`, `DocumentShare`, `AuditLog`)
- `backend/app/schemas/dto.py` (`QuotationCreateRequest`, `QuotationUpdateRequest`, `QuotationIssueRequest`, `DocumentShareRequest`)
- `backend/app/api/v1/billing.py` (`/quotations`, `/quotations/{quo_id}`, `/quotations/{quo_id}/issue`, `/quotations/{quo_id}/convert`)
- `backend/app/api/v1/documents.py` (`/documents/{doc_id}/generate`, `/download`, `/share`)
- `backend/app/api/v1/router.py`
- `backend/app/services/billing_service.py` (lines 878–1467)
- `backend/app/services/document_service.py`
- `backend/app/services/report_service.py`
- `backend/app/repositories/document_repo.py` (`QuotationRepository`)
- `backend/app/repositories/base.py` (`TenantRepository`, `write_audit_log`)
- `backend/app/core/deps.py` (`require_org_role`, `OrgContext`)
- `backend/migrations/versions/0001_initial_schema.py`, `0002_phase2_indexes.py`, `0003_phase3_master_data.py`
- `backend/app/tests/test_phase2_integration.py`, `backend/app/tests/test_phase6_billing_workflow.py`

### Frontend
- `src/App.jsx`
- `src/services/api.js`
- `src/utils/formatters.js` (`STATUS_META`)
- `src/components/ui/StatusLabel.jsx`
- `src/components/ui/DataTable.jsx`
- `src/components/WhatsAppShareModal.jsx`
- `src/modules/quotations/QuotationsPage.jsx`
- `src/modules/quotations/CreateQuotationPage.jsx`
- `src/modules/quotations/QuotationDetailPage.jsx`

---

## 2. Existing Working Capabilities (Preserved)

1. **Quotation Creation, Draft Editing & Deletion**:
   - Sequential org-scoped numbering (`QUO-YYYY-NNNN` via `allocate_document_number`).
   - Full Phase 3/4/5/6 integration: customer & template validation, archived guards, custom form field validation, `{{binding}}` resolution, GST/non-GST tax calculation, immutable `snapshot_json` & `template_version_id` pinning.
   - Idempotency deduplication (`X-Idempotency-Key` / `clientRequestId`).
   - Drafts can be edited (`PUT /quotations/{id}`) and deleted (`DELETE /quotations/{id}`); non-drafts return `409 Conflict`.
2. **Quotation PDF Generation**:
   - Phase 7 Playwright HTML/CSS-to-PDF rendering works identically for quotations (`kind="quotation"`), embedding org-scoped logos/images and dynamic custom fields.
3. **Quotation-to-Invoice Conversion**:
   - Transaction-safe row-level locking (`SELECT ... FOR UPDATE`), strict `status == "Accepted"` and `converted_invoice_id IS NULL` checks, automatic `source_quotation_id` and `converted_invoice_id` bidirectional traceability, audit logging, and `409` duplicate conversion rejection.
4. **WhatsApp Message Helper**:
   - `POST /documents/{id}/share` prepares pre-filled `wa.me` links and records `document_shares`.

---

## 3. Identified Gaps for Phase 8

1. **Lifecycle Transition Validation & Terminal States**:
   - `issue_quotation` currently allows arbitrary status jumps (e.g., `Rejected -> Accepted`, `Expired -> Draft`, `Accepted -> Draft`) with no transition matrix.
   - Missing `Cancelled` and explicit `Converted to Invoice` lifecycle visibility/timestamps (`sent_at`, `accepted_at`, `rejected_at`, `expired_at`, `cancelled_at`, `converted_at`, `cancellation_reason`).
   - Missing dedicated `quotation_status_history` table for structured timeline tracking with actor type (`user`, `customer_public`, `system`), actor name, reason, and timestamp.
2. **Secure Customer Sharing (Public Token Portal)**:
   - `DocumentShare` only stores WhatsApp channel logs; there is no secure token-based share link system.
   - Missing `quotation_share_links` table with SHA-256 hashed cryptographically random tokens, link expiry, revocation (`revoked_at`, `revoked_by`), PDF download toggle, and access telemetry (`access_count`, `last_accessed_at`).
   - Missing unauthenticated public routes (`/api/v1/public/quotations/{token}`, `/pdf`, `/respond`) and frontend customer portal (`/share/quotations/:token`).
3. **Customer Response Tracking**:
   - Missing `quotation_responses` table and response metadata on `quotations` (`customer_response_status`, `last_customer_response_at`).
   - No support for customer-submitted `Accepted`, `Rejected`, or `ChangesRequested` responses with duplicate/conflicting response guards and expiry enforcement.
4. **Expiry & Follow-Up Management**:
   - No computed expiry indicators (`isOverdue`, `isExpiringSoon`, `daysUntilExpiry`) or explicit overdue-expiry sweep endpoint (`POST /quotations/process-expired`).
   - No follow-up scheduling/logging fields (`follow_up_date`, `follow_up_notes`, `last_follow_up_at`, `follow_up_count`) or UI workflow.
5. **List Filtering, Sorting, Pagination & Quotation Analytics**:
   - `GET /quotations` only supports `status` and `search`; lacks `customerId`, `dateFrom`/`dateTo`, `expiryFilter`, `sortBy`/`sortDir`, `page`/`pageSize`, and `convertedInvoiceNumber`.
   - Missing `GET /quotations/analytics` endpoint and UI KPI summary strip.
6. **RBAC Granularity**:
   - Cancelling quotations and revoking share links need explicit `Owner`/`Admin` enforcement (matching invoice cancellation rules), while `Viewer` remains strictly read-only.

---

## 4. Implementation Plan

1. **Database & Alembic Migration (`0004_phase8_quotation_lifecycle.py` + `entities.py`)**:
   - Add lifecycle timestamps, cancellation reason, customer response tracking, and follow-up columns to `quotations`.
   - Create `quotation_status_history`, `quotation_share_links`, and `quotation_responses` tables with org-scoped indexes and foreign keys.
2. **Backend Domain Logic & APIs**:
   - Enforce `ALLOWED_QUOTATION_TRANSITIONS` while preserving existing Phase 2/6 test compatibility (`Draft -> Accepted` allowed for existing workflows; `Accepted -> Converted to Invoice` on `/convert`; terminal guards for `Rejected`, `Expired`, `Cancelled`, `Converted to Invoice`).
   - Add authenticated endpoints under `billing.py` (`/quotations/analytics`, `/quotations/process-expired`, `/quotations/{id}/transition`, `/quotations/{id}/cancel`, `/quotations/{id}/history`, `/quotations/{id}/follow-up`, `/quotations/{id}/share-links`, `/quotations/{id}/share-links/{link_id}`).
   - Add public token-gated router `public_quotations.py` (`/api/v1/public/quotations/{token}`, `/pdf`, `/respond`).
3. **Frontend Experience**:
   - Upgrade `QuotationsPage.jsx` with analytics strip, customer/date/expiry/status filters, sorting, pagination, converted invoice badges, and explicit overdue expiry sweep.
   - Upgrade `QuotationDetailPage.jsx` with state-aware action bar, expiry warnings, follow-up scheduler, secure share-link manager, and status/response timeline.
   - Add public `PublicQuotationPage.jsx` at `/share/quotations/:token`.
4. **Verification**:
   - Write comprehensive Phase 8 PostgreSQL integration tests in `backend/app/tests/test_phase8_quotation_management.py`.
   - Run full `pytest`, `npm run test:api`, `compile_applet`, and `lint_applet`.
