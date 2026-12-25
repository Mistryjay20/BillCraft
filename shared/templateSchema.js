/**
 * Shared Template JSON Schema, System Binding Variables, Safe Formula Graph & Template Engine.
 * Never evaluates unrestricted JavaScript expressions inside templates.
 */

export const SYSTEM_BINDINGS = [
  { key: 'business_name', label: 'Business Name', category: 'Business', sample: 'Shree Enterprises' },
  { key: 'business_legal_name', label: 'Legal Business Name', category: 'Business', sample: 'Shree Enterprises Pvt Ltd' },
  { key: 'business_trade_name', label: 'Trade Name', category: 'Business', sample: 'Shree Enterprises' },
  { key: 'business_type', label: 'Business Type', category: 'Business', sample: 'Private Limited' },
  { key: 'business_address', label: 'Business Address', category: 'Business', sample: '402 Textile Market, Ring Road, Surat, Gujarat 395002' },
  { key: 'business_city', label: 'Business City', category: 'Business', sample: 'Surat' },
  { key: 'business_state', label: 'Business State', category: 'Business', sample: 'Gujarat' },
  { key: 'business_state_code', label: 'Business State Code', category: 'Business', sample: '24' },
  { key: 'business_pincode', label: 'Business PIN Code', category: 'Business', sample: '395002' },
  { key: 'business_phone', label: 'Business Phone', category: 'Business', sample: '+91 98250 11223' },
  { key: 'business_email', label: 'Business Email', category: 'Business', sample: 'billing@shreeenterprises.in' },
  { key: 'business_website', label: 'Business Website', category: 'Business', sample: 'https://shreeenterprises.in' },
  { key: 'business_gstin', label: 'Business GSTIN', category: 'Business', sample: '24AABCS1429B1Z5 (Demo)' },
  { key: 'business_pan', label: 'Business PAN', category: 'Business', sample: 'AABCS1429B' },
  { key: 'business_bank_details', label: 'Bank Account Details', category: 'Business', sample: 'HDFC Bank · A/C 50200012345678 · IFSC HDFC0000123' },
  { key: 'business_upi', label: 'Business UPI ID', category: 'Business', sample: 'shreeenterprises@hdfcbank' },
  { key: 'business_logo', label: 'Company Logo URL', category: 'Business', sample: '/src/assets/images/shree_enterprises_logo_1794545384963.jpg' },
  { key: 'authorized_signatory_name', label: 'Signatory Name', category: 'Business', sample: 'Rajesh Patel' },
  { key: 'authorized_signatory_designation', label: 'Signatory Designation', category: 'Business', sample: 'Managing Partner' },
  { key: 'authorized_signatory_signature', label: 'Signatory Signature Image', category: 'Business', sample: '' },
  { key: 'customer_name', label: 'Customer Name', category: 'Customer', sample: 'Patel Traders' },
  { key: 'customer_address', label: 'Customer Address', category: 'Customer', sample: '14 Market Yard, Navsari, Gujarat 396445' },
  { key: 'customer_phone', label: 'Customer Phone', category: 'Customer', sample: '+91 98791 44556' },
  { key: 'customer_email', label: 'Customer Email', category: 'Customer', sample: 'accounts@pateltraders.in' },
  { key: 'customer_gstin', label: 'Customer GSTIN', category: 'Customer', sample: '24AAACP1092D1Z9 (Demo)' },
  { key: 'customer_pan', label: 'Customer PAN', category: 'Customer', sample: 'AAACP1092D' },
  { key: 'customer_state', label: 'Customer State', category: 'Customer', sample: 'Gujarat' },
  { key: 'customer_state_code', label: 'Customer State Code', category: 'Customer', sample: '24' },
  { key: 'invoice_number', label: 'Document Number', category: 'Invoice', sample: 'INV-2026-0001' },
  { key: 'invoice_date', label: 'Issue Date', category: 'Invoice', sample: '12 Nov 2026' },
  { key: 'due_date', label: 'Due / Valid Until Date', category: 'Invoice', sample: '27 Nov 2026' },
  { key: 'reference_number', label: 'Reference / PO Number', category: 'Invoice', sample: 'PO-2026-884' },
  { key: 'payment_mode', label: 'Payment Mode', category: 'Invoice', sample: 'NEFT / UPI' },
  { key: 'payment_details', label: 'Payment & Bank Summary', category: 'Invoice', sample: 'Mode: NEFT / UPI · UPI: shreeenterprises@hdfcbank' },
  { key: 'place_of_supply', label: 'Place of Supply', category: 'Invoice', sample: 'Gujarat (24)' },
  { key: 'items_table', label: 'Product Line Items Table', category: 'Financial', sample: '[Line Items Table]' },
  { key: 'subtotal', label: 'Subtotal', category: 'Financial', sample: '₹10,000.00' },
  { key: 'discount', label: 'Total Discount', category: 'Financial', sample: '₹0.00' },
  { key: 'cgst', label: 'CGST', category: 'Financial', sample: '₹900.00' },
  { key: 'sgst', label: 'SGST', category: 'Financial', sample: '₹900.00' },
  { key: 'igst', label: 'IGST', category: 'Financial', sample: '₹0.00' },
  { key: 'tax_total', label: 'Total Tax (GST)', category: 'Financial', sample: '₹1,800.00' },
  { key: 'round_off', label: 'Round Off', category: 'Financial', sample: '₹0.00' },
  { key: 'grand_total', label: 'Grand Total', category: 'Financial', sample: '₹11,800.00' },
  { key: 'amount_in_words', label: 'Amount in Words', category: 'Financial', sample: 'Rupees Eleven Thousand Eight Hundred Only' },
  { key: 'terms_and_conditions', label: 'Terms & Conditions', category: 'Visual', sample: 'Goods once sold will not be taken back. Subject to Surat jurisdiction.' },
  { key: 'quotation_body_content', label: 'Quotation Body Content', category: 'Quotation', sample: '# Project Scope\nWebsite development and deployment\n- Responsive design\n- 3 months of support' },
  { key: 'qr_payload', label: 'Payment UPI / Verify QR', category: 'Visual', sample: 'upi://pay?pa=shreeenterprises@upi&pn=ShreeEnterprises&am=11800.00&cu=INR' },
  { key: 'barcode_value', label: 'Document Barcode', category: 'Visual', sample: 'INV-2026-0001' },
];

