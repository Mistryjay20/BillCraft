# Phase 9 Audit: History, Sharing & Business Intelligence

## 1. Executive Summary

An audit of the BillCraft FastAPI + PostgreSQL backend, Alembic schema, and React frontend reveals strong foundations from Phases 1–8 (immutable financial snapshots, GST breakdowns, quotation lifecycle/sharing, audit logging, and Playwright PDF generation), alongside critical gaps in payment tracking, unified history querying, customer financial ledgers, date-range business reporting, sharing visibility, and server-side exports.

---

## 2. Existing Functionality Audited

| Area | Existing Implementation | Status |
| :--- | :--- | :--- |
| **Unified History** | `GET /api/v1/history` (`report_service.get_history`) and `BillHistoryPage.jsx` | Basic; in-memory sort, no pagination, no amount filter, no overdue/balance fields, no converted filter |
| **Customer Documents** | `GET /api/v1/customers/{id}/documents` and `CustomersPage.jsx` profile modal | Basic list of invoices/quotations; lacks financial totals, outstanding/overdue KPIs, or payment ledger |
| **Invoice Payments** | `Invoice.amount_paid` column + `POST /api/v1/invoices/{id}/payments` (`{ amount }`) | **Incomplete** — no `invoice_payments` table, no payment history, no metadata (date/method/ref/notes), no reversal/correction, silently clamps overpayment instead of rejecting |
| **Dashboard** | `GET /api/v1/reports/dashboard` and `DashboardPage.jsx` | Basic all-time totals (`totalRevenue`, `pendingPayments`), monthly revenue trend, recent items/audit |
| **Analytics & Reports** | `GET /api/v1/reports/analytics` and `ReportsPage.jsx` | Partial — HSN/GST summary, top 10 customers, top 10 products (all-time only, no date filters, no sales/invoice/quotation/category/GST-rate reports) |
| **Document Sharing** | `document_shares` (WhatsApp logs) + `quotation_share_links` (SHA-256 public links, expiry, revocation, access telemetry) | Split across two tables with no unified sharing-history view or API |
| **Exports** | Client-side naive CSV string in `ReportsPage.jsx` | Incomplete — no server-side CSV, Excel (`.xlsx`), or PDF report generation |
| **Audit Logs** | `audit_logs` table + `write_audit_log` across all mutations | Complete and tenant-scoped |

---

## 3. Data Gaps & Missing Capabilities

### A. Payment Tracking (`invoice_payments` missing)
- Only scalar `invoices.amount_paid` exists; individual payment transactions are only loosely recorded inside `audit_logs.metadata_json`.
- Missing fields: `payment_date`, `amount`, `payment_method`, `reference_number`, `notes`, `status` (`Posted` / `Reversed`), `recorded_by`, `reversed_at`, `reversed_by`, `reversal_reason`, `created_at`.
- Missing capabilities:
  - Recording partial/multiple payments with full metadata and strict concurrency locking (`SELECT ... FOR UPDATE`).
  - Preventing overpayment (`HTTP 400/409` if payment exceeds remaining `outstandingBalance`).
  - Listing payment history per invoice (`GET /api/v1/invoices/{id}/payments`).
  - Reversing/correcting a posted payment (`POST /api/v1/invoices/{id}/payments/{paymentId}/reverse`) restricted to `Owner`/`Admin`, updating `amount_paid` and invoice status safely while preserving immutable financial snapshots (`snapshot_json`, `grand_total`, `tax_total`).
  - Computing dynamic overdue status (`due_date < today` and `outstanding_balance > 0` on non-Draft, non-Cancelled invoices) without mutating issued financial snapshots.

### B. Unified Document History
- `get_history` loads all org invoices and quotations into Python memory without SQL pagination (`page`, `pageSize`), sorting (`sortBy`, `sortDir`), `minAmount`/`maxAmount`, `customerId`, `converted` type filter, or overdue detection.
- Missing returned fields: `balanceDue`, `amountPaid`, `dueDate`/`validUntil`, `effectiveStatus`, `isOverdue`, `convertedInvoiceId`, `sourceQuotationId`.

