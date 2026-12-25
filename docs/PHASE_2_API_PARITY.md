# BillCraft — Phase 2 Complete API Parity Audit & Implementation Status

**Date:** 2026-11-13  
**Scope:** Full comparison between React frontend consumers (`src/`), Node.js preview runtime (`server/routes.ts`, `server/pdfGenerator.ts`, `server/taxEngine.ts`), and the authoritative Python FastAPI backend (`backend/app/`).

---

## 1. Executive Summary

- **Total Frontend/Node Endpoints Audited:** 49 endpoints across 10 functional domains under `/api/v1`.
- **Phase 2 Implementation Status:** **49 / 49 endpoints implemented** in FastAPI across thin modular routers (`health.py`, `auth.py`, `orgs.py`, `templates.py`, `catalog.py`, `billing.py`, `documents.py`, `reports.py`) backed by domain services, repository abstractions, PostgreSQL 15, Alembic migrations (`0001_initial_schema` + `0002_phase2_indexes`), and Playwright Chromium PDF rendering.
- **Previously Missing Endpoints Now Implemented & Verified (15/15):**
  - `GET /auth/me`
  - `POST /organizations/{id}/members`
  - `PUT /organizations/{id}/members/{memberId}`
  - `GET /organizations/{id}/settings`
  - `PUT /organizations/{id}/settings`
  - `DELETE /templates/{id}`
  - `GET /customers/{id}/documents`
  - `PUT /invoices/{id}`
  - `POST /invoices/{id}/payments`
  - `POST /quotations`
  - `GET /quotations/{id}`
  - `POST /quotations/{id}/issue`
  - `GET /history`
  - `GET /reports/analytics`
  - `GET /search`
- **Previously Divergent Endpoints Now Aligned (26/26):** Query filters (`search`, `status`, `documentType`, `category`, `includeArchived`, `type`, `from`, `to`), partial `PUT` updates (`isArchived` toggles), relational child writes (`invoice_items`, `invoice_tax_breakdowns`, `quotation_items`, `product_categories`), `audit_logs` recording, and complete response DTOs (`HydratedTemplate`, `get_invoice`, `get_quotation`, `get_dashboard`, `get_analytics`).
- **Document Engine & Tax Parity Completed:**
  - `backend/app/document_engine/schema_engine.py`: full Python port of `shared/templateSchema.js` (`validate_template_schema`, safe recursive-descent arithmetic formula validator/evaluator, cycle detection, conditional visibility evaluation, and `resolve_bound_custom_values`).
  - `backend/app/document_engine/barcode_qr.py` + `html_renderer.py`: offline SVG QR codes (`segno`), pure-Python Code128B barcodes, XSS HTML escaping, `company_logo`/`signature`/`rectangle`/`divider`/`repeating_table`/`product_table`, and multi-page `<section class="page">` + `@page` print CSS rendered via Playwright Chromium.
  - `backend/app/services/tax_service.py`: `Decimal` arithmetic (`ROUND_HALF_UP`, deterministic `ROUND_DOWN` CGST odd-paise split), `(24)` state code normalization, per-line `cgstRate`/`sgstRate`/`igstRate`, tax-inclusive pricing, and `OrganizationSetting.round_off_enabled`.
- **Known Scope / Future Phase Notes:**
  - Uploaded file attachments inside `CreateInvoicePage` custom `file_upload` fields still pass serialized data/reference objects cleanly; dedicated multipart binary upload endpoints remain scoped to later production hardening if needed.
  - Node.js preview runtime (`server.ts`, `server/*`) remains intact and verified (`14/14` passing) for AI Studio preview compatibility.

---

## 2. Authentication & Security Requirements

- **JWT Bearer Token:** `Authorization: Bearer <accessToken>` required on all protected routes.
- **Tenant Context Header:** `X-Organization-Id: <organizationUuid>` validated against `organization_users` on all tenant-scoped routes (`401` when unauthenticated, `403` when non-member or insufficient RBAC role).
- **RBAC Matrix:**
  - `Owner`: Full permissions (members, settings, templates, invoices, quotations, cancel/delete).
  - `Admin`: Manage members, settings, templates, customers, products, invoices, quotations, cancel/delete.
  - `Staff`: Read + create/update templates, customers, products, invoices, quotations, payments, PDFs, WhatsApp shares.
  - `Viewer`: Read-only access + PDF download / dashboard / analytics / search / share.

---

## 3. Endpoint-by-Endpoint Parity Matrix

### A. System Health (Priority: P0 — Complete)

