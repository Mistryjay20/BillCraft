"""Zero-dependency stdlib foundation tests for Python backend core utilities and migrations."""

import ast
import configparser
import logging.config
import unittest
from decimal import Decimal
from pathlib import Path

from app.document_engine.html_renderer import render_document_html, resolve_safe_tokens
from app.services.tax_service import amount_to_indian_words, calculate_document_taxes

BACKEND_DIR = Path(__file__).resolve().parents[2]
ALEMBIC_INI_PATH = BACKEND_DIR / "alembic.ini"
MIGRATIONS_DIR = BACKEND_DIR / "migrations" / "versions"
ENTITIES_PATH = BACKEND_DIR / "app" / "models" / "entities.py"


class FoundationStdlibTests(unittest.TestCase):
    def test_alembic_ini_has_required_logging_sections(self) -> None:
        parser = configparser.ConfigParser()
        loaded = parser.read(ALEMBIC_INI_PATH)
        self.assertTrue(loaded)
        for section in ("alembic", "loggers", "handlers", "formatters", "logger_root", "handler_console", "formatter_generic"):
            self.assertIn(section, parser.sections())
        # Verify logging.config.fileConfig succeeds without NoSectionError
        logging.config.fileConfig(ALEMBIC_INI_PATH, disable_existing_loggers=False)

    def test_tax_engine_intra_inter_and_inclusive(self) -> None:
        intra = calculate_document_taxes(
            is_gst=True,
            business_state="Gujarat",
            place_of_supply="Gujarat",
            items=[{"name": "Widget", "hsnSac": "8471", "quantity": 2, "unitPrice": 500, "discountPercent": 0, "gstRate": 18}],
        )
        self.assertEqual(intra["supplyType"], "intra_state")
        self.assertEqual(intra["cgstTotal"], 90.0)
        self.assertEqual(intra["sgstTotal"], 90.0)
        self.assertEqual(intra["igstTotal"], 0.0)
        self.assertEqual(intra["grandTotal"], 1180.0)

        inter = calculate_document_taxes(
            is_gst=True,
            business_state="Gujarat",
            place_of_supply="Maharashtra",
            items=[{"name": "Widget", "hsnSac": "8471", "quantity": 1, "unitPrice": 1000, "discountPercent": 0, "gstRate": 18}],
        )
        self.assertEqual(inter["supplyType"], "inter_state")
        self.assertEqual(inter["cgstTotal"], 0.0)
        self.assertEqual(inter["sgstTotal"], 0.0)
        self.assertEqual(inter["igstTotal"], 180.0)
        self.assertEqual(inter["grandTotal"], 1180.0)

        inclusive = calculate_document_taxes(
            is_gst=True,
            business_state="Gujarat",
            place_of_supply="Gujarat",
            items=[{"name": "Inclusive", "quantity": 1, "unitPrice": 118, "gstRate": 18, "taxInclusive": True}],
        )
        self.assertEqual(inclusive["taxableTotal"], 100.0)
        self.assertEqual(inclusive["grandTotal"], 118.0)

        self.assertEqual(amount_to_indian_words(Decimal("1180.00")), "Rupees One Thousand One Hundred and Eighty Only")

    def test_html_renderer_escapes_xss_and_resolves_tokens(self) -> None:
        resolved = resolve_safe_tokens(
            "Buyer: {{customer_name}} | PO: {{po_number}} | Blocked: {{__proto__}}",
            {"customer_name": "<script>alert(1)</script>", "po_number": "PO-99", "__proto__": "bad"},
        )
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", resolved)
        self.assertIn("PO-99", resolved)
        self.assertNotIn("bad", resolved)

        doc_html = render_document_html(
            document_number="INV-2026-0001",
            paper_config={"widthMm": 210, "heightMm": 297},
            document_elements=[
                {"page": 1, "type": "custom_text", "x": 10, "y": 10, "width": 80, "height": 10, "content": "Invoice {{invoice_number}} for {{customer_name}}"},
                {"page": 1, "type": "product_table", "x": 10, "y": 30, "width": 190, "height": 50},
            ],
            snapshot={
                "isGst": True,
                "business": {"businessName": "Shree Enterprises"},
                "customer": {"customerName": "Aarav Traders"},
                "meta": {"issueDate": "2026-05-01", "placeOfSupply": "Gujarat"},
                "totals": {"subtotal": 1000, "grandTotal": 1180},
                "items": [{"name": "Scanner", "hsnSac": "8471", "quantity": 1, "unitPrice": 1000, "gstRate": 18, "lineTotal": 1180}],
                "customFields": {},
            },
        )
        self.assertIn("INV-2026-0001", doc_html)
        self.assertIn("Aarav Traders", doc_html)
        self.assertIn("Scanner", doc_html)

    def test_migration_and_orm_tables_match(self) -> None:
        entities_tree = ast.parse(ENTITIES_PATH.read_text(encoding="utf-8"))
        orm_tables: set[str] = set()
        for node in ast.walk(entities_tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "__tablename__" and isinstance(node.value, ast.Constant):
                        orm_tables.add(str(node.value.value))

        created_tables: set[str] = set()
        dropped_tables: set[str] = set()
        for mig_path in sorted(MIGRATIONS_DIR.glob("*.py")):
            mig_tree = ast.parse(mig_path.read_text(encoding="utf-8"))
            for node in ast.walk(mig_tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "op":
                    if node.func.attr == "create_table" and node.args and isinstance(node.args[0], ast.Constant):
                        created_tables.add(str(node.args[0].value))
                    elif node.func.attr == "drop_table" and node.args and isinstance(node.args[0], ast.Constant):
                        dropped_tables.add(str(node.args[0].value))
                if isinstance(node, ast.List) and len(node.elts) >= 20:
                    items = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
                    if "users" in items and "audit_logs" in items:
                        dropped_tables.update(items)

        self.assertEqual(len(orm_tables), 25)
        self.assertEqual(orm_tables, created_tables)
        self.assertEqual(orm_tables, dropped_tables)


if __name__ == "__main__":
    unittest.main()
