# Phase 7 — Production PDF & Document Engine Audit

## 1. Audited Files & Components

| Component | Path | Purpose |
| :--- | :--- | :--- |
| HTML/CSS Renderer | `backend/app/document_engine/html_renderer.py` | Renders Designer JSON, bindings, and document snapshots into printable HTML/CSS |
| Schema & Binding Engine | `backend/app/document_engine/schema_engine.py` | Validates template schemas, evaluates safe formulas/visibility, resolves `{{tokens}}` |
| Barcode & QR Generator | `backend/app/document_engine/barcode_qr.py` | Offline pure-Python SVG QR (`segno`) and Code128B barcode generator |
| PDF Renderer | `backend/app/pdf/playwright_renderer.py` | Launches Playwright Chromium to convert rendered HTML/CSS into `%PDF-` bytes |
| Document Service | `backend/app/services/document_service.py` | Orchestrates snapshot asset hydration, PDF rendering, storage persistence, caching & WhatsApp share |
| Template Service | `backend/app/services/template_service.py` | Template CRUD, versioning, and live preview HTML/PDF generation |
| Document Repository | `backend/app/repositories/document_repo.py` | Org-scoped queries for Invoices, Quotations, and `DocumentFile` records |
| Documents & Files Routers | `backend/app/api/v1/documents.py`, `backend/app/api/v1/files.py` | PDF generation, download, share, and org-scoped image/signature upload & retrieval |
| Frontend Preview | `src/components/DocumentPreviewRenderer.jsx` | Interactive preview of Designer canvases for templates and live invoices/quotations |
| Designer Toolkit & Paper Presets | `src/modules/document-designer/documentToolkit.js`, `shared/paperSizes.js` | Canonical mm toolkit definitions and physical paper dimensions (`A4`, `A5`, `THERMAL_58`, `THERMAL_80`, `CUSTOM`) |

---

## 2. Existing Working Capabilities

- **Authoritative HTML-to-PDF Pipeline**: Playwright Chromium (`page.pdf(print_background=True, prefer_css_page_size=True)`) generates real vector/text PDFs (no canvas screenshots).
- **Safe Template & Binding Resolution**: `schema_engine.py` and `html_renderer.py` escape substituted values (`html.escape`) and block prototype/dunder keys (`__proto__`, `constructor`, `prototype`, etc.).
- **Offline QR & Code128B SVGs**: `barcode_qr.py` builds inline SVGs without external CDN calls.
- **Org-Scoped File Uploads**: `files.py` validates magic bytes, enforces size caps (`5 MB` attachments, `2 MB` signatures), stores bytes via `StorageDriver`, and scopes reads strictly by `organization_id`.
- **Immutable Invoice/Quotation Snapshots**: `billing_service.py` freezes `snapshot_json` and pins `template_version_id` on issuance.
- **System Fonts Available**: Host environment has `Noto Sans`, `Noto Sans Devanagari`, `Noto Sans Gujarati`, `Noto Sans Tamil`, `Noto Sans Telugu`, `Noto Sans Kannada`, `Noto Sans Malayalam`, `Noto Sans Bengali`, `Noto Sans Gurmukhi`, `JetBrains Mono`, and `DejaVu Sans` installed locally.

---

## 3. Identified Rendering, Pagination, Asset & Reliability Gaps

1. **CRITICAL — Fixed Height & `overflow: hidden` Clips Multi-Page Overflow (`html_renderer.py`, `DocumentPreviewRenderer.jsx`)**:
   - `.page` uses fixed `height: {height_mm}mm; overflow: hidden;` and absolute positioning for `product_table`, `repeating_table`, and long text blocks.
   - Any table exceeding its box height (e.g., 30–80 line items) or long wrapped text/repeating section is silently clipped instead of flowing across pages with repeating `<thead>` headers.
   - `@page` sets `margin: 0` globally, ignoring `paperConfig` margins on continuation pages and omitting automatic page numbering (`Page X of Y`) on multi-page overflow.

2. **Preview vs. PDF Parity Mismatches (`html_renderer.py` vs `DocumentPreviewRenderer.jsx`)**:
   - **Signature captions**: `html_renderer.py` displays `el.label` when a signature image is present, ignoring `el.content` bindings (e.g., `{{authorized_signatory_name}}\n{{authorized_signatory_designation}}`), whereas `DocumentPreviewRenderer.jsx` renders resolved `el.content`.
   - **Product table columns**: `html_renderer.py` renders `GST%` + `Tax` columns on GST A4/A5 documents, whereas `DocumentPreviewRenderer.jsx` renders only `GST%` and omits the `Tax` column.
   - **Legacy / `props` compatibility**: Seed/test elements using `type: "items_table"` or `"header"` with nested `props` need uniform resolution alongside standard Designer elements.
   - **Preview table clipping**: `DocumentPreviewRenderer.jsx` wraps `product_table` and `repeating_table` in `maxHeight: height` + `overflow-hidden`, cutting off items in on-screen preview.

3. **Sample/Fallback Leakage on Real Snapshots (`html_renderer.py`)**:
   - Real document renders inject hardcoded fallback strings (`"BillCraft Business"`, `"billcraft@upi"`, `"NEFT / UPI"`, `"Gujarat"`, `"24"`, `"Unregistered"`, `"-"`) even when fields on a real snapshot are intentionally blank. Real snapshots must use actual snapshot values without sample substitution.