export const DOCUMENT_TYPES = [
  { id: 'gst_invoice', label: 'GST Invoice' },
  { id: 'non_gst_invoice', label: 'Non-GST Invoice' },
  { id: 'retail_bill', label: 'Retail Bill' },
  { id: 'service_invoice', label: 'Service Invoice' },
  { id: 'quotation', label: 'Quotation' },
  { id: 'payment_receipt', label: 'Payment Receipt' },
];

export const DESIGNER_FONT_FAMILIES = [
  'Plus Jakarta Sans',
  'DM Sans',
  'Public Sans',
  'JetBrains Mono',
  'Georgia',
  'Arial',
];

const UNSAFE_HTML_RE = /<\s*script\b|javascript\s*:|vbscript\s*:|on[a-z]+\s*=|<\s*iframe\b/i;

const FORBIDDEN_KEYS = new Set(['__proto__', 'constructor', 'prototype']);

export const LAYOUT_ONLY_FIELD_TYPES = new Set([
  'divider',
  'spacer',
  'container',
  'section',
  'columns',
  'row',
  'card',
  'tabs',
]);

export function extractBindingTokens(text) {
  if (typeof text !== 'string') return [];
  const matches = [];
  const regex = /\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g;
  let m;
  while ((m = regex.exec(text)) !== null) {
    if (!FORBIDDEN_KEYS.has(m[1])) {
      matches.push(m[1]);
    }
  }
  return Array.from(new Set(matches));
}

export function resolveTextBindings(templateStr, context = {}) {
  if (typeof templateStr !== 'string') return '';
  return templateStr.replace(/\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g, (_, key) => {
    if (FORBIDDEN_KEYS.has(key)) return '';
    if (Object.prototype.hasOwnProperty.call(context, key) && context[key] !== undefined && context[key] !== null) {
      return String(context[key]);
    }
    return `{{${key}}}`;
  });
}

/**
 * Extracts all variable identifiers referenced inside an arithmetic formula.
 */
export function extractFormulaIdentifiers(formula) {
  if (typeof formula !== 'string') return [];
  const matches = formula.match(/[a-zA-Z_][a-zA-Z0-9_]*/g) || [];
  return Array.from(new Set(matches.filter((id) => !FORBIDDEN_KEYS.has(id))));
}

/**
 * Validates formula syntax safely without eval.
 * @param {string} formula
 * @param {Set<string>|string[]|null} [knownIdentifiers]
 * @returns {{ valid: boolean, error: string | null, identifiers: string[], unknownIdentifiers: string[] }}
 */
export function validateSafeFormula(formula, knownIdentifiers = null) {
  if (typeof formula !== 'string' || !formula.trim()) {
    return { valid: false, error: 'Formula cannot be empty.', identifiers: [], unknownIdentifiers: [] };
  }
  const sanitized = formula.trim();
  if (/[^a-zA-Z0-9_+\-*/().\s]/.test(sanitized)) {
    return {
      valid: false,
      error: 'Formula contains unsupported characters. Use numbers, field IDs, parentheses, and + - * / only.',
      identifiers: [],
      unknownIdentifiers: [],
    };
  }
  const tokens = sanitized.match(/[a-zA-Z_][a-zA-Z0-9_]*|\d+(?:\.\d+)?|[+\-*/()]/g);
  if (!tokens || tokens.length === 0) {
    return { valid: false, error: 'Formula could not be parsed.', identifiers: [], unknownIdentifiers: [] };
  }

  for (const tok of tokens) {
    if (FORBIDDEN_KEYS.has(tok)) {
      return { valid: false, error: `Identifier "${tok}" is not allowed.`, identifiers: [], unknownIdentifiers: [] };
    }
  }

  // Grammar check: recursive descent validation
  let idx = 0;
  let syntaxError = null;
  const peek = () => tokens[idx];
  const consume = () => tokens[idx++];

  function checkExpr() {
    checkTerm();
    while (!syntaxError && (peek() === '+' || peek() === '-')) {
      consume();
      checkTerm();
    }
  }
  function checkTerm() {
    checkFactor();
    while (!syntaxError && (peek() === '*' || peek() === '/')) {
      consume();
      checkFactor();
    }
  }
  function checkFactor() {
    if (syntaxError) return;
    const tok = peek();
    if (!tok) {
      syntaxError = 'Unexpected end of formula.';
      return;
    }
    if (tok === '(') {
      consume();
      checkExpr();
      if (!syntaxError && peek() !== ')') {
        syntaxError = 'Unclosed parenthesis "(" in formula.';
        return;
      }
      if (!syntaxError) consume();
      return;
    }
    if (tok === '-' || tok === '+') {
      consume();
      checkFactor();
      return;
    }
    if (/^\d+(?:\.\d+)?$/.test(tok) || /^[a-zA-Z_][a-zA-Z0-9_]*$/.test(tok)) {
      consume();
      return;
    }
    syntaxError = `Unexpected token "${tok}" in formula.`;
  }

  checkExpr();
  if (!syntaxError && idx < tokens.length) {
    syntaxError = `Unexpected token "${tokens[idx]}" in formula.`;
  }

  const identifiers = extractFormulaIdentifiers(sanitized);
  const knownSet = knownIdentifiers instanceof Set
    ? knownIdentifiers
    : Array.isArray(knownIdentifiers)
      ? new Set(knownIdentifiers)
      : null;
  const unknownIdentifiers = knownSet ? identifiers.filter((id) => !knownSet.has(id)) : [];

  return {
    valid: !syntaxError,
    error: syntaxError,
    identifiers,
    unknownIdentifiers,
  };
}

/**
 * Safe arithmetic evaluator for Calculated Form Fields.
 * Only supports +, -, *, /, parentheses, numeric literals, and whitelisted field identifiers.
 */