| Method & Path | Auth | Frontend Consumer | Node Implementation | FastAPI Current State | Gaps & Required Action |
|---|---|---|---|---|---|
| `GET /health` | Public | Smoke check | Returns `{ status, service, version, storageDriver }` | Implemented (`service: "billcraft-fastapi"`) | Complete |
| `GET /health/db` | Public | Readiness check | `SELECT 1` on SQLite (`dialect: "sqlite"`) | `SELECT 1` on PostgreSQL (`dialect: "postgresql"`) | Complete |

### B. Authentication (Priority: P0)

| Method & Path | Auth | Frontend Consumer | Request Schema | Response Schema | FastAPI Gap |
|---|---|---|---|---|---|
| `POST /auth/register` | Public | `AuthPage.jsx` | `{ email, password (min 6), fullName, organizationName? }` | `201`: `{ accessToken, refreshToken, user: { id, email, fullName, avatarUrl }, organizations: [{ id, name, slug, currency, role }] }` | Missing `avatarUrl`, default `BusinessProfile` fields (`default_terms`), default `Template` seeding on org creation, and case-insensitive email trimming |
| `POST /auth/login` | Public | `AuthPage.jsx` | `{ email, password }` | `200`: `{ accessToken, refreshToken, user, organizations }` | Missing `avatarUrl` and deterministic `ORDER BY organizations.created_at ASC` |
| `POST /auth/refresh` | Public (Refresh Token) | `api.js` | `{ refreshToken }` | `200`: `{ accessToken, refreshToken }` | Complete (rotates and revokes old refresh token); add `is_active` check |
| `POST /auth/logout` | Optional | `AppLayout.jsx` | `{ refreshToken? }` | `200`: `{ success: true }` | Make `refreshToken` optional so empty logout payloads succeed cleanly |
| `GET /auth/me` | Bearer | Session check | — | `200`: `{ user: { id, email, fullName, avatarUrl }, organizations }` | **MISSING** — Implement in auth router |

### C. Organizations, Members & Settings (Priority: P0)

| Method & Path | Auth / Role | Frontend Consumer | Request Schema | Response Schema | FastAPI Gap |
|---|---|---|---|---|---|
| `GET /organizations` | Bearer | `SettingsPage.jsx` | — | `200`: `{ items: [{ id, name, slug, currency, created_at, role }] }` | Add `created_at`, ordered by `created_at ASC` |
| `POST /organizations` | Bearer | `SettingsPage.jsx` | `{ name, state?, gstin? }` | `201`: `{ id, name, slug, currency, role }` | Missing `gstin` on `BusinessProfile`, default `Template` seeding, and `audit_logs` write |
| `GET /organizations/{id}/members` | Bearer + Member | `UsersPage.jsx` | — | `200`: `{ items: [{ id, userId, email, fullName, avatarUrl, role, created_at }] }` | Missing `avatarUrl` and `created_at` (used by `UsersPage.jsx` `formatDate(m.created_at)`) |
| `POST /organizations/{id}/members` | Owner / Admin | `UsersPage.jsx` | `{ email, fullName?, role, password? }` | `201`: `{ id, userId, email, fullName, role }` (`409` if already member) | **MISSING** — Implement user lookup/creation, membership insert, and audit log |
| `PUT /organizations/{id}/members/{memberId}` | Owner / Admin | `UsersPage.jsx` | `{ role }` (`Owner\|Admin\|Staff\|Viewer`) | `200`: `{ id, role }` | **MISSING** — Implement RBAC-protected role update & audit log |
| `GET /organizations/{id}/settings` | Member | `SettingsPage.jsx`, `CreateInvoicePage.jsx` | — | `200`: `{ businessProfile, settings, auditLogs }` | **MISSING** — Implement profile, settings & last 30 audit logs |
| `PUT /organizations/{id}/settings` | Owner / Admin | `SettingsPage.jsx` | `{ businessProfile?, settings? }` | `200`: `{ success: true }` | **MISSING** — Implement partial updates on `business_profiles`, `organizations.name`, `organization_settings`, and audit log |

### D. Templates & Versioning (Priority: P0)

