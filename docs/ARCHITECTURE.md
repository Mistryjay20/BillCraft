# BillCraft Architecture Specification

## 1. Modular Monolith & Layer Separation
BillCraft enforces strict boundaries across presentation, domain computation, persistence, and rendering:
- **Presentation Layer (`/src`)**: React 19 SPA communicating exclusively over `/api/v1/*` with JWT Bearer authentication and `X-Organization-Id` workspace headers.
- **Shared Canonical Schema (`/shared`)**: Defines physical paper dimensions (`mm`), binding registries, template validation, and AST-based safe expression evaluation (`evaluateSafeFormula` — zero `eval()` or `new Function()`).
- **Domain & Persistence Layer (`/backend` + `/server`)**: Multi-tenant database schema (20 tables) enforcing organization scoping, RBAC checks, transactional document numbering, integer-paise/Decimal GST calculations, and audit logging.

---

## 2. Visual Form Builder & Document Designer Bridge

BillCraft connects two distinct design modes through a shared data-binding contract:

1. **Form Design Mode (`dnd-kit`)**:
   - Constructs structured input forms across Basic, Layout, and Advanced components (Calculated Field, Conditional Section, Dynamic Dropdown, Customer Selector, Product Selector, Signature, QR, Barcode).
   - Every form field defines a unique `fieldId` and optional `bindingKey`.
2. **Document Design Mode (`react-konva`)**:
   - Uses **canonical physical millimeters (`mm`)** (`x`, `y`, `width`, `height`, `padding`, `fontSize` in `pt`) rather than viewport pixels so browser preview (`96 DPI`), Konva canvas, and PDF output share identical proportions.
   - Supports `A4` (`210×297 mm`), `A5` (`148×210 mm`), `Thermal 58mm` (`58×200 mm`), `Thermal 80mm` (`80×220 mm`), and custom sizes.
   - Includes grid snapping, alignment guides, multi-select, copy/paste, undo/redo history, layer visibility/locking, and multi-page elements.
3. **Binding & Validation Engine**:
   - Elements bind via `bindingKey` or `{{token}}` placeholders (e.g., `{{business_name}}`, `{{customer_gstin}}`, `{{grand_total}}`, or custom `{{vehicle_number}}`).
   - Saving validates against duplicate `fieldId`s and surfaces warnings for unbound `{{variables}}`.

---

## 3. GST & Non-GST Financial Engine
- All monetary computations execute authoritatively on the backend (integer paise in Node.js, `Decimal` `ROUND_HALF_UP` in Python).
- **Tax-Exclusive & Tax-Inclusive**: Supports reverse tax extraction (`base = total / (1 + gstRate / 100)`) per line item.
- **Intra-state vs Inter-state**: Compares supplier `business_profiles.state` against `place_of_supply` (case-insensitive):
  - Same state -> splits GST equally into `CGST` + `SGST`.
  - Different state -> applies full `IGST`.
  - Non-GST document -> zeroes tax columns cleanly.
- **Indian Currency Formatting**: Produces `lakhs`/`crores` grouping and Indian Rupee amount-in-words (`Rupees ... Only`).

---

## 4. Document Immutability & Snapshot Integrity
- Templates are versioned (`template_versions`). Editing a template creates `version_number + 1`.
- Creating an invoice/quotation links to the exact `template_version_id` and freezes a full `snapshot_json` (business profile, customer billing snapshot, line items, GST breakdowns, custom fields).
- Once an invoice transitions to `Issued`, `PUT /invoices/:id` returns `409 Conflict` to preserve accounting audit trails.
