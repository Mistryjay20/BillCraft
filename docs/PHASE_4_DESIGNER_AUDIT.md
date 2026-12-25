# BillCraft — Phase 4 Document Template Designer Audit

**Phase**: 4 — Professional Document Template Designer  
**Audit Date**: 2026-11-14  
**Scope**: Dedicated template management dashboard, drag-and-drop Konva Document Canvas, Element Toolkit, Properties & Layers Inspector, Data Binding & Preview parity, FastAPI + PostgreSQL persistence, versioning, RBAC, and HTML/Playwright PDF rendering.

---

## 1. Existing Working Functionality

1. **Dedicated Designer Routing & Workflow Isolation (`src/App.jsx`, `CreateInvoicePage.jsx`)**
   - Template Designer is cleanly separated at `/templates` (`TemplatesPage.jsx`) and `/templates/:id/design` (`TemplateDesignerPage.jsx`).
   - Invoice creation (`CreateInvoicePage.jsx`) strictly consumes templates without exposing any drag-and-drop designer canvas.

2. **Database Persistence & Versioning (`backend/app/models/entities.py`, `template_repo.py`, `template_service.py`)**
   - `templates` and `template_versions` tables store canonical JSONB payloads (`paper_config_json`, `form_fields_json`, `document_elements_json`, `bindings_json`, `styling_json`).
   - Creating/updating creates immutable `TemplateVersion` rows with `version_number` increments (`1, 2, ...`), `created_by`, and audit log entries.
   - Duplication (`POST /templates/{id}/duplicate`), archiving (`PUT /templates/{id}` `{ archive: true/false }`), and safe delete (`DELETE /templates/{id}` — archives when referenced by invoices/quotations, hard-deletes when unreferenced) work with organization scoping.
   - RBAC enforces `Owner`/`Admin`/`Staff` for write/duplicate, `Owner`/`Admin` for delete, and allows `Viewer` read access.

3. **Canonical mm Coordinate & Paper System (`shared/paperSizes.js`, `html_renderer.py`, `playwright_renderer.py`)**
   - `PAPER_PRESETS` defines A4, A5, Thermal 58mm, Thermal 80mm, and Custom dimensions in millimeters (`mm`).
   - Konva canvas (`DocumentDesignWorkspace.jsx`), live preview (`DocumentPreviewRenderer.jsx`), and Playwright PDF (`html_renderer.py` + `playwright_renderer.py`) all operate in physical `mm` units and support multi-page documents (`@page`, `break-after: page`).

4. **Safe Binding & Formula Engine (`shared/templateSchema.js`, `backend/app/document_engine/schema_engine.py`)**
   - Recursive-descent formula parser & evaluator with zero `eval`/`exec`, circular dependency detection, and prototype/dunder key protection (`FORBIDDEN_KEYS`).
   - QR (`segno`) and Code128B (`barcode_qr.py`) SVGs render purely server-side without network calls, matching client `qrcode` + `JsBarcode` previews.

---

## 2. Incomplete Functionality

1. **System Bindings & Master Data Parity (`shared/templateSchema.js`, `schema_engine.py`)**
   - `SYSTEM_BINDINGS` and `SYSTEM_BINDING_KEYS` only declare 27 keys and omit Phase 3 Business Profile, Customer, Payment, and Tax keys already stored in PostgreSQL and invoice snapshots (`business_legal_name`, `business_trade_name`, `business_type`, `business_city`, `business_state`, `business_state_code`, `business_pincode`, `business_website`, `business_pan`, `business_bank_details`, `business_upi`, `authorized_signatory_name`, `authorized_signatory_designation`, `authorized_signatory_signature`, `customer_pan`, `customer_state`, `customer_state_code`, `customer_email`, `payment_details`, `tax_total`, `round_off`).
   - `html_renderer.py` & `DocumentPreviewRenderer.jsx` omit several of these keys (`business_upi`, `customer_email`, `payment_details`, `tax_total`, `round_off`).

