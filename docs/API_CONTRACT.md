# BillCraft API v1 Contract

Base URL: `/api/v1`

## Standard Headers
- `Authorization: Bearer <accessToken>` (required for all protected endpoints)
- `X-Organization-Id: <organizationUuid>` (required for all tenant-scoped endpoints; verified against `organization_users`)
- `Content-Type: application/json`

## Role-Based Access Control (RBAC)
- `Owner`: Full organization authority, including granting Owner access and managing other Owner roles, provided the organization retains at least one active Owner. An Owner may demote themselves only when another active Owner remains.
- `Admin`: Manage non-Owner members, settings, templates, customers, products, invoices, and quotations. Admins cannot grant Owner access or change an Owner's role.
- `Staff`: Create/edit templates, customers, products, draft/issued invoices, quotations, payments, PDFs, and shares.
- `Viewer`: Read-only access to dashboards, templates, documents, PDFs, and reports.

---

## Endpoints

### Health
- `GET /health` -> `{ status: "ok", service: "billcraft-api", version: "v1" }`

### Authentication
- `POST /auth/register` -> `{ email, password, fullName, organizationName? }` -> `201` `{ accessToken, refreshToken, user, organizations }`
- `POST /auth/login` -> `{ email, password }` -> `200` `{ accessToken, refreshToken, user, organizations }`
- `POST /auth/refresh` -> `{ refreshToken }` -> `200` `{ accessToken, refreshToken }` (rotates token)
- `POST /auth/logout` -> `{ refreshToken }` -> `200` `{ success: true }`
- `GET /auth/me` -> `200` `{ user, organizations }`

