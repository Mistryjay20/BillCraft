# BillCraft — Phase 6: Invoice & Quotation Billing Workflow Audit

## 1. Inspected Files & Modules

### Frontend
- `src/App.jsx`
- `src/modules/invoices/InvoicesPage.jsx`
- `src/modules/invoices/CreateInvoicePage.jsx`
- `src/modules/invoices/InvoiceDetailPage.jsx`
- `src/modules/quotations/QuotationsPage.jsx`
- `src/modules/quotations/CreateQuotationPage.jsx`
- `src/modules/quotations/QuotationDetailPage.jsx`
- `src/modules/form-builder/DynamicFormRenderer.jsx`
- `src/components/DocumentPreviewRenderer.jsx`
- `src/services/api.js`
- `src/stores/useAuthStore.js`
- `shared/templateSchema.js`

### Backend & Tests
- `backend/app/api/v1/billing.py`
- `backend/app/api/v1/documents.py`
- `backend/app/services/billing_service.py`
- `backend/app/services/numbering_service.py`
- `backend/app/services/tax_service.py`
- `backend/app/services/document_service.py`
- `backend/app/repositories/document_repo.py`
- `backend/app/repositories/template_repo.py`
- `backend/app/schemas/dto.py`
- `backend/app/models/entities.py`
- `backend/app/document_engine/html_renderer.py`
- `backend/app/tests/test_phase2_integration.py`
- `tests/api.test.mjs`

---

## 2. Existing Working Functionality

1. **Authoritative Tax & Financial Engine (`backend/app/services/tax_service.py`)**:
   - Server-side `Decimal` calculations (`ROUND_HALF_UP`) with deterministic odd-paise CGST/SGST split (`ROUND_DOWN` on CGST, remainder on SGST).
   - Intra-state (`CGST + SGST`) vs inter-state (`IGST`) supply detection using normalized business/customer state names and state codes.
   - Supports tax-inclusive and tax-exclusive pricing, line-item percentage discounts, prorated document-level flat discount, whole-rupee round-off, HSN/SAC tax breakdown aggregation, and Indian rupee words (`amount_to_indian_words`).
2. **Concurrency-Safe Numbering (`backend/app/services/numbering_service.py`)**:
   - Uses PostgreSQL `SELECT ... FOR UPDATE` on `document_sequences` inside the transaction.
   - Draft invoices receive temporary `DRAFT-<8HEX>` identifiers and allocate sequential `INV-...` numbers only upon issuing (`issueImmediately=True` or `POST /invoices/{id}/issue`). Quotations allocate sequential `QUO-...` numbers per existing policy.
3. **4-Step Invoice Creation Wizard (`src/modules/invoices/CreateInvoicePage.jsx`)**:
   - Implements Step 1 (`Customer & Template`), Step 2 (`Custom Form Fields` with `DynamicFormRenderer` + automatic skip if template has zero interactive custom fields), Step 3 (`Products & GST` with live `/tax/calculate` backend preview), and Step 4 (`Preview & Issue`).
   - Supports resuming Draft invoices via `/invoices/:id/edit`.
4. **Immutable Snapshots & Version Pinning**:
   - Invoices and quotations pin `template_version_id` and store full `snapshot_json` (business profile, customer, items, totals, tax breakdowns, resolved custom fields, meta) plus relational `invoice_items`, `invoice_tax_breakdowns`, and `quotation_items`.
   - `PUT /invoices/{id}` rejects edits on non-Draft invoices with HTTP 409.
5. **Playwright PDF Engine & File Attachments (`document_service.py`, `html_renderer.py`)**:
   - Renders exact multi-page/multi-size PDFs, hydrates `/api/v1/files/{id}` images/signatures into inline data URIs, and persists PDF files via local/S3 storage.

---

## 3. Incomplete Areas & Gaps Identified

### Backend Gaps (`billing.py`, `billing_service.py`, `document_repo.py`, `dto.py`)
1. **Missing Draft Deletion Endpoints**:
   - No `DELETE /api/v1/invoices/{id}` or `DELETE /api/v1/quotations/{id}` to safely delete `Draft` documents (while rejecting issued/accepted/converted documents with HTTP 409).