export function evaluateSafeFormula(formula, values = {}) {
  if (typeof formula !== 'string' || !formula.trim()) return 0;
  const sanitized = formula.trim();
  if (/[^a-zA-Z0-9_+\-*/().\s]/.test(sanitized)) {
    return 0;
  }
  const tokens = sanitized.match(/[a-zA-Z_][a-zA-Z0-9_]*|\d+(?:\.\d+)?|[+\-*/()]/g);
  if (!tokens) return 0;

  let idx = 0;
  function peek() {
    return tokens[idx];
  }
  function consume() {
    return tokens[idx++];
  }
  function parseExpr() {
    let left = parseTerm();
    while (peek() === '+' || peek() === '-') {
      const op = consume();
      const right = parseTerm();
      left = op === '+' ? left + right : left - right;
    }
    return left;
  }
  function parseTerm() {
    let left = parseFactor();
    while (peek() === '*' || peek() === '/') {
      const op = consume();
      const right = parseFactor();
      if (op === '*') left = left * right;
      else left = right === 0 ? 0 : left / right;
    }
    return left;
  }
  function parseFactor() {
    const tok = peek();
    if (!tok) return 0;
    if (tok === '(') {
      consume();
      const val = parseExpr();
      if (peek() === ')') consume();
      return val;
    }
    if (tok === '-') {
      consume();
      return -parseFactor();
    }
    if (tok === '+') {
      consume();
      return parseFactor();
    }
    if (/^\d+(?:\.\d+)?$/.test(tok)) {
      consume();
      return parseFloat(tok);
    }
    if (/^[a-zA-Z_][a-zA-Z0-9_]*$/.test(tok)) {
      consume();
      if (FORBIDDEN_KEYS.has(tok)) return 0;
      const raw = Object.prototype.hasOwnProperty.call(values, tok) ? values[tok] : 0;
      if (typeof raw === 'boolean') return raw ? 1 : 0;
      const num = parseFloat(raw);
      return Number.isFinite(num) ? num : 0;
    }
    consume();
    return 0;
  }

  const result = parseExpr();
  return Number.isFinite(result) ? Math.round(result * 100) / 100 : 0;
}

/**
 * Flattens top-level fields and nested section children into a flat array with optional parent section metadata.
 */
export function flattenFormFields(formFields = [], parentSection = null) {
  const result = [];
  if (!Array.isArray(formFields)) return result;
  for (const field of formFields) {
    if (!field || typeof field !== 'object') continue;
    result.push({ field, parentSection });
    if (Array.isArray(field.children) && field.children.length > 0) {
      result.push(...flattenFormFields(field.children, field));
    }
  }
  return result;
}

function evalSingleCondition(cond, values = {}) {
  if (!cond || !cond.fieldId) return true;
  const current = values[cond.fieldId];
  const target = cond.value;
  const op = cond.operator || 'equals';

  const normEq = (a, b) => {
    if (typeof a === 'boolean' || typeof b === 'boolean') {
      const sa = typeof a === 'boolean' ? (a ? 'true' : 'false') : String(a ?? '').trim().toLowerCase();
      const sb = typeof b === 'boolean' ? (b ? 'true' : 'false') : String(b ?? '').trim().toLowerCase();
      return sa === sb;
    }
    return String(a ?? '') === String(b ?? '');
  };

  switch (op) {
    case 'equals':
      return normEq(current, target);
    case 'not_equals':
      return !normEq(current, target);
    case 'contains':
      if (Array.isArray(current)) {
        return current.some((x) => String(x).toLowerCase().includes(String(target ?? '').toLowerCase()));
      }
      return String(current ?? '').toLowerCase().includes(String(target ?? '').toLowerCase());
    case 'not_contains':
      if (Array.isArray(current)) {
        return current.every((x) => !String(x).toLowerCase().includes(String(target ?? '').toLowerCase()));
      }
      return !String(current ?? '').toLowerCase().includes(String(target ?? '').toLowerCase());
    case 'in': {
      const allowed = Array.isArray(target)
        ? target.map((x) => String(x).trim().toLowerCase())
        : String(target ?? '').split(',').map((s) => s.trim().toLowerCase()).filter(Boolean);
      if (Array.isArray(current)) {
        return current.some((x) => allowed.includes(String(x).trim().toLowerCase()));
      }
      return allowed.includes(String(current ?? '').trim().toLowerCase());
    }
    case 'not_empty':
      if (Array.isArray(current)) return current.length > 0;
      if (current && typeof current === 'object') return Object.values(current).some(Boolean);
      return current !== undefined && current !== null && String(current).trim() !== '';
    case 'is_empty':
      if (Array.isArray(current)) return current.length === 0;
      if (current && typeof current === 'object') return !Object.values(current).some(Boolean);
      return current === undefined || current === null || String(current).trim() === '';
    case 'greater_than':
      return Number(current || 0) > Number(target || 0);
    case 'less_than':
      return Number(current || 0) < Number(target || 0);
    case 'checked':
      return Boolean(current) === true;
    case 'unchecked':
      return Boolean(current) === false;
    default:
      return true;
  }
}

/**
 * Evaluates declarative single or compound AND/OR + show/hide conditional visibility rules.
 */
export function evaluateVisibilityRule(rule, values = {}) {
  if (!rule || typeof rule !== 'object') return true;
  const action = String(rule.action || 'show').toLowerCase();
  const logicMode = String(rule.logicMode || 'and').toLowerCase();
  const activeConditions = Array.isArray(rule.conditions) && rule.conditions.length > 0
    ? rule.conditions.filter((c) => c && c.fieldId)
    : rule.fieldId
      ? [rule]
      : [];

  if (activeConditions.length === 0) return true;
  const results = activeConditions.map((c) => evalSingleCondition(c, values));
  const matched = logicMode === 'or' ? results.some(Boolean) : results.every(Boolean);
  return action === 'hide' ? !matched : matched;
}