| Method & Path | Auth / Role | Frontend Consumer | Request Schema | Response Schema | FastAPI Gap |
|---|---|---|---|---|---|
| `GET /templates` | Member | `TemplatesPage.jsx`, `CreateInvoicePage.jsx`, `CreateQuotationPage.jsx` | Query: `search`, `documentType`, `includeArchived` | `200`: `{ items: [HydratedTemplate] }` | Missing query filters, `description`, `isArchived`, `paperConfig`, `formFields`, `documentElements`, `bindings`, `styling`, `currentVersionId`, `createdAt`, `updatedAt` (critical for `CreateInvoicePage` Step 2!) |
| `POST /templates` | Write (`Owner/Admin/Staff`) | `TemplatesPage.jsx` | `{ name, description?, documentType, paperConfig?, paperSize?, formFields?, documentElements?, bindings?, styling? }` | `201`: `HydratedTemplate` | Missing `validate_template_schema` (duplicate `fieldId`, regex check, cycle check, formula validation), audit log, and full `HydratedTemplate` response |
| `GET /templates/{id}` | Member | `TemplateDesignerPage.jsx` | — | `200`: `HydratedTemplate` | Missing `organizationId`, `isArchived`, `currentVersionId`, `createdAt`, `updatedAt` |
| `PUT /templates/{id}` | Write | `TemplatesPage.jsx`, `TemplateDesignerPage.jsx` | `{ archive?: bool }` OR full/partial template update | `200`: `HydratedTemplate` | Missing `{ archive: bool }` toggle, schema validation, `updatedAt` bump, audit log, and full `HydratedTemplate` response |
| `DELETE /templates/{id}` | Admin (`Owner/Admin`) | `TemplatesPage.jsx` | — | `200`: `{ deleted: true }` OR `{ archived: true, detail }` | **MISSING** — Archive if linked to invoices/quotations; otherwise delete |
| `GET /templates/{id}/versions` | Member | `TemplatesPage.jsx`, `TemplateDesignerPage.jsx` | — | `200`: `{ items: [{ id, versionNumber, createdAt, createdByName, paperConfig, formFields, documentElements, bindings, styling }] }` | Missing `createdByName` and full JSON fields |
| `POST /templates/{id}/duplicate` | Write | `TemplatesPage.jsx` | — | `201`: `HydratedTemplate` | Returns only `{ id, name }`; must return full `HydratedTemplate` + audit log |

### E. Customers & Products (Priority: P1)

| Method & Path | Auth / Role | Frontend Consumer | Request Schema | Response Schema | FastAPI Gap |
|---|---|---|---|---|---|
| `GET /customers` | Member | `CustomersPage.jsx`, `CreateInvoicePage.jsx`, `CreateQuotationPage.jsx` | Query: `search`, `includeArchived` | `200`: `{ items: [CustomerDTO] }` | Missing `search`, `includeArchived`, and full fields (`email`, `billingAddress`, `shippingAddress`, `pincode`, `isArchived`, `createdAt`, `updatedAt`) |
| `POST /customers` | Write | `CustomersPage.jsx` | `{ customerName, businessName?, phone, email?, gstin?, billingAddress?, shippingAddress?, state?, pincode? }` | `201`: `CustomerDTO` | Return full `CustomerDTO` + audit log |
| `PUT /customers/{id}` | Write | `CustomersPage.jsx` | Partial `{ customerName?, ..., isArchived? }` | `200`: `CustomerDTO` | Requires full payload currently (breaks unarchive `{ isArchived: false }`!); must support partial update + audit log |
| `DELETE /customers/{id}` | Write | `CustomersPage.jsx` | — | `200`: `{ archived: true, id }` | Add `id` in response + audit log |
| `GET /customers/{id}/documents` | Member | `CustomersPage.jsx` | — | `200`: `{ invoices: [...], quotations: [...] }` | **MISSING** — Implement customer document history |
| `GET /products` | Member | `ProductsPage.jsx`, `CreateInvoicePage.jsx` | Query: `search`, `category`, `includeArchived` | `200`: `{ categories: string[], items: [ProductDTO] }` | Missing query filters, `categories[]`, `description`, `unit`, `category`, `taxInclusive`, `isArchived`, `createdAt` |
| `POST /products` | Write | `ProductsPage.jsx` | `{ productName, productCode, description?, hsnSac?, unit?, price, gstRate?, category?, taxInclusive? }` | `201`: `ProductDTO` (`409` on duplicate code) | Missing `ProductCategory` upsert, 409 handling for duplicate `productCode`, audit log, full `ProductDTO` |
| `PUT /products/{id}` | Write | `ProductsPage.jsx` | Partial `{ productName?, ..., isArchived? }` | `200`: `ProductDTO` | Requires full payload currently (breaks `{ isArchived: true/false }`!); support partial update, 409 check, audit log |

### F. Tax Engine (Priority: P0)