2. **Missing Quotation Draft Editing Endpoint**:
   - No `PUT /api/v1/quotations/{id}` to update a `Draft` quotation (or transition `Draft` -> `Sent` / `Accepted` with updated items/fields). Issued/converted/non-Draft quotations should be immutable or follow explicit status tracking rules.
3. **Row-Level Concurrency Locks on State Transitions & Duplicate Protection**:
   - `issue_invoice` (`POST /invoices/{id}/issue`) and `convert_quotation_to_invoice` (`POST /quotations/{id}/convert`) fetch rows without `.with_for_update()`. Under concurrent double-clicks or parallel requests, two `issue` calls could race before commit; locking the row (`SELECT ... FOR UPDATE`) guarantees only one succeeds and the second receives HTTP 409.
   - `create_invoice` and `create_quotation` lack optional `Idempotency-Key` / `clientRequestId` deduplication against accidental double-clicks/retries.
4. **Archived Template / Customer Guard & Quotation Conversion Template Selection**:
   - `create_invoice` and `create_quotation` do not reject archived (`is_archived=True`) templates or archived customers on new document creation.
   - `convert_quotation_to_invoice` always selects `gst_invoice` template first even when `quo.is_gst` is `False` (should prefer `non_gst_invoice` for non-GST quotations).
   - `get_invoice` does not return `sourceQuotationId` / `sourceQuotationNumber`, and `get_quotation` does not return `convertedInvoiceNumber` or full `customFields` / `notes` for draft editing.
   - `TaxCalculationRequest` / `InvoiceCreateRequest` should return exact 400 validation errors cleanly when invalid GST slabs or negative discounts are submitted (currently `ValueError` in `calculate_document_taxes` could bubble as 500 instead of 400 if triggered directly).

### Frontend & Shared Schema Gaps
1. **Quotation Workflow Parity (`CreateQuotationPage.jsx`, `QuotationDetailPage.jsx`, `QuotationsPage.jsx`)**:
   - `CreateQuotationPage.jsx` is currently a single-page form instead of the required 4-step workflow (`1. Customer & Template`, `2. Custom Form Fields` with auto-skip, `3. Products & Pricing`, `4. Preview & Issue`).
   - Lacks Draft editing (`/quotations/:id/edit`), line-item description/HSN/discount/tax-inclusive editing, document discount, GST toggle, item reordering, `DocumentPreviewRenderer` live preview, and Save Draft / Update Draft / Issue / Download PDF actions.
2. **Template Switching Custom-Field Reconciliation (`shared/templateSchema.js`, `CreateInvoicePage.jsx`)**:
   - Switching templates unconditionally wipes all entered `customFields`. Should reconcile compatible values (`reconcileFormValues`) by retaining values for matching `fieldId` + compatible `type` while resetting incompatible fields and applying new template defaults.
3. **Step 1 & Step 3 Invoice Wizard Enhancements (`CreateInvoicePage.jsx`)**:
   - Step 1 lacks explicit **Payment Terms** selector (e.g., `Due on Receipt`, `Net 7`, `Net 15`, `Net 30`, `Net 45`, `Custom`) synced with due date calculation, and needs strict active/compatible template filtering (`!t.isArchived`).
   - Step 3 uses a plain `<select>` for products (not searchable), lacks **Move Up / Move Down** line-item reordering, and lacks explicit **tax treatment controls** (GST vs Non-GST toggle + per-item HSN/SAC, discount %, tax-inclusive toggle clearly accessible).
   - Step 4 should clearly offer **Save Draft / Update Draft**, **Issue Official Invoice**, **Download PDF**, and **View Invoice** (plus synchronous `useRef` submit lock to prevent duplicate submissions).
4. **Preview Parity for Authenticated Files & Repeating Tables (`DocumentPreviewRenderer.jsx`)**:
   - `DocumentPreviewRenderer.jsx` uses bare `<img src="/api/v1/files/...">` which returns `401 Unauthorized` in browser previews because auth headers are not sent on `<img>` requests; needs authorized blob image loading (matching `DynamicFormRenderer.jsx`).
   - `DocumentPreviewRenderer.jsx` does not render `repeating_table` elements as HTML tables (unlike `html_renderer.py`), and falls back to demo strings (`Shree Enterprises`, `₹10,000`) even when a real snapshot exists with zeroed/empty values.