### C. Customer Transaction History
- `get_customer_documents` lacks aggregated ledger metrics: `totalInvoicedAmount`, `totalPaidAmount`, `outstandingBalance`, `overdueBalance`, `invoiceCount`, `paidInvoiceCount`, `outstandingInvoiceCount`, `overdueInvoiceCount`, `quotationCount`, `convertedQuotationCount`, `lastTransactionDate`, and `payments` history.

### D. Business Reports & Dashboard Intelligence
- Missing date-range filtering (`from`, `to`) across Dashboard and Reports.
- Missing Sales Reports: Daily, Monthly, Yearly, by Customer, by Product/Service, by Category (`products.category_name` join), and by GST Rate — explicitly distinguishing `invoicedValue` (issued/non-cancelled invoices) from `collectedValue` (`invoice_payments` collections).
- Missing Invoice Status Breakdown report (Draft, Issued/Unpaid, Partially Paid, Paid, Outstanding, Overdue, Cancelled).
- Missing Quotation Funnel Report with explicit acceptance and conversion rates.
- Missing GST Management Report summary totals + disclaimer clarifying reports are for internal management only, not government-filed GST returns.
- Dashboard missing overdue balance, quotation conversion rate, top customers/products widgets, and date-range filtering.

### E. Unified Sharing History
- `document_shares` (WhatsApp) and `quotation_share_links` (public links) have no unified query or UI table displaying share method, timestamp, link status (`Active`, `Expired`, `Revoked`, `Dispatched`), expiry, revocation, and access events.

### F. Exports (CSV, Excel `.xlsx`, PDF)
- No authenticated, filter-aware, org-isolated server-side export endpoints for CSV, Excel (`.xlsx`), or PDF management reports.

---

## 4. Phase 9 Implementation Plan

1. **Migration (`0005_phase9_payments_reporting.py`) & ORM**:
   - Add `invoice_payments` table with foreign keys to `organizations`, `invoices`, and `users`, plus indexes on `(organization_id, invoice_id)`, `(organization_id, payment_date)`, and `(organization_id, status)`.
   - Backfill a posted `invoice_payments` record for any existing non-cancelled invoice with `amount_paid > 0` so historical payments match the ledger.
   - Add helpful reporting indexes (`idx_invoices_org_issue_date`, `idx_quotations_org_issue_date`, `idx_document_shares_org_created`).
2. **Payment Service & Endpoints**:
   - Implement `list_invoice_payments`, enhanced `record_invoice_payment` (backward compatible with `{ amount }`, rejects overpayment, computes `outstandingBalance` & `paymentStatus`), and `reverse_invoice_payment` (`Owner`/`Admin` RBAC).
3. **Unified History, Customer Ledger & Sharing History**:
   - Upgrade `GET /api/v1/history`, `GET /api/v1/customers/{id}/documents`, and add `GET /api/v1/sharing-history`.
4. **Reporting, Dashboard & Export Engine**:
   - Upgrade `/reports/dashboard` and `/reports/analytics`, and add `/reports/sales`, `/reports/invoices`, `/reports/quotations`, `/reports/gst`, and `/reports/export` (CSV, `.xlsx` via `openpyxl`, PDF via Playwright).
5. **Frontend Modules**:
   - Upgrade `BillHistoryPage.jsx`, `CustomersPage.jsx`, `InvoiceDetailPage.jsx`, `DashboardPage.jsx`, `ReportsPage.jsx`, and add a Sharing History view/tab with consistent INR formatting, tabular numerals, loading/empty states, and real exports.
6. **Tests & Verification**:
   - Update `test_foundation_stdlib.py` (25 ORM tables), write comprehensive `test_phase9_history_reporting.py`, and run all Phase 1–9 tests, build, and lint checks.