### Organizations, Team & Settings
- `GET /organizations` -> `{ items }`
- `POST /organizations` -> `{ name, state?, gstin? }` -> `201` organization with default settings & GST template
- `GET /organizations/:id/members` -> `{ items }`
- `POST /organizations/:id/members` (`Owner`/`Admin`; only Owner may assign `Owner`) -> `{ email, fullName?, role, password? }` -> `201`
- `PUT /organizations/:id/members/:memberId` (`Owner`/`Admin`; Admin may change non-Owner roles only; an Owner may change another Owner's role or demote themselves only when another active Owner remains; final active Owner is protected) -> `{ role }` -> `200`
- `GET /organizations/:id/settings` -> `{ businessProfile, settings, auditLogs }`
- `PUT /organizations/:id/settings` (`Owner`/`Admin`) -> `{ businessProfile?, settings? }` -> `200`
  - `invoicePrefix`, `invoiceSuffix`, `invoiceStartNumber`, `invoicePadding`, `invoiceNumberPattern` configure invoice numbering; the corresponding `quotation*` fields configure quotation numbering independently.
  - A blank pattern preserves the legacy `PREFIX-FISCAL_YEAR-PADDED_SEQUENCE` format. Custom patterns support `{PREFIX}`, `{SUFFIX}`, `{YYYY}`, `{YY}`, `{MM}`, `{DD}`, `{SEQ}`, and padded sequence tokens such as `{####}`. Literal text and separators are preserved. A sequence token is required. Examples: `INV-{YYYY}-{####}` → `INV-2026-0001`; `TFI/{YYYY}/{####}` → `TFI/2026/0001`; `QUO-{YY}-{MM}-{####}` → `QUO-26-12-0001`.

### Templates & Versioning
- `GET /templates?search=&documentType=&includeArchived=false` -> `{ items }`
- `POST /templates` (`Owner`/`Admin`/`Staff`) -> validates schema (duplicate `fieldId` check) -> `201` template v1
- `GET /templates/:id` -> `200` hydrated template with current version payload
- `PUT /templates/:id` (`Owner`/`Admin`/`Staff`) -> creates immutable `version_number + 1` (or archives when `{ archive: true|false }`) -> `200`
- `DELETE /templates/:id` (`Owner`/`Admin`) -> deletes unused templates or archives if linked to invoices/quotations
- `GET /templates/:id/versions` -> `{ items }` ordered newest first
- `POST /templates/:id/duplicate` (`Owner`/`Admin`/`Staff`) -> `201` cloned template

### Customers & Products
- `GET /customers?search=&includeArchived=false` -> `{ items }`
- `POST /customers` (`Owner`/`Admin`/`Staff`) -> `201`
- `PUT /customers/:id` (`Owner`/`Admin`/`Staff`) -> `200`
- `DELETE /customers/:id` (`Owner`/`Admin`/`Staff`) -> archives customer
- `GET /customers/:id/documents` -> `{ invoices, quotations }`
- `GET /products?search=&category=&includeArchived=false` -> `{ categories, items }`
- `POST /products` (`Owner`/`Admin`/`Staff`) -> `201` (unique `productCode` per org)
- `PUT /products/:id` (`Owner`/`Admin`/`Staff`) -> `200`

### GST / Non-GST Tax Calculation Engine
- `POST /tax/calculate` -> `{ isGst, placeOfSupply, documentDiscountAmount, items[] }`
  - Returns backend-computed `taxType` (`CGST_SGST` | `IGST` | `NONE`), per-item `taxableValue`, `cgstAmount`, `sgstAmount`, `igstAmount`, `lineTotal`, `taxBreakdowns` grouped by HSN/SAC & rate, `roundOff`, `grandTotal`, and `amountInWords`.

### Invoices (Immutable After Issue)
- `GET /invoices?status=&search=` -> `{ items }`
- `POST /invoices` (`Owner`/`Admin`/`Staff`) -> `{ customerId, templateId, issueDate, dueDate, placeOfSupply, isGst, documentDiscountAmount, items[], customFields, notes, issueImmediately }` -> `201`
- `GET /invoices/:id` -> full invoice + frozen `snapshot` + `templateVersion` + generated `files`
- `PUT /invoices/:id` -> returns `409 Conflict` if status is `Issued`, `Partially Paid`, `Paid`, or `Cancelled`
- `POST /invoices/:id/issue` -> transitions `Draft` -> `Issued`, allocates the next organization-scoped invoice number using its configured format
- `POST /invoices/:id/cancel` (`Owner`/`Admin`) -> marks `Cancelled`
- `POST /invoices/:id/payments` (`Owner`/`Admin`/`Staff`) -> `{ amount }` updates `amountPaid` & transitions status to `Partially Paid` or `Paid`

### Quotations & One-Click Conversion
- `GET /quotations?status=&search=` -> `{ items }`
- `POST /quotations` (`Owner`/`Admin`/`Staff`) -> `201`
- `GET /quotations/:id` -> `200`
- `POST /quotations/:id/issue` -> updates status (`Sent`, `Accepted`, `Rejected`, `Expired`)
- `POST /quotations/:id/convert` -> converts an `Accepted` quotation into an `Issued` invoice, preserving the quotation and setting `convertedInvoiceId` (`409` if already converted or not `Accepted`)

### PDF Generation, Download & WhatsApp Share
- `POST /documents/:id/generate` -> renders binary `%PDF-1.4` document matching template `paperConfig` and `documentElements`, persists file via StorageDriver, records `document_files`, returns `{ fileId, fileName, sizeBytes, downloadUrl }`
- `GET /documents/:id/download` -> streams `application/pdf` binary
- `POST /documents/:id/share` -> generates PDF, formats normalized WhatsApp `https://wa.me/...` URL + pre-filled message, records `document_shares`

### History, Reports & Search
- `GET /history?type=all|invoices|quotations&status=&from=&to=&search=` -> `{ items }`
- `GET /reports/dashboard` -> `{ stats, monthlyTrends, paymentStatusOverview, recentInvoices, recentQuotations, recentActivities }`
- `GET /reports/analytics?from=&to=` -> `{ summary, gstSummary, topCustomers, productSummary }`
- `GET /search?q=` -> global cross-entity search (`invoices`, `quotations`, `customers`, `products`, `templates`)