2. **Properties Panel Relevance & Completeness (`DocumentPropertiesInspector.jsx`)**
   - Currently renders typography, background, and border inputs for **every** element type, showing irrelevant font controls on dividers/lines, shapes, images, QR codes, barcodes, and product tables.
   - Missing controls: editable Element Name (`label`), Font Family, Border Width, Border Radius, Padding, Margin, Visibility toggle in Inspector, explicit Transparent background option, Line/Divider stroke width & style (`solid`/`dashed`), Product Table border/header/column options, and Image URL / local image upload + `objectFit`.

3. **Document Canvas & Multi-Select Ergonomics (`DocumentDesignWorkspace.jsx`, `useBuilderStore.js`)**
   - `snapToGrid` applies on drag end, but resize (`handleTransformEnd`) does not snap to grid or clamp inside page bounds.
   - Alignment guides only inspect sibling left/top edges and horizontal page center; missing right edge, bottom edge, vertical page center, and element center alignments.
   - Missing Zoom-to-Fit control, explicit front/back/align actions, and visual preview of font family, dashed dividers, and signature placeholder line on Konva canvas.

4. **Layers Panel Controls (`DocumentPropertiesInspector.jsx`)**
   - Supports layer up/down, lock/unlock, show/hide, and click selection, but lacks direct layer **Delete**, **Bring to Front / Send to Back**, and inline **Rename** controls.

5. **Preview vs PDF Rendering Fidelity (`DocumentPreviewRenderer.jsx` vs `html_renderer.py`)**
   - Element-level `style.fontFamily`, `margin`, `borderWidth`/`borderColor` (when background is transparent), dashed divider lines (`strokeStyle`), and `signature` image + signatory designation do not render uniformly across Canvas, `DocumentPreviewRenderer`, and `html_renderer.py`.
   - `TemplateDesignerPage.jsx` lacks an inline **Preview PDF / Export Sample PDF** action powered by the FastAPI Playwright engine and uses a fixed toolbar name field without editing template `description`, `documentType`, or paper margins (`marginTopMm`/`marginRightMm`/`marginBottomMm`/`marginLeftMm`).

---

## 3. Missing Functionality

1. **Missing Document Toolkit Elements (`documentToolkit.js`)**
   - Missing dedicated toolkit items for: `business_pan` (PAN), `business_bank_details` (Bank Details), `business_upi` (UPI ID), `payment_details` (Payment Details summary), and `authorized_signatory` (Signatory Name & Designation).

2. **Backend Template JSON & Security Validation (`schema_engine.py`, `template_service.py`)**
   - `validate_template_schema` checks form fields & formulas, but does **not** validate:
     - Allowed `documentType` values.
     - Valid finite `paperConfig` dimensions (`widthMm`, `heightMm`) and non-negative margins.
     - Valid `documentElements` structure (numeric finite coordinates/dimensions, `page >= 1`, valid element types).
     - Unsafe HTML / XSS payloads (`<script`, `javascript:`, `vbscript:`, `on*=`) inside element `content`, `label`, `style`, or image `src` URLs.
   - Missing backend version restore (`POST /templates/{id}/versions/{versionNumber}/restore`) and designer sample PDF/HTML preview endpoint (`POST /templates/preview-pdf` and `POST /templates/preview-html`) using realistic business/sample invoice data for end-to-end visual verification.

3. **Frontend RBAC Guards on Template Actions (`TemplatesPage.jsx`, `TemplateDesignerPage.jsx`)**
   - `Viewer` role users should see read-only views (create/edit/duplicate/archive/delete/save actions disabled or hidden appropriately while preserving view/preview).

4. **Status Display Consistency (`TemplatesPage.jsx`)**
   - Archive status indicator should use clean UI status presentation (`Active` / `Archived` via `StatusLabel`), and filterable status tabs/select should make active/archived management explicit.