export function extractVisibilityDependencies(rule, dependentOptions = null) {
  const deps = [];
  if (rule && typeof rule === 'object') {
    if (Array.isArray(rule.conditions) && rule.conditions.length > 0) {
      for (const c of rule.conditions) {
        if (c?.fieldId && !deps.includes(c.fieldId)) deps.push(c.fieldId);
      }
    } else if (rule.fieldId) {
      deps.push(rule.fieldId);
    }
  }
  if (dependentOptions?.parentFieldId && !deps.includes(dependentOptions.parentFieldId)) {
    deps.push(dependentOptions.parentFieldId);
  }
  return deps;
}

export function detectConditionalCycles(formFields = []) {
  const flat = flattenFormFields(formFields).map((x) => x.field);
  const fieldIds = new Set(flat.map((f) => f?.fieldId).filter(Boolean));
  const deps = new Map();
  for (const f of flat) {
    if (!f?.fieldId) continue;
    const rawDeps = extractVisibilityDependencies(f.visibilityRule, f.dependentOptions);
    deps.set(f.fieldId, rawDeps.filter((d) => fieldIds.has(d)));
  }

  const state = new Map();
  const cycles = [];
  function dfs(node, stack) {
    state.set(node, 1);
    for (const dep of deps.get(node) || []) {
      if (dep === node) {
        cycles.push([node, node]);
        continue;
      }
      const st = state.get(dep) || 0;
      if (st === 1) {
        const idx = stack.indexOf(dep);
        cycles.push(idx >= 0 ? [...stack.slice(idx), dep] : [dep, node, dep]);
      } else if (st === 0) {
        dfs(dep, [...stack, dep]);
      }
    }
    state.set(node, 2);
  }
  for (const fid of fieldIds) {
    if ((state.get(fid) || 0) === 0) dfs(fid, [fid]);
  }
  return { hasCycle: cycles.length > 0, cycles };
}

export function resolveDependentOptions(field, values = {}) {
  if (!field || typeof field !== 'object') return [];
  const base = Array.isArray(field.options) ? field.options.map(String) : [];
  const dep = field.dependentOptions;
  if (!dep || typeof dep !== 'object' || !dep.parentFieldId) return base;
  const parentVal = values?.[dep.parentFieldId];
  if (dep.map && typeof dep.map === 'object' && parentVal !== undefined && parentVal !== null) {
    const mapped = dep.map[String(parentVal)];
    if (Array.isArray(mapped)) return mapped.map(String);
  }
  return base;
}

/**
 * Detects circular dependencies among calculated form fields and computes topological evaluation order.
 */
export function detectCalculatedCycles(formFields = []) {
  const flat = flattenFormFields(formFields).map((x) => x.field);
  const calcMap = new Map();
  for (const f of flat) {
    if (f?.type === 'calculated' && f.fieldId) {
      calcMap.set(f.fieldId, f);
    }
  }

  const deps = new Map();
  for (const [fid, f] of calcMap.entries()) {
    const refs = extractFormulaIdentifiers(f.formula || '').filter((id) => calcMap.has(id));
    deps.set(fid, refs);
  }

  const state = new Map(); // 0=unvisited, 1=visiting, 2=visited
  const order = [];
  const cycles = [];
  const cycleFieldIds = new Set();

  function dfs(node, stack) {
    state.set(node, 1);
    const neighbors = deps.get(node) || [];
    for (const dep of neighbors) {
      if (dep === node) {
        cycles.push([node, node]);
        cycleFieldIds.add(node);
        continue;
      }
      const st = state.get(dep) || 0;
      if (st === 1) {
        const idx = stack.indexOf(dep);
        const cyc = idx >= 0 ? [...stack.slice(idx), dep] : [dep, node, dep];
        cycles.push(cyc);
        for (const c of cyc) cycleFieldIds.add(c);
      } else if (st === 0) {
        dfs(dep, [...stack, dep]);
      }
    }
    state.set(node, 2);
    if (!cycleFieldIds.has(node)) {
      order.push(node);
    }
  }

  for (const fid of calcMap.keys()) {
    if ((state.get(fid) || 0) === 0) {
      dfs(fid, [fid]);
    }
  }

  return {
    hasCycle: cycles.length > 0,
    cycles,
    cycleFieldIds,
    order,
  };
}

/**
 * Evaluates all calculated fields (supporting chained dependencies in topological order and cycle protection).
 */
export function evaluateAllCalculatedFields(formFields = [], values = {}, contextData = {}) {
  const flat = flattenFormFields(formFields).map((x) => x.field);
  const calcById = new Map();
  for (const f of flat) {
    if (f?.type === 'calculated' && f.fieldId) {
      calcById.set(f.fieldId, f);
    }
  }

  const { cycleFieldIds, order } = detectCalculatedCycles(formFields);
  const workingValues = { ...contextData, ...(values || {}) };
  const calculatedValues = {};
  const errorsByFieldId = {};

  for (const fid of cycleFieldIds) {
    calculatedValues[fid] = 0;
    errorsByFieldId[fid] = 'Circular dependency detected in formula.';
  }

  for (const fid of order) {
    const field = calcById.get(fid);
    if (!field) continue;
    const check = validateSafeFormula(field.formula || '');
    if (!check.valid) {
      calculatedValues[fid] = 0;
      errorsByFieldId[fid] = check.error || 'Invalid formula.';
      continue;
    }
    const val = evaluateSafeFormula(field.formula, workingValues);
    workingValues[fid] = val;
    calculatedValues[fid] = val;
  }

  return { calculatedValues, errorsByFieldId };
}

export function isInteractiveFormField(field) {
  if (!field || field.visible === false) return false;
  if (['conditional_section', 'section', 'container', 'card', 'columns', 'row'].includes(field.type)) {
    return Array.isArray(field.children) && field.children.some((c) => isInteractiveFormField(c));
  }
  if (field.type === 'repeating_section') {
    return true;
  }
  return !LAYOUT_ONLY_FIELD_TYPES.has(field.type);
}

export function hasCustomFormFields(formFields = []) {
  if (!Array.isArray(formFields) || formFields.length === 0) return false;
  return formFields.some((f) => isInteractiveFormField(f));
}

