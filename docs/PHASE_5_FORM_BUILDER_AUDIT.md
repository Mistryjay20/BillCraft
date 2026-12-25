# BillCraft — Phase 5: Advanced Dynamic Form Builder Audit

## 1. Objective & Scope
Audit existing Form Builder components, schema definitions, dynamic renderer, document/invoice binding resolution, file/signature storage, and backend validation before implementing Phase 5 upgrades.

- **Document Designer vs. Form Builder Separation**: Verified `TemplateDesignerPage.jsx` cleanly separates `FormDesignWorkspace` (`mode === 'form'`) from `DocumentDesignWorkspace` (`mode === 'document'`) and `DataBindingPanel` (`mode === 'bindings'`). `CreateInvoicePage.jsx` and `CreateQuotationPage.jsx` consume `DynamicFormRenderer` only for interactive form data collection (Step 2 / custom fields) and must not be redesigned.

---

## 2. Existing Working Functionality

1. **Form Toolkit & Builder Store (`src/modules/form-builder/formToolkit.js`, `src/stores/useBuilderStore.js`)**:
   - Categories (`basic`, `layout`, `advanced`) define core types (`text`, `textarea`, `number`, `email`, `phone`, `url`, `password`, `dropdown`, `multiselect`, `checkbox`, `checkbox_group`, `radio`, `radio_group`, `date`, `time`, `datetime`, `file_upload`, `switch`, `section`, `repeating_section`, `conditional_section`, `calculated`, `dynamic_dropdown`, `customer_selector`, `product_selector`, `address`, `signature_field`, `qr_field`, `barcode_field`).
   - `useBuilderStore` already provides undo/redo history snapshots (`past`/`future`), `addFormField`, `addChildFormField`, `updateFormField` (recursive), `duplicateFormField` (top-level + 1-level child), `deleteFormField` (recursive), and unique `fieldId` collision prevention.

2. **Schema & Binding Parity (`shared/templateSchema.js`, `backend/app/document_engine/schema_engine.py`)**:
   - Both JS and Python implement `validateSafeFormula` (recursive-descent parser, no `eval`/`exec`), `detectCalculatedCycles` (DFS topological sort & cycle rejection), `evaluateAllCalculatedFields`, `resolveBoundCustomValues`, and `validateTemplateSchema`.
   - Prototype/dunder key blocking (`__proto__`, `constructor`, `prototype`, etc.) and `<script>`/XSS sanitization checks exist on document elements.
   - `html_renderer.py` already handles `_resolve_image_data_uri` with `/api/v1/files/{id}` hooks, `_render_repeating_table`, and `signature` image rendering.

3. **Reusable UI Primitives**:
   - `src/components/ui/SignaturePad.jsx`: Supports `draw` / `type` / `both` modes, `onUploadSignature` callback, and `AuthStorageImage` preview.
   - `src/components/ui/SearchableSelect.jsx`: Keyboard-accessible search dropdown supporting `{ value, label, sublabel, badge }` options.
   - `src/components/ui/AuthStorageImage.jsx`: Fetches `/api/v1/files/...` blobs using `fetchAuthorizedFileBlob` from `src/services/api.js`.

4. **Template Versioning & Document Workflows**:
   - Templates store immutable `TemplateVersion` rows (`form_fields_json`, `document_elements_json`, `bindings_json`).
   - Invoices and Quotations pin `template_version_id` and snapshot custom fields cleanly.

---

## 3. Incomplete Functionality & Gaps Found

