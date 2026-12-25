"""
Python Template Schema Validator, Safe Formula Graph, Conditional Visibility & Binding Resolver.
Exact parity with shared/templateSchema.js — never executes dynamic eval/exec on template formulas.
"""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
import re
from typing import Any

SYSTEM_BINDING_KEYS = {
    "business_name",
    "business_legal_name",
    "business_trade_name",
    "business_type",
    "business_address",
    "business_city",
    "business_state",
    "business_state_code",
    "business_pincode",
    "business_phone",
    "business_email",
    "business_website",
    "business_gstin",
    "business_pan",
    "business_bank_details",
    "business_upi",
    "business_logo",
    "authorized_signatory_name",
    "authorized_signatory_designation",
    "authorized_signatory_signature",
    "customer_name",
    "customer_address",
    "customer_phone",
    "customer_email",
    "customer_gstin",
    "customer_pan",
    "customer_state",
    "customer_state_code",
    "invoice_number",
    "invoice_date",
    "due_date",
    "reference_number",
    "payment_mode",
    "payment_details",
    "place_of_supply",
    "items_table",
    "subtotal",
    "discount",
    "cgst",
    "sgst",
    "igst",
    "tax_total",
    "round_off",
    "grand_total",
    "amount_in_words",
    "terms_and_conditions",
    "quotation_body_content",
    "qr_payload",
    "barcode_value",
}

ALLOWED_DOCUMENT_TYPES = {
    "gst_invoice",
    "non_gst_invoice",
    "retail_bill",
    "service_invoice",
    "quotation",
    "payment_receipt",
}

UNSAFE_HTML_RE = re.compile(r"<\s*script\b|javascript\s*:|vbscript\s*:|on[a-z]+\s*=|<\s*iframe\b", re.IGNORECASE)

FORBIDDEN_KEYS = {"__proto__", "constructor", "prototype", "__class__", "__globals__", "__dict__"}

LAYOUT_ONLY_FIELD_TYPES = {
    "divider",
    "spacer",
    "container",
    "section",
    "columns",
    "row",
    "card",
    "tabs",
}

CONTAINER_FIELD_TYPES = {
    "section",
    "conditional_section",
    "container",
    "card",
    "columns",
    "row",
}

FIELD_ID_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]*$")
TOKEN_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")
FORMULA_DISALLOWED_RE = re.compile(r"[^a-zA-Z0-9_+\-*/().\s]")
FORMULA_TOKEN_RE = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*|\d+(?:\.\d+)?|[+\-*/()]")
NUM_LITERAL_RE = re.compile(r"^\d+(?:\.\d+)?$")
IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)

DEC_ZERO = Decimal("0")
DEC_Q2 = Decimal("0.01")


def _to_decimal(val: Any) -> Decimal:
    if isinstance(val, Decimal):
        return val if val.is_finite() else DEC_ZERO
    if isinstance(val, bool):
        return Decimal("1") if val else DEC_ZERO
    if val is None or val == "":
        return DEC_ZERO
    try:
        d = Decimal(str(val).strip())
        return d if d.is_finite() else DEC_ZERO
    except (InvalidOperation, ValueError, TypeError):
        return DEC_ZERO


def extract_binding_tokens(text: str | None) -> list[str]:
    if not isinstance(text, str):
        return []
    seen: list[str] = []
    for match in TOKEN_RE.finditer(text):
        key = match.group(1)
        if key not in FORBIDDEN_KEYS and key not in seen:
            seen.append(key)
    return seen


def resolve_text_bindings(template_str: str | None, context: dict[str, Any] | None = None) -> str:
    if not isinstance(template_str, str):
        return ""
    ctx = context or {}

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in FORBIDDEN_KEYS:
            return ""
        if key in ctx and ctx[key] is not None:
            return str(ctx[key])
        return f"{{{{{key}}}}}"

    return TOKEN_RE.sub(_replace, template_str)


def extract_formula_identifiers(formula: str | None) -> list[str]:
    if not isinstance(formula, str):
        return []
    seen: list[str] = []
    for match in re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", formula):
        if match not in FORBIDDEN_KEYS and match not in seen:
            seen.append(match)
    return seen


def validate_safe_formula(formula: str | None, known_identifiers: set[str] | list[str] | None = None) -> dict[str, Any]:
    if not isinstance(formula, str) or not formula.strip():
        return {"valid": False, "error": "Formula cannot be empty.", "identifiers": [], "unknownIdentifiers": []}
    sanitized = formula.strip()
    if FORMULA_DISALLOWED_RE.search(sanitized):
        return {
            "valid": False,
            "error": "Formula contains unsupported characters. Use numbers, field IDs, parentheses, and + - * / only.",
            "identifiers": [],
            "unknownIdentifiers": [],
        }
    tokens = FORMULA_TOKEN_RE.findall(sanitized)
    if not tokens:
        return {"valid": False, "error": "Formula could not be parsed.", "identifiers": [], "unknownIdentifiers": []}

    for tok in tokens:
        if tok in FORBIDDEN_KEYS:
            return {"valid": False, "error": f'Identifier "{tok}" is not allowed.', "identifiers": [], "unknownIdentifiers": []}

    idx = 0
    syntax_error: str | None = None

    def peek() -> str | None:
        return tokens[idx] if idx < len(tokens) else None

    def consume() -> str:
        nonlocal idx
        tok = tokens[idx]
        idx += 1
        return tok

    def check_expr() -> None:
        check_term()
        while not syntax_error and peek() in ("+", "-"):
            consume()
            check_term()

    def check_term() -> None:
        check_factor()
        while not syntax_error and peek() in ("*", "/"):
            consume()
            check_factor()

    def check_factor() -> None:
        nonlocal syntax_error
        if syntax_error:
            return
        tok = peek()
        if not tok:
            syntax_error = "Unexpected end of formula."
            return
        if tok == "(":
            consume()
            check_expr()
            if not syntax_error and peek() != ")":
                syntax_error = 'Unclosed parenthesis "(" in formula.'
                return
            if not syntax_error:
                consume()
            return
        if tok in ("-", "+"):
            consume()
            check_factor()
            return
        if NUM_LITERAL_RE.match(tok) or IDENT_RE.match(tok):
            consume()
            return
        syntax_error = f'Unexpected token "{tok}" in formula.'

    check_expr()
    if not syntax_error and idx < len(tokens):
        syntax_error = f'Unexpected token "{tokens[idx]}" in formula.'

    identifiers = extract_formula_identifiers(sanitized)
    known_set = set(known_identifiers) if known_identifiers is not None else None
    unknown = [ident for ident in identifiers if ident not in known_set] if known_set is not None else []

    return {
        "valid": syntax_error is None,
        "error": syntax_error,
        "identifiers": identifiers,
        "unknownIdentifiers": unknown,
    }