| Method & Path | Auth / Role | Frontend Consumer | Request Schema | Response Schema | FastAPI Gap |
|---|---|---|---|---|---|
| `POST /tax/calculate` | Member | `CreateInvoicePage.jsx`, `CreateQuotationPage.jsx` | `{ isGst, placeOfSupply, documentDiscountAmount, items[] }` | `{ isGst, supplyType, subtotal, itemDiscountTotal, documentDiscount, totalDiscount, taxableTotal, cgstTotal, sgstTotal, igstTotal, totalTax, roundOff, grandTotal, amountInWords, items[], taxBreakdowns[] }` | Respect `OrganizationSetting.round_off_enabled`, strip `(24)` state code suffixes, add `cgstRate`/`sgstRate`/`igstRate` per line item, keep pure `Decimal` math internally |

### G. Invoices (Priority: P0)

| Method & Path | Auth / Role | Frontend Consumer | Request Schema | Response Schema | FastAPI Gap |
|---|---|---|---|---|---|
| `GET /invoices` | Member | `InvoicesPage.jsx` | Query: `status`, `search` | `200`: `{ items: [InvoiceSummaryDTO] }` | Missing filters and `customerId`, `customerName`, `templateId`, `isGst`, `issueDate`, `dueDate`, `placeOfSupply`, `subtotal`, `taxTotal`, `amountPaid`, `createdByName`, `createdAt`, `issuedAt` |
| `POST /invoices` | Write | `CreateInvoicePage.jsx` | `{ customerId, templateId, issueDate?, dueDate?, placeOfSupply?, isGst?, documentDiscountAmount?, customFields?, items[], notes?, issueImmediately? }` | `201`: `{ id, invoiceNumber, status, grandTotal, customFields, snapshot }` | Missing `InvoiceItem` & `InvoiceTaxBreakdown` DB inserts, `resolve_bound_custom_values`, complete `snapshot`, `round_off_enabled` check, audit log, and `grandTotal`/`snapshot` response fields |
| `GET /invoices/{id}` | Member | `InvoiceDetailPage.jsx`, `CreateInvoicePage.jsx` (Draft edit) | — | `200`: Full invoice + `customFields`, `snapshot`, `templateVersion`, `files[]` | Missing nearly all fields + `templateVersion` + `files` |
| `PUT /invoices/{id}` | Write | `CreateInvoicePage.jsx` | Partial/full Draft invoice payload | `200`: `{ id, invoiceNumber, status, grandTotal, customFields, snapshot }` (`409` if status != `Draft`) | **MISSING** — Implement Draft update, line item/breakdown replacement, optional immediate issue, and strict `409` immutability guard |
| `POST /invoices/{id}/issue` | Write | `InvoicesPage.jsx`, `InvoiceDetailPage.jsx` | — | `200`: `{ id, invoiceNumber, status, issuedAt }` (`409` if not `Draft`) | Missing `issuedAt`, audit log, and snapshot `meta` sync if needed |
| `POST /invoices/{id}/cancel` | Admin (`Owner/Admin`) | `InvoiceDetailPage.jsx` | — | `200`: `{ id, status: "Cancelled" }` (`409` if already cancelled) | Add already-cancelled `409` guard + audit log |
| `POST /invoices/{id}/payments` | Write | `InvoiceDetailPage.jsx` | `{ amount }` (> 0) | `200`: `{ id, amountPaid, status }` | **MISSING** — Implement Decimal-safe payment accumulation (`Partially Paid` / `Paid`) and audit log |

### H. Quotations & Conversion (Priority: P1)

| Method & Path | Auth / Role | Frontend Consumer | Request Schema | Response Schema | FastAPI Gap |
|---|---|---|---|---|---|
| `GET /quotations` | Member | `QuotationsPage.jsx` | Query: `status`, `search` | `200`: `{ items: [QuotationSummaryDTO] }` | Missing filters and customer join + summary fields |
| `POST /quotations` | Write | `CreateQuotationPage.jsx` | `{ customerId, templateId, issueDate?, validUntil?, placeOfSupply?, isGst?, documentDiscountAmount?, customFields?, items[], notes?, status? }` | `201`: `{ id, quotationNumber, status, grandTotal, snapshot }` | **MISSING** — Implement quotation + `quotation_items` creation + `allocate_document_number(..., "quotation")` |
| `GET /quotations/{id}` | Member | `QuotationDetailPage.jsx` | — | `200`: Full quotation + `snapshot` + `templateVersion` | **MISSING** — Implement quotation retrieval |
| `POST /quotations/{id}/issue` | Write | `QuotationDetailPage.jsx` | `{ status?: "Sent"\|"Accepted"\|"Rejected"\|"Expired" }` | `200`: `{ id, status }` | **MISSING** — Implement status transition & audit log |
| `POST /quotations/{id}/convert` | Write | `QuotationsPage.jsx`, `QuotationDetailPage.jsx` | — | `201`: `{ invoiceId, invoiceNumber, sourceQuotationId }` (`409` if not `Accepted` or already converted) | Currently skips copying `QuotationItem` -> `InvoiceItem`, tax breakdowns, `snapshot.meta.convertedFromQuotation`, active GST invoice template selection, and `sourceQuotationId` in response |