### Gap 1 — Missing Authenticated File Upload / Download Backend Endpoints & Client Helpers
- `AuthStorageImage.jsx` imports `fetchAuthorizedFileBlob` from `src/services/api.js`, which is **currently missing** from `src/services/api.js`.
- `backend/app/api/v1/` has **no `files.py` router** for authenticated multipart file upload (`POST /api/v1/files/upload`), signature upload (`POST /api/v1/files/signature`), or tenant-isolated retrieval (`GET /api/v1/files/{file_id}`).
- `DynamicFormRenderer.jsx` currently handles `file_upload` by storing only `e.target.files?.[0]?.name` string (no real file persistence), and renders `signature_field` as a plain `<Input type="text">` instead of `<SignaturePad>` wired to real authenticated uploads.
- `document_service.py` and `template_service.py` do not yet pass `attachment_data_uris` (hydrated from storage for `/api/v1/files/{file_id}` references in `customFields`) into `render_document_html()`, so uploaded signature images in custom form fields won't embed in Playwright PDFs yet.

### Gap 2 — `DynamicFormRenderer.jsx` Incomplete Runtime Capabilities
- `repeating_section`, `section`, and `conditional_section` render only static placeholder cards (`DynamicFormRenderer.jsx:122-129`) instead of interactive nested children or repeating add/remove row tables with `minItems`/`maxItems` and per-row calculated fields.
- `customer_selector` and `product_selector` render plain `<Select>` storing display names instead of `<SearchableSelect>` storing stable record **IDs** (`c.id`, `p.id`) expected by `resolveBoundCustomValues`.
- Ignores `field.readOnly`, `helpText` vs `hint`, dependent dropdown options (`dependentOptions`), and compound `AND`/`OR` + `show`/`hide` conditional visibility rules.
- `validateFormValues` validates only top-level fields — skipping nested children inside `section`/`conditional_section`, repeating group row bounds (`minItems`/`maxItems`), per-row fields, file size/type checks, and `calculated` fields.

### Gap 3 — `FormDesignWorkspace.jsx` & `FormPropertiesInspector.jsx` Limitations
- `FormPropertiesInspector.jsx` only searches top-level `formFields` (`formFields.find(...)`), making nested fields inside `section`/`conditional_section` uneditable, and lacks a sub-field editor for `repeating_section.itemFields`.
- Missing controls for: `helpText` (description), `readOnly`, file upload rules (`accept`, `maxSizeMb`), `signatureMode` (`draw`/`type`/`both`), repeating section config (`addButtonLabel`, `minItems`, `maxItems`, sub-fields CRUD), calculated formula validation feedback + available `fieldId` hints, multi-condition `AND`/`OR` + `show`/`hide` conditional rule builder with invalid/circular reference warnings, and dependent dropdown options.
- Shows irrelevant appearance/placeholder inputs on layout-only containers, dividers, spacers, checkboxes, and calculated fields.
- `FormDesignWorkspace.jsx` does not render nested children inside `section` / `conditional_section` cards, does not allow adding/reordering child fields inside sections, lacks `readOnly` viewer handling, and its Test Form mode doesn't pass master data `customers`/`products` or real file/signature uploaders.

### Gap 4 — Backend Schema Validation, Conditional Logic & Decimal Precision
- `evaluate_safe_formula` and `evaluate_all_calculated_fields` in `backend/app/document_engine/schema_engine.py` currently use Python `float` rather than `decimal.Decimal` (violating Decimal-safe backend calculation requirements).
- `evaluateVisibilityRule` / `evaluate_visibility_rule` only support single-condition rules (`{ fieldId, operator, value }`), lacking `action: 'show' | 'hide'`, `logicMode: 'and' | 'or'`, `conditions: [...]`, dependent options resolution, and circular conditional reference detection.
- `validate_template_schema` checks calculated formula cycles and `fieldId` uniqueness, but does not yet validate conditional visibility cycles / missing target `fieldId`s, `min > max` / `minLength > maxLength` / `minItems > maxItems` bounds, `options` non-empty / XSS safety in `formFields` (`label`, `placeholder`, `helpText`, `options`, `defaultValue`), or `repeating_section` global ID collisions if needed.
- `billing_service.py` does not yet validate submitted `customFields` values against the selected template's `formFields` schema when creating/updating invoices or quotations, and does not pass active org `customers`/`products` into `resolve_bound_custom_values` so master-data selector IDs resolve to display names in snapshots & PDFs.