def evaluate_safe_formula(formula: str | None, values: dict[str, Any] | None = None) -> int | float:
    """Decimal-safe recursive-descent arithmetic evaluator (never uses eval/float intermediate math)."""
    if not isinstance(formula, str) or not formula.strip():
        return 0
    sanitized = formula.strip()
    if FORMULA_DISALLOWED_RE.search(sanitized):
        return 0
    tokens = FORMULA_TOKEN_RE.findall(sanitized)
    if not tokens:
        return 0

    vals = values or {}
    idx = 0

    def peek() -> str | None:
        return tokens[idx] if idx < len(tokens) else None

    def consume() -> str:
        nonlocal idx
        tok = tokens[idx]
        idx += 1
        return tok

    def parse_expr() -> Decimal:
        left = parse_term()
        while peek() in ("+", "-"):
            op = consume()
            right = parse_term()
            left = (left + right) if op == "+" else (left - right)
        return left

    def parse_term() -> Decimal:
        left = parse_factor()
        while peek() in ("*", "/"):
            op = consume()
            right = parse_factor()
            if op == "*":
                left = left * right
            else:
                left = DEC_ZERO if right == DEC_ZERO else (left / right)
        return left

    def parse_factor() -> Decimal:
        tok = peek()
        if not tok:
            return DEC_ZERO
        if tok == "(":
            consume()
            val = parse_expr()
            if peek() == ")":
                consume()
            return val
        if tok == "-":
            consume()
            return -parse_factor()
        if tok == "+":
            consume()
            return parse_factor()
        if NUM_LITERAL_RE.match(tok):
            consume()
            return _to_decimal(tok)
        if IDENT_RE.match(tok):
            consume()
            if tok in FORBIDDEN_KEYS:
                return DEC_ZERO
            return _to_decimal(vals.get(tok, 0))
        consume()
        return DEC_ZERO

    try:
        result = parse_expr()
        if not result.is_finite():
            return 0
        quantized = result.quantize(DEC_Q2, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ZeroDivisionError, ValueError):
        return 0

    if quantized == quantized.to_integral_value():
        return int(quantized)
    return float(quantized)