export function buildRepeatingRowDefaults(itemFields = [], existingRow = null) {
  const row = {};
  for (const sub of itemFields || []) {
    if (!sub?.fieldId || LAYOUT_ONLY_FIELD_TYPES.has(sub.type)) continue;
    if (existingRow && Object.prototype.hasOwnProperty.call(existingRow, sub.fieldId)) {
      row[sub.fieldId] = existingRow[sub.fieldId];
      continue;
    }
    if (sub.type === 'checkbox' || sub.type === 'switch') {
      row[sub.fieldId] = Boolean(sub.defaultValue);
    } else if (sub.type === 'multiselect' || sub.type === 'checkbox_group') {
      row[sub.fieldId] = Array.isArray(sub.defaultValue) ? [...sub.defaultValue] : [];
    } else if (sub.defaultValue !== undefined && sub.defaultValue !== null) {
      row[sub.fieldId] = sub.defaultValue;
    } else {
      row[sub.fieldId] = sub.type === 'number' ? 0 : '';
    }
  }
  return row;
}

export function buildFormDefaultValues(formFields = [], existingValues = null) {
  const result = {};
  for (const field of formFields) {
    if (!field || field.visible === false) continue;

    if (['conditional_section', 'section', 'container', 'card', 'columns', 'row'].includes(field.type)) {
      if (Array.isArray(field.children) && field.children.length > 0) {
        Object.assign(result, buildFormDefaultValues(field.children, existingValues));
      }
      continue;
    }

    if (field.type === 'repeating_section') {
      if (!field.fieldId) continue;
      const existingArr = existingValues && Array.isArray(existingValues[field.fieldId])
        ? existingValues[field.fieldId]
        : null;
      if (existingArr && existingArr.length > 0) {
        result[field.fieldId] = existingArr.map((row) => buildRepeatingRowDefaults(field.itemFields, row));
      } else {
        const minCount = Math.max(0, Number(field.minItems ?? 1));
        result[field.fieldId] = Array.from({ length: minCount }, () => buildRepeatingRowDefaults(field.itemFields));
      }
      continue;
    }

    if (!field.fieldId || LAYOUT_ONLY_FIELD_TYPES.has(field.type)) continue;
    if (existingValues && Object.prototype.hasOwnProperty.call(existingValues, field.fieldId)) {
      result[field.fieldId] = existingValues[field.fieldId];
      continue;
    }
    if (field.type === 'checkbox' || field.type === 'switch') {
      result[field.fieldId] = Boolean(field.defaultValue);
    } else if (field.type === 'multiselect' || field.type === 'checkbox_group') {
      result[field.fieldId] = Array.isArray(field.defaultValue) ? [...field.defaultValue] : [];
    } else if (field.defaultValue !== undefined && field.defaultValue !== null) {
      result[field.fieldId] = field.defaultValue;
    } else {
      result[field.fieldId] = '';
    }
  }
  return result;
}

function isCompatibleFieldValue(field, value) {
  if (value === undefined || value === null) return false;
  const t = field?.type || 'text';
  if (t === 'checkbox' || t === 'switch' || t === 'toggle') {
    return typeof value === 'boolean';
  }
  if (t === 'multiselect' || t === 'checkbox_group') {
    return Array.isArray(value) && value.every((v) => typeof v === 'string' || typeof v === 'number');
  }
  if (t === 'repeating_section') {
    return Array.isArray(value) && value.every((r) => r && typeof r === 'object' && !Array.isArray(r));
  }
  if (t === 'file_upload' || t === 'signature_field') {
    return isFileReferenceValue(value);
  }
  if (t === 'number' || t === 'currency') {
    if (value === '') return true;
    return typeof value === 'number' ? !Number.isNaN(value) : /^-?\d+(\.\d+)?$/.test(String(value).trim());
  }
  if (t === 'select' || t === 'dropdown' || t === 'radio') {
    if (typeof value !== 'string' && typeof value !== 'number') return false;
    if (value === '') return true;
    if (!field?.dependentOptions?.parentFieldId && Array.isArray(field?.options) && field.options.length > 0) {
      return field.options.map(String).includes(String(value));
    }
    return true;
  }
  return typeof value === 'string' || typeof value === 'number';
}

export function reconcileFormValues(formFields = [], previousValues = {}) {
  const prev = previousValues && typeof previousValues === 'object' ? previousValues : {};
  const defaults = buildFormDefaultValues(formFields);
  const flatEntries = flattenFormFields(formFields);
  const next = { ...defaults };

  for (const { field } of flatEntries) {
    if (!field?.fieldId || LAYOUT_ONLY_FIELD_TYPES.has(field.type) || field.type === 'calculated') continue;
    if (!Object.prototype.hasOwnProperty.call(prev, field.fieldId)) continue;
    const prevVal = prev[field.fieldId];
    if (!isCompatibleFieldValue(field, prevVal)) continue;

    if (field.type === 'repeating_section') {
      const subFields = Array.isArray(field.itemFields) ? field.itemFields : [];
      next[field.fieldId] = prevVal.map((row) => {
        const baseRow = buildRepeatingRowDefaults(subFields);
        for (const sub of subFields) {
          if (!sub?.fieldId || LAYOUT_ONLY_FIELD_TYPES.has(sub.type) || sub.type === 'calculated') continue;
          if (Object.prototype.hasOwnProperty.call(row, sub.fieldId) && isCompatibleFieldValue(sub, row[sub.fieldId])) {
            baseRow[sub.fieldId] = row[sub.fieldId];
          }
        }
        return baseRow;
      });
    } else if ((field.type === 'multiselect' || field.type === 'checkbox_group') && Array.isArray(field.options) && field.options.length > 0 && !field.dependentOptions?.parentFieldId) {
      const allowed = new Set(field.options.map(String));
      next[field.fieldId] = prevVal.filter((v) => allowed.has(String(v)));
    } else {
      next[field.fieldId] = prevVal;
    }
  }
  return next;
}

export function isFileReferenceValue(val) {
  return Boolean(
    val &&
      typeof val === 'object' &&
      !Array.isArray(val) &&
      (val.fileId || val.url || val.dataUrl || val.fileName)
  );
}