4. **Asset Hydration & External URL Guard (`document_service.py`, `template_service.py`, `playwright_renderer.py`)**:
   - `collect_attachment_data_uris` only scans `snapshot["customFields"]` and `snapshot["business"]`; org-scoped `/api/v1/files/{id}` references stored inside `documentElements` (`style.src` / `content`) are not hydrated into inline data URIs during PDF generation.
   - Playwright does not explicitly abort outbound `http://` / `https://` requests during PDF rendering.

5. **Draft PDF Cache Staleness (`document_service.py`)**:
   - `download_document_bytes` returns the latest `DocumentFile` without verifying whether a Draft document was modified (`updated_at > file_rec.created_at`) after the cached PDF was generated.

6. **Playwright Concurrency, Timeouts & Error Handling (`playwright_renderer.py`)**:
   - Each request spawns an unbounded Chromium instance with no semaphore concurrency cap, no HTML payload size bound, and no explicit timeout handling (`asyncio.wait_for` / Playwright timeouts).

7. **Font Stack & Barcode/QR Quiet Zones (`html_renderer.py`, `barcode_qr.py`)**:
   - CSS font fallback chain omits installed `Noto Sans` / `Noto Sans Devanagari` / `Noto Sans Gujarati` / regional Indic families, risking glyph fallback issues for Indian languages and `₹`.
   - QR SVG uses a 1-module border instead of a standard quiet zone, and Code128 SVG lacks explicit leading/trailing quiet-zone padding in its `viewBox`.

---

## 4. Phase 7 Implementation Plan

1. **Harden `backend/app/document_engine/barcode_qr.py`**: Add scanner-grade quiet zones (`border=2` for QR, leading/trailing quiet padding in Code128 `viewBox`, monospace caption font stack).
2. **Harden `backend/app/document_engine/html_renderer.py`**:
   - Support all Designer & compat element types (`heading`, `subheading`, `paragraph`, `label`, `custom_text`, `dynamic_text`, `header`, `footer`, `page_number`, `company_logo`, `image`, `business_*`, `customer_*`, `invoice_*`, `product_table`, `items_table`, `repeating_table`, `quantity`, `unit_price`, `subtotal`, `discount`, `cgst`, `sgst`, `igst`, `tax_total`, `grand_total`, `amount_in_words`, `payment_details`, `terms_and_conditions`, `qr_code`, `barcode`, `signature`, `rectangle`, `border`, `line`, `divider`).
   - Support **hybrid pagination**: preserve exact fixed-mm layout for non-overflowing single/multi-page templates while automatically switching overflowing pages (long product tables, long repeating sections, long wrapped text blocks) into flow mode with `@page` continuation margins, repeating `<thead>` headers, `break-inside: avoid` rows, in-flow trailing totals/signatures, and `@bottom-right` `Page X of Y` numbering.
   - Honor `is_preview` strictly so real snapshots never inject sample/placeholder business defaults.
   - Fix `signature` caption parity (`el.content` bindings + fallback `el.label`).
   - Embed comprehensive offline Unicode & Indian-language font fallback stacks (`Noto Sans`, `Noto Sans Devanagari`, `Noto Sans Gujarati`, Tamil/Telugu/Kannada/Malayalam/Bengali/Gurmukhi, `DejaVu Sans`, `JetBrains Mono`).
3. **Update `src/components/DocumentPreviewRenderer.jsx`**:
   - Match `product_table` columns (`GST%` + `Tax`), remove `maxHeight`/`overflow-hidden` clipping on tables, support `footer`/`page_number`/`props` compat elements, and align Unicode font fallback chain.
4. **Harden `backend/app/pdf/playwright_renderer.py`**:
   - Enforce bounded concurrency (per-loop `asyncio.Semaphore`), input HTML size cap, Playwright step timeouts + `asyncio.wait_for` timeout protection, outbound network request interception/blocking (`http://`/`https://` aborted), clean `page`/`browser` teardown, and structured `PDFRenderError` / `PDFRenderTimeoutError` exceptions.
5. **Harden `backend/app/services/document_service.py`, `template_service.py`, and `documents.py`**:
   - Scan `document_elements` in `collect_attachment_data_uris` as well as `customFields` and `business`, strictly scoped by `organization_id`.
   - Enforce Draft cache freshness (`file_rec.created_at >= doc_obj.updated_at`) and cross-org `404` isolation on `download_document_bytes`.
   - Pass `is_preview=True` in `template_service.render_template_preview_html` and `is_preview=False` in `document_service.render_and_store_document`.
   - Map `PDFRenderTimeoutError` -> `504` and `PDFRenderError` -> `502` cleanly in the API layer.
6. **Add Phase 7 Automated Tests (`backend/app/tests/test_phase7_document_engine.py`)**:
   - Inspect real generated PDF binaries with `pypdf` (`MediaBox` dimensions in mm, page count, embedded text extraction) across `A4`, `A5`, `THERMAL_58`, `THERMAL_80`, `CUSTOM`, all Designer elements, multi-page tables (45+ items), repeating sections, long text wrapping, Devanagari/Gujarati + `₹` Unicode rendering, org-scoped logo/signature/image assets + missing asset handling, snapshot reproducibility + Draft cache invalidation, authorization/cross-org isolation, concurrent PDF generation, and timeout/failure error handling.