def flatten_form_fields(form_fields: list[dict[str, Any]] | None, parent_section: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if not isinstance(form_fields, list):
        return result
    for field in form_fields:
        if not isinstance(field, dict):
            continue
        result.append({"field": field, "parentSection": parent_section})
        children = field.get("children")
        if isinstance(children, list) and children:
            result.extend(flatten_form_fields(children, field))
    return result


def _eval_single_condition(cond: dict[str, Any], values: dict[str, Any]) -> bool:
    fid = cond.get("fieldId")
    if not fid:
        return True
    current = values.get(fid)
    target = cond.get("value")
    op = cond.get("operator") or "equals"

    def _norm_eq(a: Any, b: Any) -> bool:
        if isinstance(a, bool) or isinstance(b, bool):
            sa = ("true" if a else "false") if isinstance(a, bool) else str("" if a is None else a).strip().lower()
            sb = ("true" if b else "false") if isinstance(b, bool) else str("" if b is None else b).strip().lower()
            return sa == sb
        return str("" if a is None else a) == str("" if b is None else b)

    if op == "equals":
        return _norm_eq(current, target)
    if op == "not_equals":
        return not _norm_eq(current, target)
    if op == "contains":
        if isinstance(current, list):
            return any(str("" if target is None else target).lower() in str(x).lower() for x in current)
        return str("" if target is None else target).lower() in str("" if current is None else current).lower()
    if op == "not_contains":
        if isinstance(current, list):
            return all(str("" if target is None else target).lower() not in str(x).lower() for x in current)
        return str("" if target is None else target).lower() not in str("" if current is None else current).lower()
    if op == "in":
        allowed = (
            [str(x).strip().lower() for x in target]
            if isinstance(target, list)
            else [s.strip().lower() for s in str("" if target is None else target).split(",") if s.strip()]
        )
        if isinstance(current, list):
            return any(str(x).strip().lower() in allowed for x in current)
        return str("" if current is None else current).strip().lower() in allowed
    if op == "not_empty":
        if isinstance(current, list):
            return len(current) > 0
        if isinstance(current, dict):
            return any(bool(v) for v in current.values())
        return current is not None and str(current).strip() != ""
    if op == "is_empty":
        if isinstance(current, list):
            return len(current) == 0
        if isinstance(current, dict):
            return not any(bool(v) for v in current.values())
        return current is None or str(current).strip() == ""
    if op == "greater_than":
        try:
            return _to_decimal(current) > _to_decimal(target)
        except Exception:
            return False
    if op == "less_than":
        try:
            return _to_decimal(current) < _to_decimal(target)
        except Exception:
            return False
    if op == "checked":
        return bool(current) is True
    if op == "unchecked":
        return bool(current) is False
    return True


def evaluate_visibility_rule(rule: dict[str, Any] | None, values: dict[str, Any] | None = None) -> bool:
    """Evaluates legacy single rules and Phase 5 compound AND/OR + show/hide conditional visibility rules."""
    if not isinstance(rule, dict):
        return True
    vals = values or {}
    action = str(rule.get("action") or "show").lower()
    logic_mode = str(rule.get("logicMode") or "and").lower()
    raw_conditions = rule.get("conditions")

    active_conditions: list[dict[str, Any]] = []
    if isinstance(raw_conditions, list) and raw_conditions:
        active_conditions = [c for c in raw_conditions if isinstance(c, dict) and c.get("fieldId")]
    elif rule.get("fieldId"):
        active_conditions = [rule]

    if not active_conditions:
        return True

    results = [_eval_single_condition(c, vals) for c in active_conditions]
    matched = any(results) if logic_mode == "or" else all(results)
    return (not matched) if action == "hide" else matched


def extract_visibility_dependencies(rule: dict[str, Any] | None, dependent_options: dict[str, Any] | None = None) -> list[str]:
    deps: list[str] = []
    if isinstance(rule, dict):
        raw_conditions = rule.get("conditions")
        if isinstance(raw_conditions, list) and raw_conditions:
            for c in raw_conditions:
                if isinstance(c, dict) and c.get("fieldId") and c["fieldId"] not in deps:
                    deps.append(str(c["fieldId"]))
        elif rule.get("fieldId"):
            deps.append(str(rule["fieldId"]))
    if isinstance(dependent_options, dict) and dependent_options.get("parentFieldId"):
        pid = str(dependent_options["parentFieldId"])
        if pid not in deps:
            deps.append(pid)
    return deps


def detect_conditional_cycles(form_fields: list[dict[str, Any]] | None) -> dict[str, Any]:
    flat = [x["field"] for x in flatten_form_fields(form_fields or [])]
    field_ids = {f["fieldId"] for f in flat if f.get("fieldId")}
    deps: dict[str, list[str]] = {}
    for f in flat:
        fid = f.get("fieldId")
        if not fid:
            continue
        raw_deps = extract_visibility_dependencies(f.get("visibilityRule"), f.get("dependentOptions"))
        deps[fid] = [d for d in raw_deps if d in field_ids]

    state: dict[str, int] = {}
    cycles: list[list[str]] = []

    def dfs(node: str, stack: list[str]) -> None:
        state[node] = 1
        for dep in deps.get(node, []):
            if dep == node:
                cycles.append([node, node])
                continue
            st = state.get(dep, 0)
            if st == 1:
                idx = stack.index(dep) if dep in stack else -1
                cyc = stack[idx:] + [dep] if idx >= 0 else [dep, node, dep]
                cycles.append(cyc)
            elif st == 0:
                dfs(dep, stack + [dep])
        state[node] = 2

    for fid in field_ids:
        if state.get(fid, 0) == 0:
            dfs(fid, [fid])

    return {"hasCycle": len(cycles) > 0, "cycles": cycles}


def resolve_dependent_options(field: dict[str, Any] | None, values: dict[str, Any] | None = None) -> list[str]:
    if not isinstance(field, dict):
        return []
    dep = field.get("dependentOptions")
    base_options = [str(o) for o in (field.get("options") or [])]
    if not isinstance(dep, dict) or not dep.get("parentFieldId"):
        return base_options
    parent_val = (values or {}).get(str(dep["parentFieldId"]))
    opt_map = dep.get("map")
    if isinstance(opt_map, dict) and parent_val is not None:
        key = str(parent_val)
        if key in opt_map and isinstance(opt_map[key], list):
            return [str(o) for o in opt_map[key]]
    return base_options


def detect_calculated_cycles(form_fields: list[dict[str, Any]] | None) -> dict[str, Any]:
    flat = [x["field"] for x in flatten_form_fields(form_fields or [])]
    calc_map = {
        f["fieldId"]: f
        for f in flat
        if f.get("type") == "calculated" and f.get("fieldId")
    }
    deps = {
        fid: [ident for ident in extract_formula_identifiers(f.get("formula") or "") if ident in calc_map]
        for fid, f in calc_map.items()
    }

    state: dict[str, int] = {}
    order: list[str] = []
    cycles: list[list[str]] = []
    cycle_field_ids: set[str] = set()

    def dfs(node: str, stack: list[str]) -> None:
        state[node] = 1
        for dep in deps.get(node, []):
            if dep == node:
                cycles.append([node, node])
                cycle_field_ids.add(node)
                continue
            st = state.get(dep, 0)
            if st == 1:
                idx = stack.index(dep) if dep in stack else -1
                cyc = stack[idx:] + [dep] if idx >= 0 else [dep, node, dep]
                cycles.append(cyc)
                cycle_field_ids.update(cyc)
            elif st == 0:
                dfs(dep, stack + [dep])
        state[node] = 2
        if node not in cycle_field_ids:
            order.append(node)

    for fid in calc_map:
        if state.get(fid, 0) == 0:
            dfs(fid, [fid])

    return {
        "hasCycle": len(cycles) > 0,
        "cycles": cycles,
        "cycleFieldIds": cycle_field_ids,
        "order": order,
    }


def evaluate_all_calculated_fields(
    form_fields: list[dict[str, Any]] | None,
    values: dict[str, Any] | None = None,
    context_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    flat = [x["field"] for x in flatten_form_fields(form_fields or [])]
    calc_by_id = {
        f["fieldId"]: f
        for f in flat
        if f.get("type") == "calculated" and f.get("fieldId")
    }
    cycle_info = detect_calculated_cycles(form_fields or [])
    working = {**(context_data or {}), **(values or {})}
    calculated_values: dict[str, Any] = {}
    errors_by_field_id: dict[str, str] = {}

    for fid in cycle_info["cycleFieldIds"]:
        calculated_values[fid] = 0
        errors_by_field_id[fid] = "Circular dependency detected in formula."

    for fid in cycle_info["order"]:
        field = calc_by_id.get(fid)
        if not field:
            continue
        check = validate_safe_formula(field.get("formula") or "")
        if not check["valid"]:
            calculated_values[fid] = 0
            errors_by_field_id[fid] = check["error"] or "Invalid formula."
            continue
        val = evaluate_safe_formula(field.get("formula"), working)
        working[fid] = val
        calculated_values[fid] = val

    return {"calculatedValues": calculated_values, "errorsByFieldId": errors_by_field_id}


def is_file_reference_value(val: Any) -> bool:
    return isinstance(val, dict) and any(k in val and val[k] for k in ("fileId", "url", "dataUrl", "fileName"))


def format_file_size(num_bytes: int | float | None) -> str:
    n = float(num_bytes or 0)
    if not n:
        return ""
    if n < 1024:
        return f"{int(n)} B"
    if n < 1024 * 1024:
        return f"{round(n / 1024)} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def format_repeating_rows_summary(
    rows: list[dict[str, Any]] | None,
    item_fields: list[dict[str, Any]] | None = None,
    products_by_id: dict[str, dict[str, Any]] | None = None,
    customers_by_id: dict[str, dict[str, Any]] | None = None,
) -> str:
    if not isinstance(rows, list) or not rows:
        return ""
    lines: list[str] = []
    prod_map = products_by_id or {}
    cust_map = customers_by_id or {}
    for idx, row in enumerate(rows, start=1):
        parts: list[str] = []
        for sub in item_fields or []:
            fid = sub.get("fieldId")
            if not fid or sub.get("type") in LAYOUT_ONLY_FIELD_TYPES:
                continue
            raw = row.get(fid)
            if raw is None or raw == "":
                continue
            display: Any = raw
            if sub.get("type") == "product_selector" and str(raw) in prod_map:
                display = prod_map[str(raw)].get("productName", raw)
            elif sub.get("type") == "customer_selector" and str(raw) in cust_map:
                c = cust_map[str(raw)]
                display = c.get("businessName") or c.get("customerName") or raw
            elif isinstance(raw, bool):
                display = (sub.get("checkedValue") or "Yes") if raw else "No"
            parts.append(f"{sub.get('label') or fid}: {display}")
        if parts:
            lines.append(f"{idx}. {' · '.join(parts)}")
    return "\n".join(lines)


def format_binding_value(raw_val: Any, field: dict[str, Any] | None = None) -> Any:
    if raw_val is None:
        return ""
    if isinstance(raw_val, bool):
        return ((field or {}).get("checkedValue") or "Yes") if raw_val else "No"
    if is_file_reference_value(raw_val):
        size_text = f" ({format_file_size(raw_val.get('sizeBytes'))})" if raw_val.get("sizeBytes") else ""
        name = raw_val.get("fileName") or raw_val.get("name") or raw_val.get("fileId") or ""
        return f"{name}{size_text}"
    if isinstance(raw_val, list):
        if raw_val and isinstance(raw_val[0], dict):
            return format_repeating_rows_summary(raw_val, (field or {}).get("itemFields") or [])
        return ", ".join(str(x) for x in raw_val)
    return raw_val


def _has_unsafe_payload(value: Any) -> bool:
    if isinstance(value, str):
        return bool(UNSAFE_HTML_RE.search(value))
    if isinstance(value, list):
        return any(_has_unsafe_payload(v) for v in value)
    if isinstance(value, dict):
        return any(_has_unsafe_payload(v) for v in value.values())
    return False


def validate_template_schema(template: dict[str, Any] | None) -> dict[str, Any]:
    errors: list[str] = []
    if not isinstance(template, dict):
        return {"valid": False, "errors": ["Template must be an object"], "missingBindings": []}

    form_fields = template.get("formFields") if isinstance(template.get("formFields"), list) else []
    doc_elements = template.get("documentElements") if isinstance(template.get("documentElements"), list) else []
    bindings = template.get("bindings") if isinstance(template.get("bindings"), list) else []

    flat_entries = flatten_form_fields(form_fields)
    seen_field_ids: set[str] = set()

    for entry in flat_entries:
        field = entry["field"]
        fid = field.get("fieldId")
        if not fid or not isinstance(fid, str) or not FIELD_ID_RE.match(fid):
            errors.append(f'Invalid fieldId "{fid or ""}". Use alphanumeric/underscores starting with a letter.')
        elif fid in seen_field_ids:
            errors.append(f'Duplicate fieldId "{fid}" detected.')
        else:
            seen_field_ids.add(fid)

        label_str = str(field.get("label") or fid or "field")
        for unsafe_val in (
            field.get("label"),
            field.get("placeholder"),
            field.get("helpText"),
            field.get("defaultValue"),
            field.get("options"),
        ):
            if _has_unsafe_payload(unsafe_val):
                errors.append(f'Unsafe HTML/script detected in form field "{label_str}".')
                break

        v = field.get("validation") if isinstance(field.get("validation"), dict) else {}
        if v.get("min") not in (None, "") and v.get("max") not in (None, ""):
            if _to_decimal(v["min"]) > _to_decimal(v["max"]):
                errors.append(f'Validation min cannot exceed max on "{label_str}".')
        if v.get("minLength") not in (None, "") and v.get("maxLength") not in (None, ""):
            if _to_decimal(v["minLength"]) > _to_decimal(v["maxLength"]):
                errors.append(f'Validation minLength cannot exceed maxLength on "{label_str}".')

        if field.get("type") == "repeating_section":
            min_items = field.get("minItems")
            max_items = field.get("maxItems")
            if min_items not in (None, "") and max_items not in (None, ""):
                if int(min_items) > int(max_items):
                    errors.append(f'Repeating group "{label_str}" minItems cannot exceed maxItems.')
            if isinstance(field.get("itemFields"), list):
                child_ids: set[str] = set()
                for sub in field["itemFields"]:
                    sub_id = sub.get("fieldId") if isinstance(sub, dict) else None
                    if not sub_id or not isinstance(sub_id, str) or not FIELD_ID_RE.match(sub_id):
                        errors.append(f'Invalid repeating sub-fieldId "{sub_id or ""}" in "{label_str}".')
                    elif sub_id in child_ids:
                        errors.append(f'Duplicate sub-fieldId "{sub_id}" inside repeating section "{label_str}".')
                    else:
                        child_ids.add(sub_id)
                    if isinstance(sub, dict) and sub.get("type") == "calculated":
                        check = validate_safe_formula(sub.get("formula") or "")
                        if not check["valid"]:
                            errors.append(f'Formula error in repeating field "{sub.get("label") or sub_id}": {check["error"]}')

        if field.get("type") == "calculated":
            check = validate_safe_formula(field.get("formula") or "")
            if not check["valid"]:
                errors.append(f'Formula error in "{label_str}": {check["error"]}')

    # Validate conditional visibility targets and cycles
    for entry in flat_entries:
        field = entry["field"]
        fid = field.get("fieldId")
        label_str = str(field.get("label") or fid or "field")
        for dep_id in extract_visibility_dependencies(field.get("visibilityRule"), field.get("dependentOptions")):
            if dep_id == fid:
                errors.append(f'Conditional rule on "{label_str}" cannot reference itself.')
            elif dep_id not in seen_field_ids:
                errors.append(f'Conditional rule on "{label_str}" references unknown fieldId "{dep_id}".')

    cond_cycles = detect_conditional_cycles(form_fields)
    if cond_cycles["hasCycle"]:
        cycle_desc = "; ".join(" -> ".join(c) for c in cond_cycles["cycles"])
        errors.append(f"Circular dependency detected in conditional visibility rules: {cycle_desc}")

    cycle_check = detect_calculated_cycles(form_fields)
    if cycle_check["hasCycle"]:
        cycle_desc = "; ".join(" -> ".join(c) for c in cycle_check["cycles"])
        errors.append(f"Circular dependency detected in calculated fields: {cycle_desc}")

    known_tokens = set(SYSTEM_BINDING_KEYS) | seen_field_ids
    for b in bindings:
        if isinstance(b, dict):
            var = b.get("documentVariable") or b.get("variable")
            if var:
                known_tokens.add(str(var))

    if template.get("documentType") is not None and template.get("documentType") != "":
        if str(template["documentType"]) not in ALLOWED_DOCUMENT_TYPES:
            errors.append(f'Unsupported documentType "{template["documentType"]}".')

    paper_cfg = template.get("paperConfig")
    if isinstance(paper_cfg, dict):
        for key, low, high in (("widthMm", 30.0, 1000.0), ("heightMm", 30.0, 2000.0)):
            if paper_cfg.get(key) is not None:
                try:
                    val = float(paper_cfg[key])
                    if not math.isfinite(val) or val < low or val > high:
                        errors.append(f"Paper {key} must be between {low}mm and {high}mm.")
                except (TypeError, ValueError):
                    errors.append(f"Paper {key} must be a valid number.")
        for mkey in ("marginTopMm", "marginRightMm", "marginBottomMm", "marginLeftMm"):
            if paper_cfg.get(mkey) is not None:
                try:
                    val = float(paper_cfg[mkey])
                    if not math.isfinite(val) or val < 0 or val > 100:
                        errors.append(f"Paper {mkey} must be between 0mm and 100mm.")
                except (TypeError, ValueError):
                    errors.append(f"Paper {mkey} must be a valid number.")

    missing_bindings: list[dict[str, Any]] = []
    for el in doc_elements:
        if not isinstance(el, dict):
            errors.append("Document element must be an object.")
            continue
        el_name = str(el.get("label") or el.get("id") or el.get("type") or "element")
        if el.get("page") is not None:
            try:
                p_num = int(el["page"])
                if p_num < 1 or p_num > 50:
                    errors.append(f'Element "{el_name}" page must be between 1 and 50.')
            except (TypeError, ValueError):
                errors.append(f'Element "{el_name}" has an invalid page number.')

        for dim_key in ("x", "y", "width", "height"):
            if el.get(dim_key) is not None:
                try:
                    dval = float(el[dim_key])
                    if not math.isfinite(dval):
                        errors.append(f'Element "{el_name}" has non-finite {dim_key}.')
                    elif dim_key in ("width", "height") and dval <= 0:
                        errors.append(f'Element "{el_name}" {dim_key} must be greater than 0.')
                    elif dim_key in ("x", "y") and dval < -50:
                        errors.append(f'Element "{el_name}" {dim_key} coordinate is out of bounds.')
                except (TypeError, ValueError):
                    errors.append(f'Element "{el_name}" has non-numeric {dim_key}.')

        el_style = el.get("style") if isinstance(el.get("style"), dict) else {}
        for unsafe_candidate in (el.get("content"), el.get("label"), el_style.get("src"), el.get("bindingKey")):
            if isinstance(unsafe_candidate, str) and UNSAFE_HTML_RE.search(unsafe_candidate):
                errors.append(f'Unsafe script or URI payload detected in element "{el_name}".')
                break
        for style_k, style_v in el_style.items():
            if isinstance(style_v, str) and UNSAFE_HTML_RE.search(style_v):
                errors.append(f'Unsafe CSS/script value in element "{el_name}" style ({style_k}).')
                break

        tokens = list(extract_binding_tokens(el.get("content") or ""))
        if el.get("bindingKey"):
            bkey = str(el["bindingKey"])
            if bkey in FORBIDDEN_KEYS:
                errors.append(f'Forbidden binding key "{bkey}" in element "{el_name}".')
            else:
                tokens.append(bkey)
        for tok in tokens:
            if tok not in known_tokens:
                missing_bindings.append(
                    {"elementId": el.get("id"), "elementLabel": el.get("label") or el.get("type"), "token": tok}
                )

    return {
        "valid": len(errors) == 0 and len(missing_bindings) == 0,
        "errors": errors,
        "missingBindings": missing_bindings,
    }


def apply_form_defaults(form_fields: list[dict[str, Any]] | None, raw_values: dict[str, Any] | None = None) -> dict[str, Any]:
    values = dict(raw_values) if isinstance(raw_values, dict) else {}
    for entry in flatten_form_fields(form_fields or []):
        field = entry["field"]
        fid = field.get("fieldId")
        if not fid or field.get("type") in LAYOUT_ONLY_FIELD_TYPES or field.get("type") in ("conditional_section", "calculated"):
            continue
        if fid not in values and field.get("defaultValue") not in (None, "", []):
            values[fid] = field["defaultValue"]
    return values


def _validate_single_field_value(field: dict[str, Any], val: Any) -> str | None:
    ftype = field.get("type") or "text"
    label = str(field.get("label") or field.get("fieldId") or "Field")
    v = field.get("validation") if isinstance(field.get("validation"), dict) else {}
    custom_msg = v.get("customMessage") or None

    if field.get("required"):
        if ftype in ("file_upload", "signature_field"):
            empty = not (is_file_reference_value(val) or (isinstance(val, str) and bool(val.strip())))
        elif isinstance(val, bool):
            empty = val is False
        elif isinstance(val, list):
            empty = len(val) == 0
        else:
            empty = val is None or str(val).strip() == ""
        if empty:
            return str(custom_msg or f"{label} is required.")

    if val is None or val == "" or isinstance(val, (bool, list)):
        return None

    if isinstance(val, dict):
        if ftype == "file_upload" and is_file_reference_value(val):
            max_mb = field.get("maxSizeMb")
            if max_mb and val.get("sizeBytes"):
                if int(val["sizeBytes"]) > int(float(max_mb) * 1024 * 1024):
                    return str(custom_msg or f"{label} exceeds maximum file size of {max_mb} MB.")
        return None

    str_val = str(val).strip()
    if not str_val:
        return None

    if v.get("minLength") not in (None, "") and len(str_val) < int(v["minLength"]):
        return str(custom_msg or f"{label}: minimum {v['minLength']} characters required.")
    if v.get("maxLength") not in (None, "") and len(str_val) > int(v["maxLength"]):
        return str(custom_msg or f"{label}: maximum {v['maxLength']} characters allowed.")
    if (ftype == "email" or v.get("emailValidation")) and not EMAIL_RE.match(str_val):
        return str(custom_msg or f"{label}: enter a valid email address.")
    if (ftype == "phone" or v.get("phoneValidation")) and len(re.sub(r"[^0-9]", "", str_val)) < 10:
        return str(custom_msg or f"{label}: enter a valid 10-digit phone number.")
    if ftype == "url" and not URL_RE.match(str_val):
        return str(custom_msg or f"{label}: enter a valid URL starting with http:// or https://.")
    if ftype == "number":
        try:
            num = Decimal(str_val)
            if not num.is_finite():
                return str(custom_msg or f"{label}: enter a valid number.")
        except (InvalidOperation, ValueError):
            return str(custom_msg or f"{label}: enter a valid number.")
        if v.get("min") not in (None, "") and num < _to_decimal(v["min"]):
            return str(custom_msg or f"{label}: value must be at least {v['min']}.")
        if v.get("max") not in (None, "") and num > _to_decimal(v["max"]):
            return str(custom_msg or f"{label}: value must be at most {v['max']}.")
    if ftype == "date":
        if field.get("minDate") and str_val < str(field["minDate"]):
            return str(custom_msg or f"{label}: date cannot be before {field['minDate']}.")
        if field.get("maxDate") and str_val > str(field["maxDate"]):
            return str(custom_msg or f"{label}: date cannot be after {field['maxDate']}.")
    if v.get("pattern"):
        try:
            if not re.search(str(v["pattern"]), str_val):
                return str(custom_msg or f"{label} does not match the required format.")
        except re.error:
            pass
    return None


def validate_submitted_form_values(form_fields: list[dict[str, Any]] | None, raw_values: dict[str, Any] | None = None) -> dict[str, str]:
    """Validates submitted custom form values against template field definitions, conditional visibility, and repeating bounds."""
    errors: dict[str, str] = {}
    values = raw_values if isinstance(raw_values, dict) else {}

    def _walk(fields: list[dict[str, Any]], parent_visible: bool = True) -> None:
        for field in fields:
            if not isinstance(field, dict) or field.get("visible") is False:
                continue
            is_visible = parent_visible and evaluate_visibility_rule(field.get("visibilityRule"), values)
            if not is_visible:
                continue

            ftype = field.get("type")
            fid = field.get("fieldId")
            children = field.get("children")
            if ftype in CONTAINER_FIELD_TYPES or (isinstance(children, list) and children):
                if isinstance(children, list) and children:
                    _walk(children, True)
                continue

            if ftype in LAYOUT_ONLY_FIELD_TYPES or ftype == "calculated" or not fid:
                continue

            if ftype == "repeating_section":
                rows = values.get(fid)
                min_items = int(field.get("minItems") if field.get("minItems") not in (None, "") else (1 if field.get("required") else 0))
                max_items = int(field.get("maxItems") if field.get("maxItems") not in (None, "") else 50)
                label = str(field.get("label") or fid)
                if rows is None:
                    rows = []
                if not isinstance(rows, list):
                    errors[fid] = f"{label} must be a list of entries."
                    continue
                if len(rows) < min_items:
                    errors[fid] = f"{label} requires at least {min_items} {'entry' if min_items == 1 else 'entries'}."
                    continue
                if len(rows) > max_items:
                    errors[fid] = f"{label} allows at most {max_items} entries."
                    continue
                item_fields = field.get("itemFields") if isinstance(field.get("itemFields"), list) else []
                for idx, row in enumerate(rows):
                    if not isinstance(row, dict):
                        errors[f"{fid}[{idx}]"] = f"{label} row {idx + 1} must be an object."
                        continue
                    for sub in item_fields:
                        if not isinstance(sub, dict) or sub.get("visible") is False:
                            continue
                        if sub.get("type") in LAYOUT_ONLY_FIELD_TYPES or sub.get("type") == "calculated":
                            continue
                        sub_id = sub.get("fieldId")
                        if not sub_id:
                            continue
                        if not evaluate_visibility_rule(sub.get("visibilityRule"), row):
                            continue
                        sub_err = _validate_single_field_value(sub, row.get(sub_id))
                        if sub_err:
                            errors[f"{fid}[{idx}].{sub_id}"] = f"{label} (Row {idx + 1}) - {sub_err}"
                continue

            err = _validate_single_field_value(field, values.get(fid))
            if err:
                errors[fid] = err

    if isinstance(form_fields, list):
        _walk(form_fields, True)
    return errors


def resolve_bound_custom_values(
    *,
    form_fields: list[dict[str, Any]] | None = None,
    bindings: list[dict[str, Any]] | None = None,
    values: dict[str, Any] | None = None,
    context_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    safe_values = dict(values) if isinstance(values, dict) else {}
    ctx = context_data if isinstance(context_data, dict) else {}
    flat_entries = flatten_form_fields(form_fields or [])
    field_by_id: dict[str, dict[str, Any]] = {}
    visible_map: dict[str, bool] = {}

    for entry in flat_entries:
        field = entry["field"]
        parent = entry["parentSection"]
        fid = field.get("fieldId")
        if not fid:
            continue
        field_by_id[fid] = field
        parent_fid = parent.get("fieldId") if isinstance(parent, dict) else None
        parent_vis = (
            visible_map.get(parent_fid, True)
            if parent_fid and parent_fid in visible_map
            else (
                parent.get("visible") is not False and evaluate_visibility_rule(parent.get("visibilityRule"), safe_values)
                if parent
                else True
            )
        )
        own_vis = field.get("visible") is not False and evaluate_visibility_rule(field.get("visibilityRule"), safe_values)
        visible_map[fid] = parent_vis and own_vis

    customers_by_id = {str(c["id"]): c for c in (ctx.get("customers") or []) if isinstance(c, dict) and c.get("id")}
    products_by_id = {str(p["id"]): p for p in (ctx.get("products") or []) if isinstance(p, dict) and p.get("id")}

    repeating_meta: dict[str, dict[str, Any]] = {}
    for entry in flat_entries:
        field = entry["field"]
        fid = field.get("fieldId")
        if field.get("type") != "repeating_section" or not fid:
            continue
        if not visible_map.get(fid, True):
            continue
        raw_rows = safe_values.get(fid) if isinstance(safe_values.get(fid), list) else []
        item_fields = field.get("itemFields") if isinstance(field.get("itemFields"), list) else []

        resolved_rows: list[dict[str, Any]] = []
        for row in raw_rows:
            next_row = dict(row) if isinstance(row, dict) else {}
            for sub in item_fields:
                sub_id = sub.get("fieldId") if isinstance(sub, dict) else None
                if not sub_id:
                    continue
                if sub.get("type") == "product_selector" and next_row.get(sub_id):
                    prod = products_by_id.get(str(next_row[sub_id]))
                    if prod:
                        next_row[f"{sub_id}_label"] = prod.get("productName", "")
                if sub.get("type") == "customer_selector" and next_row.get(sub_id):
                    cust = customers_by_id.get(str(next_row[sub_id]))
                    if cust:
                        next_row[f"{sub_id}_label"] = cust.get("businessName") or cust.get("customerName") or ""
            row_calc = evaluate_all_calculated_fields(item_fields, next_row, {**ctx, **safe_values})["calculatedValues"]
            resolved_rows.append({**next_row, **row_calc})

        safe_values[fid] = resolved_rows
        repeating_meta[fid] = {
            "rows": resolved_rows,
            "summary": format_repeating_rows_summary(resolved_rows, item_fields, products_by_id, customers_by_id),
            "count": len(resolved_rows),
        }

    top_calc = evaluate_all_calculated_fields(form_fields or [], safe_values, ctx)["calculatedValues"]
    for fid, calc_val in top_calc.items():
        if visible_map.get(fid, True):
            safe_values[fid] = calc_val
        else:
            safe_values[fid] = ""

    resolved: dict[str, Any] = {}
    for key, raw_val in safe_values.items():
        if key in FORBIDDEN_KEYS:
            continue
        field = field_by_id.get(key)
        is_vis = visible_map.get(key, True) if field else True

        if not is_vis:
            resolved[key] = ""
            bkey = field.get("bindingKey") if field else None
            if bkey and bkey not in FORBIDDEN_KEYS:
                resolved[bkey] = ""
            continue

        if field and field.get("type") == "repeating_section":
            meta = repeating_meta.get(key)
            resolved[key] = meta["summary"] if meta else format_binding_value(raw_val, field)
            resolved[f"{key}_rows"] = meta["rows"] if meta else raw_val
            resolved[f"{key}_count"] = meta["count"] if meta else (len(raw_val) if isinstance(raw_val, list) else 0)
            bkey = field.get("bindingKey")
            if bkey and bkey not in FORBIDDEN_KEYS:
                resolved[bkey] = resolved[key]
                resolved[f"{bkey}_rows"] = resolved[f"{key}_rows"]
            continue

        if field and field.get("type") == "customer_selector":
            cust = customers_by_id.get(str(raw_val or ""))
            label = (cust.get("businessName") or cust.get("customerName")) if cust else safe_values.get(f"{key}_label", raw_val or "")
            resolved[key] = label
            resolved[f"{key}_id"] = raw_val or ""
            if label:
                resolved[f"{key}_label"] = label
            bkey = field.get("bindingKey")
            if bkey and bkey not in FORBIDDEN_KEYS:
                resolved[bkey] = label
            continue

        if field and field.get("type") == "product_selector":
            prod = products_by_id.get(str(raw_val or ""))
            label = prod.get("productName", "") if prod else safe_values.get(f"{key}_label", raw_val or "")
            resolved[key] = label
            resolved[f"{key}_id"] = raw_val or ""
            if label:
                resolved[f"{key}_label"] = label
            if prod:
                resolved[f"{key}_price"] = prod.get("price")
                resolved[f"{key}_hsn"] = prod.get("hsnSac", "")
                resolved[f"{key}_code"] = prod.get("productCode", "")
            bkey = field.get("bindingKey")
            if bkey and bkey not in FORBIDDEN_KEYS:
                resolved[bkey] = label
            continue

        if field and field.get("type") in {"file_upload", "signature_field"} and is_file_reference_value(raw_val):
            resolved[key] = format_binding_value(raw_val, field)
            resolved[f"{key}_ref"] = raw_val
            resolved[f"{key}_url"] = raw_val.get("dataUrl") or raw_val.get("url") or (f"/api/v1/files/{raw_val['fileId']}" if raw_val.get("fileId") else "")
            resolved[f"{key}_fileId"] = raw_val.get("fileId") or ""
            bkey = field.get("bindingKey")
            if bkey and bkey not in FORBIDDEN_KEYS:
                resolved[bkey] = resolved[key]
                resolved[f"{bkey}_ref"] = raw_val
                resolved[f"{bkey}_url"] = resolved[f"{key}_url"]
            continue

        formatted = format_binding_value(raw_val, field)
        resolved[key] = formatted
        bkey = field.get("bindingKey") if field else None
        if bkey and bkey not in FORBIDDEN_KEYS:
            resolved[bkey] = formatted

    for binding in bindings or []:
        if not isinstance(binding, dict):
            continue
        source_id = binding.get("formFieldId") or binding.get("fieldId")
        target_var = binding.get("documentVariable") or binding.get("variable")
        if not source_id or not target_var or target_var in FORBIDDEN_KEYS:
            continue
        if source_id in resolved:
            resolved[target_var] = resolved[source_id]
            if f"{source_id}_rows" in resolved:
                resolved[f"{target_var}_rows"] = resolved[f"{source_id}_rows"]
            if f"{source_id}_ref" in resolved:
                resolved[f"{target_var}_ref"] = resolved[f"{source_id}_ref"]
            if f"{source_id}_url" in resolved:
                resolved[f"{target_var}_url"] = resolved[f"{source_id}_url"]
            if f"{source_id}_fileId" in resolved:
                resolved[f"{target_var}_fileId"] = resolved[f"{source_id}_fileId"]
        elif source_id in safe_values:
            resolved[target_var] = format_binding_value(safe_values[source_id], field_by_id.get(source_id))

    return resolved