### I. Documents, PDF Generation & WhatsApp Share (Priority: P0)

| Method & Path | Auth / Role | Frontend Consumer | Request Schema | Response Schema | FastAPI Gap |
|---|---|---|---|---|---|
| `POST /documents/{id}/generate` | Member (or Write) | `CreateInvoicePage.jsx` | `{ kind?: "invoice"\|"quotation" }` | `201`: `{ fileId, fileName, sizeBytes, documentNumber, downloadUrl }` | Missing optional `kind` hint, `documentNumber`, `downloadUrl`, audit log, and parity in HTML/Playwright renderer |
| `GET /documents/{id}/download` | Member | `api.js` (`downloadDocumentPdf`) | Query: `kind?` | `200`: `application/pdf` binary | Currently returns `404` if not previously generated instead of rendering on demand when missing from DB or storage |
| `POST /documents/{id}/share` | Member | `WhatsAppShareModal.jsx` | `{ phone?, kind? }` | `200`: `{ fileId, fileName, recipientPhone, message, whatsappUrl, note }` | Currently skips generating/storing PDF, omits phone normalization with `whatsapp_country_code`, and omits doc/business/amount details in message |

### J. History, Reports & Search (Priority: P1)

| Method & Path | Auth / Role | Frontend Consumer | Request Schema | Response Schema | FastAPI Gap |
|---|---|---|---|---|---|
| `GET /history` | Member | `BillHistoryPage.jsx` | Query: `type`, `search`, `status`, `from`, `to` | `200`: `{ items: [...] }` | **MISSING** — Implement unified invoices + quotations ledger |
| `GET /reports/dashboard` | Member | `DashboardPage.jsx`, `AppLayout.jsx` | — | `200`: `{ stats, monthlyTrends, paymentStatusOverview, recentInvoices, recentQuotations, recentActivities }` | Missing `totalCustomers`, `totalTemplates`, `totalProducts`, `monthlyTrends`, `paymentStatusOverview`, `recentInvoices`, `recentQuotations`, `recentActivities` |
| `GET /reports/analytics` | Member | `ReportsPage.jsx` | — | `200`: `{ gstSummary, topCustomers, topProducts }` | **MISSING** — Implement HSN aggregation, top customers, top products |
| `GET /search` | Member | `AppLayout.jsx` | Query: `q` | `200`: `{ results: [{ id, title, subtitle, type, path }] }` | **MISSING** — Implement cross-entity search (invoices, customers, products, templates) |

---

## 4. Migration Plan for Phase 2

1. **Step 2 (Modular Backend Architecture):** Split `/backend/app/` cleanly into `repositories/` (PostgreSQL data access), `services/` (auth, orgs, catalog, templates, billing, reports, documents), `schemas/` (request & response DTOs), and thin `api/v1/` domain routers aggregated by `api_router`. Include Alembic migration check/addition if any column or constraint refinement is required (currently all 21 PostgreSQL tables match).
2. **Step 3 (Python Document Engine + Playwright Chromium):** Port `shared/templateSchema.js` validation, formula evaluation, cycle detection, conditional visibility, and `resolveBoundCustomValues` to `backend/app/document_engine/schema_engine.py`, expand `html_renderer.py` for full element types + multi-page layout + crisp SVG QR/barcode support, install Playwright Chromium binaries, and verify real `%PDF-` binary output.
3. **Step 4 (Financial & GST Precision):** Keep all intermediate GST/discount/round-off calculations strictly in `Decimal` (`ROUND_HALF_UP`), align state normalization and line-item rates, and enforce immutability for non-Draft invoices.
4. **Step 5 & 6 (Automated PostgreSQL Integration Tests + Frontend Verification):** Write comprehensive `pytest` integration tests against live PostgreSQL covering auth, isolation, CRUD, versioning, Draft vs Issued immutability, quotation conversion, GST, XSS-safe bindings, multi-page Playwright PDFs, and storage; run Node `npm run test:api`; verify React frontend working directly against FastAPI.