---

## 4. Proposed Implementation Plan

1. **Backend Authenticated File & Signature Storage (`backend/app/api/v1/files.py`, `document_repo.py`, `document_service.py`, `validation_service.py`, `router.py`)**:
   - Reuse existing `DocumentFile` table (`document_kind` `"form_upload"` / `"signature"`, `document_id = file_uuid`) to maintain exact 21-table Alembic schema parity while persisting full file metadata in PostgreSQL.
   - Add `POST /api/v1/files/upload` (multipart `UploadFile`, MIME & extension allowlist, size limit 5MB, org-scoped storage key via `get_storage()`), `POST /api/v1/files/signature` (base64 PNG/JPEG/WEBP or multipart upload), and `GET /api/v1/files/{file_id}` (authenticated, org-isolated, `X-Content-Type-Options: nosniff`).
   - Update `document_service.py` and `template_service.py` to hydrate `/api/v1/files/{fileId}` references from `customFields` into `attachment_data_uris` before calling `render_document_html` so uploaded signature images render inside Playwright PDFs.

2. **Shared & Backend Schema Engine Upgrade (`shared/templateSchema.js`, `backend/app/document_engine/schema_engine.py`, `billing_service.py`)**:
   - Upgrade `evaluate_safe_formula` in Python to `decimal.Decimal` arithmetic (`ROUND_HALF_UP`).
   - Add compound conditional visibility (`action: 'show' | 'hide'`, `logicMode: 'and' | 'or'`, `conditions: [...]`) backward-compatible with legacy single `{ fieldId, operator, value }`, plus `detectConditionalCycles` / `detect_conditional_cycles` and `resolveDependentOptions`.
   - Extend `validateTemplateSchema` / `validate_template_schema` to verify conditional target existence, conditional dependency cycles, numeric/length/repeating bounds (`min <= max`), and XSS sanitization across `formFields`.
   - Add `validate_submitted_form_values` in `schema_engine.py` and enforce it in `billing_service.py` (`create_invoice`, `update_invoice`, `create_quotation`) while passing org customers & products into `resolve_bound_custom_values`.

3. **Frontend API, Builder & Dynamic Renderer Upgrade**:
   - `src/services/api.js`: Export `uploadFormFile`, `uploadSignatureDataUrl`, and `fetchAuthorizedFileBlob`.
   - `src/modules/form-builder/formToolkit.js`: Ensure every required Basic, Choice, and Advanced field type has clean defaults (`helpText`, `readOnly`, compound-ready `visibilityRule`, etc.).
   - `src/stores/useBuilderStore.js`: Support reordering children inside `section` / `conditional_section` and recursive `findFormFieldById`.
   - `src/modules/form-builder/FormDesignWorkspace.jsx`: Render nested children inside `section` & `conditional_section` with add/reorder/delete/duplicate, clean card indicators, `readOnly` support, and full Test Form mode with master data & real upload handlers.
   - `src/modules/form-builder/FormPropertiesInspector.jsx`: Type-aware inspector (no irrelevant controls), `helpText`, `readOnly`, repeating group `itemFields` sub-editor, calculated formula syntax & dependency validator, multi-condition AND/OR Show/Hide builder, dependent options editor.
   - `src/modules/form-builder/DynamicFormRenderer.jsx`: Full runtime rendering & validation for all field types including real file uploads, `SignaturePad`, `repeating_section` add/remove/calculated rows, nested `section` / `conditional_section`, and `SearchableSelect` ID-based customer/product selectors.

4. **Verification**:
   - Add comprehensive PostgreSQL-backed `backend/app/tests/test_phase5_form_builder.py`.
   - Run full `pytest -v`, `npm run test:api`, `compile_applet`, `lint_applet`, and live Uvicorn + PostgreSQL smoke verification.