---

## 4. Proposed Implementation Steps

1. **Step 1 — Shared Schema, Toolkit & Backend Validation Parity**
   - Expand `SYSTEM_BINDINGS` (`shared/templateSchema.js`) and `SYSTEM_BINDING_KEYS` (`schema_engine.py`) with all Business, Customer, Tax, Payment, and Signatory keys.
   - Upgrade `validate_template_schema` in `schema_engine.py` (and `templateSchema.js`) to validate `documentType`, `paperConfig` bounds/margins, `documentElements` geometry, and block unsafe HTML/script/URI injections (`<script`, `javascript:`, inline `on*` handlers).
   - Add `POST /templates/{id}/versions/{versionNumber}/restore` and `POST /templates/preview-pdf` (plus HTML helper) in `templates.py` & `template_service.py` using `html_renderer.py` + `playwright_renderer.py` with org's real `BusinessProfile` + sample invoice snapshot.
   - Keep zero breaking changes to Phase 1–3 endpoints and schema contracts (zero DB migrations needed — existing JSONB columns support all additions).

2. **Step 2 — Synchronize HTML/PDF & Live Preview Renderers**
   - Update `backend/app/document_engine/html_renderer.py` and `src/components/DocumentPreviewRenderer.jsx` so both render:
     - All new system bindings (`business_pan`, `business_bank_details`, `business_upi`, `payment_details`, `tax_total`, `round_off`, `authorized_signatory_*`, `customer_email`, `customer_pan`, `customer_state`, etc.).
     - Consistent element `fontFamily`, `padding`, `marginTop/Bottom/Left/Right` (or `margin`), `borderWidth`/`borderColor`/`borderRadius` even when background is `transparent`, `strokeStyle` (`solid`/`dashed`) for dividers/lines, `objectFit` (`contain`/`cover`) for images/logos, signature image + caption, and configurable `product_table` columns (`showHsn`, `showTax`, `showDiscount`, `showUnit`) & thermal compact behavior.

3. **Step 3 — Upgrade Designer Store, Toolkit, Canvas, Properties & Layers**
   - Expand `documentToolkit.js` with `business_pan`, `business_bank_details`, `business_upi`, `payment_details`, and `authorized_signatory`.
   - Enhance `useBuilderStore.js` with `bringToFront`, `sendToBack`, `alignSelectedElements`, multi-select `updateSelectedElements`, and dirty/history correctness for metadata (`description`, `documentType`, `paperConfig`).
   - Enhance `DocumentDesignWorkspace.jsx` with right/bottom/center alignment guides, resize grid snapping, Zoom-to-Fit, multi-element alignment bar, and faithful Konva previews (`fontFamily`, dashed lines, border styles, signature separator line, image/logo data URL previews).
   - Overhaul `DocumentPropertiesInspector.jsx` into a strictly type-aware Inspector (no irrelevant font controls on non-text elements; full typography/box/element-specific settings; transparent background toggle) and complete Layers Panel (Up/Down/Front/Back, inline rename, Show/Hide, Lock/Unlock, Delete).
   - Enhance `TemplateDesignerPage.jsx` & `TemplatesPage.jsx` with paper margin controls, template description/document type editing, Sample PDF export/preview button powered by FastAPI Playwright, Version Restore action, and RBAC read-only handling for `Viewer`.

4. **Step 4 — Verification & Regression Testing**
   - Add `backend/app/tests/test_phase4_document_designer.py` verifying CRUD, duplication, archive/restore, version history & restore, RBAC & org isolation, schema/element validation & XSS prevention, HTML & Playwright PDF parity (typography, borders, QR, barcode, thermal 58mm/80mm, custom dimensions, multi-page PDF count), and regression across Phases 1–3.
   - Run full `pytest`, `npm run test:api`, `npm run build`, live server Playwright PDF smoke check, `compile_applet`, and `lint_applet`.