export function formatFileSize(bytes) {
  const n = Number(bytes || 0);
  if (!n) return '';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatRepeatingRowsSummary(rows = [], itemFields = [], selectorResolvers = {}) {
  if (!Array.isArray(rows) || rows.length === 0) return '';
  return rows
    .map((row, idx) => {
      const parts = [];
      for (const sub of itemFields || []) {
        if (!sub?.fieldId || LAYOUT_ONLY_FIELD_TYPES.has(sub.type)) continue;
        const raw = row[sub.fieldId];
        if (raw === undefined || raw === null || raw === '') continue;
        let display = raw;
        if (sub.type === 'product_selector' && selectorResolvers.productsById?.has(String(raw))) {
          display = selectorResolvers.productsById.get(String(raw)).productName;
        } else if (sub.type === 'customer_selector' && selectorResolvers.customersById?.has(String(raw))) {
          const c = selectorResolvers.customersById.get(String(raw));
          display = c.businessName || c.customerName;
        } else if (typeof raw === 'boolean') {
          display = raw ? (sub.checkedValue || 'Yes') : 'No';
        }
        parts.push(`${sub.label || sub.fieldId}: ${display}`);
      }
      return `${idx + 1}. ${parts.join(' · ')}`;
    })
    .filter(Boolean)
    .join('\n');
}

export function formatBindingValue(rawVal, field) {
  if (rawVal === undefined || rawVal === null) return '';
  if (typeof rawVal === 'boolean') {
    return rawVal ? (field?.checkedValue || 'Yes') : 'No';
  }
  if (isFileReferenceValue(rawVal)) {
    const sizeText = rawVal.sizeBytes ? ` (${formatFileSize(rawVal.sizeBytes)})` : '';
    return `${rawVal.fileName || rawVal.name || rawVal.fileId}${sizeText}`;
  }
  if (Array.isArray(rawVal)) {
    if (rawVal.length > 0 && typeof rawVal[0] === 'object' && rawVal[0] !== null) {
      return formatRepeatingRowsSummary(rawVal, field?.itemFields || []);
    }
    return rawVal.join(', ');
  }
  return rawVal;
}

function hasUnsafeFieldPayload(val) {
  if (typeof val === 'string') return UNSAFE_HTML_RE.test(val);
  if (Array.isArray(val)) return val.some(hasUnsafeFieldPayload);
  if (val && typeof val === 'object') return Object.values(val).some(hasUnsafeFieldPayload);
  return false;
}

export function validateTemplateSchema(template) {
  const errors = [];
  if (!template || typeof template !== 'object') {
    return { valid: false, errors: ['Template must be an object'], missingBindings: [] };
  }
  const formFields = Array.isArray(template.formFields) ? template.formFields : [];
  const docElements = Array.isArray(template.documentElements) ? template.documentElements : [];
  const bindings = Array.isArray(template.bindings) ? template.bindings : [];

  const flatEntries = flattenFormFields(formFields);
  const seenFieldIds = new Set();
  for (const { field } of flatEntries) {
    if (!field.fieldId || !/^[a-zA-Z][a-zA-Z0-9_]*$/.test(field.fieldId)) {
      errors.push(`Invalid fieldId "${field.fieldId || ''}". Use alphanumeric/underscores starting with a letter.`);
    } else if (seenFieldIds.has(field.fieldId)) {
      errors.push(`Duplicate fieldId "${field.fieldId}" detected.`);
    } else {
      seenFieldIds.add(field.fieldId);
    }

    const labelStr = field.label || field.fieldId || 'field';
    if ([field.label, field.placeholder, field.helpText, field.defaultValue, field.options].some(hasUnsafeFieldPayload)) {
      errors.push(`Unsafe HTML/script detected in form field "${labelStr}".`);
    }
    const v = field.validation || {};
    if (v.min !== undefined && v.min !== '' && v.max !== undefined && v.max !== '' && Number(v.min) > Number(v.max)) {
      errors.push(`Validation min cannot exceed max on "${labelStr}".`);
    }
    if (v.minLength !== undefined && v.minLength !== '' && v.maxLength !== undefined && v.maxLength !== '' && Number(v.minLength) > Number(v.maxLength)) {
      errors.push(`Validation minLength cannot exceed maxLength on "${labelStr}".`);
    }

    if (field.type === 'repeating_section') {
      if (field.minItems !== undefined && field.minItems !== '' && field.maxItems !== undefined && field.maxItems !== '' && Number(field.minItems) > Number(field.maxItems)) {
        errors.push(`Repeating group "${labelStr}" minItems cannot exceed maxItems.`);
      }
      if (Array.isArray(field.itemFields)) {
        const childIds = new Set();
        for (const sub of field.itemFields) {
          if (!sub?.fieldId || !/^[a-zA-Z][a-zA-Z0-9_]*$/.test(sub.fieldId)) {
            errors.push(`Invalid repeating sub-fieldId "${sub?.fieldId || ''}" in "${labelStr}".`);
          } else if (childIds.has(sub.fieldId)) {
            errors.push(`Duplicate sub-fieldId "${sub.fieldId}" inside repeating section "${labelStr}".`);
          } else {
            childIds.add(sub.fieldId);
          }
          if (sub?.type === 'calculated') {
            const check = validateSafeFormula(sub.formula || '');
            if (!check.valid) {
              errors.push(`Formula error in repeating field "${sub.label || sub.fieldId}": ${check.error}`);
            }
          }
        }
      }
    }

    if (field.type === 'calculated') {
      const check = validateSafeFormula(field.formula || '');
      if (!check.valid) {
        errors.push(`Formula error in "${labelStr}": ${check.error}`);
      }
    }
  }

  for (const { field } of flatEntries) {
    const labelStr = field.label || field.fieldId || 'field';
    for (const depId of extractVisibilityDependencies(field.visibilityRule, field.dependentOptions)) {
      if (depId === field.fieldId) {
        errors.push(`Conditional rule on "${labelStr}" cannot reference itself.`);
      } else if (!seenFieldIds.has(depId)) {
        errors.push(`Conditional rule on "${labelStr}" references unknown fieldId "${depId}".`);
      }
    }
  }

  const condCycleCheck = detectConditionalCycles(formFields);
  if (condCycleCheck.hasCycle) {
    const cycleDesc = condCycleCheck.cycles.map((c) => c.join(' -> ')).join('; ');
    errors.push(`Circular dependency detected in conditional visibility rules: ${cycleDesc}`);
  }

  const cycleCheck = detectCalculatedCycles(formFields);
  if (cycleCheck.hasCycle) {
    const cycleDesc = cycleCheck.cycles.map((c) => c.join(' -> ')).join('; ');
    errors.push(`Circular dependency detected in calculated fields: ${cycleDesc}`);
  }

  const knownTokens = new Set([
    ...SYSTEM_BINDINGS.map((b) => b.key),
    ...Array.from(seenFieldIds),
    ...bindings.map((b) => b.documentVariable || b.variable).filter(Boolean),
  ]);

  if (template.documentType && !DOCUMENT_TYPES.some((dt) => dt.id === template.documentType)) {
    errors.push(`Unsupported documentType "${template.documentType}".`);
  }

  if (template.paperConfig && typeof template.paperConfig === 'object') {
    const { widthMm, heightMm } = template.paperConfig;
    if (widthMm !== undefined && (!Number.isFinite(Number(widthMm)) || Number(widthMm) < 30 || Number(widthMm) > 1000)) {
      errors.push('Paper widthMm must be between 30mm and 1000mm.');
    }
    if (heightMm !== undefined && (!Number.isFinite(Number(heightMm)) || Number(heightMm) < 30 || Number(heightMm) > 2000)) {
      errors.push('Paper heightMm must be between 30mm and 2000mm.');
    }
  }

  const missingBindings = [];
  for (const el of docElements) {
    if (!el || typeof el !== 'object') {
      errors.push('Document element must be an object.');
      continue;
    }
    if (el.page !== undefined && (!Number.isFinite(Number(el.page)) || Number(el.page) < 1)) {
      errors.push(`Element "${el.label || el.id || el.type}" has an invalid page number.`);
    }
    for (const dimKey of ['x', 'y', 'width', 'height']) {
      if (el[dimKey] !== undefined && !Number.isFinite(Number(el[dimKey]))) {
        errors.push(`Element "${el.label || el.id || el.type}" has non-numeric ${dimKey}.`);
      }
    }
    if (el.width !== undefined && Number(el.width) <= 0) {
      errors.push(`Element "${el.label || el.id || el.type}" width must be greater than 0.`);
    }
    if (el.height !== undefined && Number(el.height) <= 0) {
      errors.push(`Element "${el.label || el.id || el.type}" height must be greater than 0.`);
    }
    const checkPayloads = [el.content, el.label, el.style?.src].filter((v) => typeof v === 'string');
    if (checkPayloads.some((s) => UNSAFE_HTML_RE.test(s))) {
      errors.push(`Unsafe HTML/script or URI detected in element "${el.label || el.id || el.type}".`);
    }

    const tokens = [
      ...extractBindingTokens(el.content || ''),
      ...(el.bindingKey ? [el.bindingKey] : []),
    ];
    for (const token of tokens) {
      if (!knownTokens.has(token)) {
        missingBindings.push({ elementId: el.id, elementLabel: el.label || el.type, token });
      }
    }
  }

  return {
    valid: errors.length === 0 && missingBindings.length === 0,
    errors,
    missingBindings,
  };
}

/**
 * Resolves entered form values + repeating sections + conditional visibility + selector labels +
 * calculated fields (in topological order) + file/signature refs + explicit bindings into a flat map
 * keyed by fieldId, bindingKey, and bound documentVariable for {{variable}} interpolation.
 * @param {{ formFields?: any[], bindings?: any[], values?: Record<string, any>, contextData?: Record<string, any> }} [params]
 * @returns {Record<string, any>}
 */
export function resolveBoundCustomValues({
  formFields = [],
  bindings = [],
  values = {},
  contextData = {},
} = {}) {
  const safeValues = values && typeof values === 'object' ? { ...values } : {};
  const flatEntries = flattenFormFields(formFields);
  const fieldById = new Map();
  const visibleMap = new Map();

  for (const { field, parentSection } of flatEntries) {
    if (!field?.fieldId) continue;
    fieldById.set(field.fieldId, field);
    const parentVisible = parentSection?.fieldId && visibleMap.has(parentSection.fieldId)
      ? visibleMap.get(parentSection.fieldId)
      : parentSection
        ? parentSection.visible !== false && evaluateVisibilityRule(parentSection.visibilityRule, safeValues)
        : true;
    const ownVisible = field.visible !== false && evaluateVisibilityRule(field.visibilityRule, safeValues);
    visibleMap.set(field.fieldId, parentVisible && ownVisible);
  }

  // Build customer/product lookup maps for dynamic selector label resolution
  const customersById = new Map();
  for (const c of contextData.customers || []) {
    if (c?.id) customersById.set(String(c.id), c);
  }
  const productsById = new Map();
  for (const p of contextData.products || []) {
    if (p?.id) productsById.set(String(p.id), p);
  }

  // Evaluate repeating sections cleanly (compute row-level calculated fields & totals)
  const repeatingMeta = {};
  for (const { field } of flatEntries) {
    if (field?.type !== 'repeating_section' || !field.fieldId) continue;
    const isVisible = visibleMap.get(field.fieldId) !== false;
    if (!isVisible) continue;
    const rawRows = Array.isArray(safeValues[field.fieldId])
      ? safeValues[field.fieldId]
      : Array.isArray(safeValues[`${field.fieldId}_rows`])
        ? safeValues[`${field.fieldId}_rows`]
        : [];
    const itemFields = Array.isArray(field.itemFields) ? field.itemFields : [];

    const resolvedRows = rawRows.map((row) => {
      const nextRow = { ...(row || {}) };
      for (const sub of itemFields) {
        if (sub.type === 'product_selector' && nextRow[sub.fieldId]) {
          const prod = productsById.get(String(nextRow[sub.fieldId]));
          if (prod) {
            nextRow[`${sub.fieldId}_label`] = prod.productName;
          }
        }
        if (sub.type === 'customer_selector' && nextRow[sub.fieldId]) {
          const cust = customersById.get(String(nextRow[sub.fieldId]));
          if (cust) {
            nextRow[`${sub.fieldId}_label`] = cust.businessName || cust.customerName;
          }
        }
      }
      // Evaluate row calculated fields topologically
      const { calculatedValues } = evaluateAllCalculatedFields(itemFields, nextRow, {
        ...contextData,
        ...safeValues,
      });
      return { ...nextRow, ...calculatedValues };
    });

    safeValues[field.fieldId] = resolvedRows;
    repeatingMeta[field.fieldId] = {
      rows: resolvedRows,
      summary: formatRepeatingRowsSummary(resolvedRows, itemFields, { productsById, customersById }),
      count: resolvedRows.length,
    };
  }

  // Evaluate top-level & nested calculated fields in topological dependency order
  const { calculatedValues } = evaluateAllCalculatedFields(formFields, safeValues, contextData);
  for (const [fid, calcVal] of Object.entries(calculatedValues)) {
    if (visibleMap.get(fid) !== false) {
      safeValues[fid] = calcVal;
    } else {
      safeValues[fid] = '';
    }
  }

  const resolved = {};
  for (const [key, rawVal] of Object.entries(safeValues)) {
    if (FORBIDDEN_KEYS.has(key)) continue;
    const field = fieldById.get(key);
    const isVisible = field ? visibleMap.get(key) !== false : true;

    if (!isVisible) {
      // Do not print hidden conditional values while preserving raw values elsewhere
      resolved[key] = '';
      if (field?.bindingKey && !FORBIDDEN_KEYS.has(field.bindingKey)) {
        resolved[field.bindingKey] = '';
      }
      continue;
    }

    if (field?.type === 'repeating_section') {
      const meta = repeatingMeta[key];
      resolved[key] = meta ? meta.summary : formatBindingValue(rawVal, field);
      resolved[`${key}_rows`] = meta ? meta.rows : rawVal;
      resolved[`${key}_count`] = meta ? meta.count : Array.isArray(rawVal) ? rawVal.length : 0;
      if (field.bindingKey && !FORBIDDEN_KEYS.has(field.bindingKey)) {
        resolved[field.bindingKey] = resolved[key];
        resolved[`${field.bindingKey}_rows`] = resolved[`${key}_rows`];
      }
      continue;
    }

    if (field?.type === 'customer_selector') {
      const cust = customersById.get(String(rawVal || ''));
      const label = cust
        ? (cust.businessName || cust.customerName)
        : (safeValues[`${key}_label`] ?? rawVal ?? '');
      resolved[key] = label;
      resolved[`${key}_id`] = rawVal ?? '';
      if (label) resolved[`${key}_label`] = label;
      if (field.bindingKey && !FORBIDDEN_KEYS.has(field.bindingKey)) {
        resolved[field.bindingKey] = label;
      }
      continue;
    }

    if (field?.type === 'product_selector') {
      const prod = productsById.get(String(rawVal || ''));
      const label = prod
        ? prod.productName
        : (safeValues[`${key}_label`] ?? rawVal ?? '');
      resolved[key] = label;
      resolved[`${key}_id`] = rawVal ?? '';
      if (label) resolved[`${key}_label`] = label;
      if (prod) {
        resolved[`${key}_price`] = prod.price;
        resolved[`${key}_hsn`] = prod.hsnSac || '';
        resolved[`${key}_code`] = prod.productCode || '';
      }
      if (field.bindingKey && !FORBIDDEN_KEYS.has(field.bindingKey)) {
        resolved[field.bindingKey] = label;
      }
      continue;
    }

    if ((field?.type === 'file_upload' || field?.type === 'signature_field') && isFileReferenceValue(rawVal)) {
      resolved[key] = formatBindingValue(rawVal, field);
      resolved[`${key}_ref`] = rawVal;
      resolved[`${key}_url`] = rawVal.dataUrl || rawVal.url || '';
      resolved[`${key}_fileId`] = rawVal.fileId || '';
      if (field.bindingKey && !FORBIDDEN_KEYS.has(field.bindingKey)) {
        resolved[field.bindingKey] = resolved[key];
        resolved[`${field.bindingKey}_ref`] = rawVal;
        resolved[`${field.bindingKey}_url`] = resolved[`${key}_url`];
      }
      continue;
    }

    const formatted = formatBindingValue(rawVal, field);
    resolved[key] = formatted;
    if (field?.bindingKey && !FORBIDDEN_KEYS.has(field.bindingKey)) {
      resolved[field.bindingKey] = formatted;
    }
  }

  for (const binding of bindings || []) {
    const sourceId = binding?.formFieldId || binding?.fieldId;
    const targetVar = binding?.documentVariable || binding?.variable;
    if (!sourceId || !targetVar || FORBIDDEN_KEYS.has(targetVar)) continue;
    if (Object.prototype.hasOwnProperty.call(resolved, sourceId)) {
      resolved[targetVar] = resolved[sourceId];
      if (resolved[`${sourceId}_rows`]) resolved[`${targetVar}_rows`] = resolved[`${sourceId}_rows`];
      if (resolved[`${sourceId}_ref`]) resolved[`${targetVar}_ref`] = resolved[`${sourceId}_ref`];
      if (resolved[`${sourceId}_url`]) resolved[`${targetVar}_url`] = resolved[`${sourceId}_url`];
      if (resolved[`${sourceId}_fileId`]) resolved[`${targetVar}_fileId`] = resolved[`${sourceId}_fileId`];
    } else if (Object.prototype.hasOwnProperty.call(safeValues, sourceId)) {
      const field = fieldById.get(sourceId);
      resolved[targetVar] = formatBindingValue(safeValues[sourceId], field);
    }
  }

  return resolved;
}