5. **Detail Pages (`InvoiceDetailPage.jsx`, `QuotationDetailPage.jsx`)**:
   - `InvoiceDetailPage.jsx` needs a **Delete Draft** action (for `Draft` status), **Source Quotation** link when converted from a quotation, and itemized/tax breakdown visibility.
   - `QuotationDetailPage.jsx` needs **Edit Draft**, **Delete Draft**, clear status transition actions, and **Converted Invoice** traceability.
   - `InvoicesPage.jsx` and `QuotationsPage.jsx` should enforce RBAC visibility for `Viewer` (hide create/edit/issue/delete actions for read-only users).

---

## 4. Phase 6 Implementation Plan

1. **Shared & Preview Engine (`shared/templateSchema.js`, `src/components/DocumentPreviewRenderer.jsx`)**:
   - Add `reconcileFormValues(formFields, prevValues)` helper for safe template switching.
   - Upgrade `DocumentPreviewRenderer.jsx` with authorized `/api/v1/files/*` image loading, `repeating_table` rendering, and strict separation of real snapshots vs designer sample placeholders.
2. **Backend API & Service Hardening (`dto.py`, `document_repo.py`, `billing_service.py`, `billing.py`)**:
   - Add `DELETE /api/v1/invoices/{id}` (Draft-only), `PUT /api/v1/quotations/{id}` (Draft-only), `DELETE /api/v1/quotations/{id}` (Draft-only).
   - Add `with_for_update()` locking on `issue_invoice` and `convert_quotation_to_invoice`, plus `X-Idempotency-Key` / `clientRequestId` duplicate submission protection on `create_invoice` and `create_quotation` (in-memory/DB-safe or audit-key check via `audit_logs`/request cache).
   - Enforce active/non-archived template and customer checks on creation, non-GST template selection on non-GST quotation conversion, `ValueError -> HTTP 400` tax validation handling, and traceability fields (`sourceQuotationId`, `sourceQuotationNumber`, `convertedInvoiceNumber`, `customFields`, `notes`).
3. **Frontend Invoice & Quotation Workflows (`CreateInvoicePage.jsx`, `InvoiceDetailPage.jsx`, `InvoicesPage.jsx`, `CreateQuotationPage.jsx`, `QuotationDetailPage.jsx`, `QuotationsPage.jsx`, `App.jsx`)**:
   - Upgrade `CreateInvoicePage.jsx` with Payment Terms selector, searchable product picker, line-item reordering (up/down), template reconciliation on switch, double-submit lock, and Step 4 actions (`Save Draft` / `Update Draft`, `Issue Invoice`, `Download PDF`, `View Invoice`).
   - Refactor `CreateQuotationPage.jsx` into a full 4-step workflow supporting Draft editing (`/quotations/:id/edit`), template custom-field auto-skip, searchable products, item reordering, GST/discount/tax-inclusive controls, live `DocumentPreviewRenderer`, and Save Draft / Update Draft / Issue Quotation / Download PDF / View Quotation actions.
   - Update `InvoiceDetailPage.jsx` and `QuotationDetailPage.jsx` with Draft delete/edit actions, quotation-to-invoice traceability links, and RBAC checks.
4. **Comprehensive Phase 6 Test Suite (`backend/app/tests/test_phase6_billing_workflow.py`)**:
   - Test 4-step invoice lifecycle, dynamic custom fields, 0-field skip & template switching reconciliation, GST/discounts/inclusive/exclusive calculations, Draft edit & delete, issued immutability, concurrency-safe sequential numbering & double-issue/double-convert locking, quotation draft/issue/convert lifecycle, historical snapshot isolation after master/template edits, PDF generation, org isolation, and RBAC.
   - Run `pytest`, `npm run test:api`, `compile_applet`, and `lint_applet`.
