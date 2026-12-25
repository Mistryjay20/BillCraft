"""Database-free checks for the shipped organization-scoped template samples."""

from uuid import uuid4

from app.document_engine.default_templates import SAMPLE_TEMPLATES
from app.document_engine.html_renderer import get_paper_dimensions, render_document_html
from app.document_engine.schema_engine import validate_template_schema
from app.models.entities import Template, TemplateVersion
from app.services.sample_template_service import add_missing_sample_templates


EXPECTED_SAMPLES = {
    "gst_invoice": ("A4", 210, 297),
    "non_gst_invoice": ("A4", 210, 297),
    "retail_bill": ("THERMAL_80", 80, 210),
    "service_invoice": ("A4", 210, 297),
    "quotation": ("A4", 210, 297),
    "payment_receipt": ("A5", 148, 210),
}


class FakeRows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return list(self._rows)


class FakeDB:
    """Small in-memory SQLAlchemy session stand-in; never opens a connection."""

    def __init__(self, organization_id, existing=()):
        self.organization_id = organization_id
        self.existing = list(existing)
        self.added = []

    def execute(self, _statement):
        current = list(self.existing)
        current.extend(
            (item.document_type, item.name)
            for item in self.added
            if isinstance(item, Template) and item.organization_id == self.organization_id
        )
        return FakeRows(current)

    def add(self, value):
        self.added.append(value)

    def flush(self):
        for item in self.added:
            if isinstance(item, Template) and item.id is None:
                item.id = uuid4()


def _render(template):
    form_values = {}
    for field in template["formFields"]:
        field_id = field["fieldId"]
        form_values[field_id] = {
            "payment_mode": "Bank transfer",
            "reference_number": "QA-REF-001",
            "delivery_notes": "Synthetic delivery note",
            "cashier_name": "Sample Cashier",
            "project_title": "Sample Service Engagement",
            "service_period": "Sample Billing Period",
            "validity_days": 15,
        }.get(field_id, field.get("defaultValue", ""))

    return render_document_html(
        document_number="QA-DOC-001",
        paper_config=template["paperConfig"],
        document_elements=template["documentElements"],
        form_fields=template["formFields"],
        bindings=template["bindings"],
        styling=template["styling"],
        snapshot={
            "business": {
                "businessName": "QA Sample Business",
                "address": "100 Example Road, Sample City",
                "phone": "+91 90000 00000",
                "email": "billing@example.test",
                "gstin": "24AAACA1111A1Z1",
                "bankDetails": "Example Bank · Account ending 0001",
                "upiId": "sample@example",
                "defaultTerms": "Synthetic sample terms.",
            },
            "customer": {
                "customerName": "QA Sample Customer",
                "billingAddress": "200 Demo Street, Sample City",
                "phone": "+91 91111 11111",
                "gstin": "24AAACB2222B1Z2",
            },
            "meta": {
                "issueDate": "2026-12-03",
                "dueDate": "2026-12-18",
                "validUntil": "2026-12-18",
                "placeOfSupply": "Gujarat",
            },
            "totals": {
                "subtotal": 1000,
                "totalDiscount": 50,
                "cgstTotal": 85.5,
                "sgstTotal": 85.5,
                "igstTotal": 0,
                "grandTotal": 1121,
                "amountInWords": "One thousand one hundred twenty-one rupees only",
            },
            "items": [
                {
                    "name": "Synthetic sample item",
                    "description": "Not customer data",
                    "hsnCode": "0000",
                    "quantity": 2,
                    "unit": "Nos",
                    "unitPrice": 500,
                    "discountAmount": 50,
                    "gstRate": 18,
                    "taxableAmount": 950,
                    "lineTotal": 1121,
                }
            ],
            "customFields": form_values,
            "isGst": template["documentType"] != "non_gst_invoice",
        },
        is_preview=True,
    )


def test_all_document_types_and_paper_dimensions_are_supported():
    actual = {
        template["documentType"]: (
            template["paperConfig"]["size"],
            template["paperConfig"]["widthMm"],
            template["paperConfig"]["heightMm"],
        )
        for template in SAMPLE_TEMPLATES
    }
    assert actual == EXPECTED_SAMPLES
    assert {template["styling"].get("accentColor") for template in SAMPLE_TEMPLATES} == {"#2563EB"}


def test_each_sample_passes_backend_schema_validation():
    for template in SAMPLE_TEMPLATES:
        result = validate_template_schema(template)
        assert result["valid"], (template["documentType"], result)
        assert result["missingBindings"] == []


def test_each_sample_resolves_dynamic_fields_and_renders_printable_html():
    for template in SAMPLE_TEMPLATES:
        html = _render(template)
        dimensions = get_paper_dimensions(template["paperConfig"])
        assert "QA Sample Business" in html
        assert "QA Sample Customer" in html
        if any(element.get("type") == "product_table" for element in template["documentElements"]):
            assert "Synthetic sample item" in html
        else:
            assert "Amount Received" in html
        assert "{{" not in html
        assert f"{dimensions['widthMm']}mm" in html
        assert f"{dimensions['heightMm']}mm" in html
        if template["documentType"] in {"gst_invoice", "non_gst_invoice", "service_invoice", "quotation"}:
            assert "Example Bank" in html
        if template["documentType"] == "retail_bill":
            assert "Sample Cashier" in html
        if template["documentType"] == "service_invoice":
            assert "Sample Service Engagement" in html
            assert "Sample Billing Period" in html
        if template["documentType"] == "quotation":
            assert "15 days" in html
        if template["documentType"] == "payment_receipt":
            assert "Invoice / Transaction Ref" in html
            assert "QA-REF-001" in html


def test_seeding_reuses_gst_and_is_idempotent_per_organization():
    organization_id = uuid4()
    owner_id = uuid4()
    gst_sample = next(t for t in SAMPLE_TEMPLATES if t["documentType"] == "gst_invoice")
    db = FakeDB(organization_id, existing=[("gst_invoice", gst_sample["name"])])

    first_run = add_missing_sample_templates(db, organization_id, owner_id)
    second_run = add_missing_sample_templates(db, organization_id, owner_id)

    assert len(first_run) == 5
    assert second_run == []
    templates = [item for item in db.added if isinstance(item, Template)]
    versions = [item for item in db.added if isinstance(item, TemplateVersion)]
    assert len(templates) == 5
    assert len(versions) == 5
    assert all(template.organization_id == organization_id for template in templates)
    assert all(
        (template.document_type, template.name) != ("gst_invoice", gst_sample["name"])
        for template in templates
    )


def test_samples_are_created_in_the_requested_organization_only():
    first_org, second_org = uuid4(), uuid4()
    first_db, second_db = FakeDB(first_org), FakeDB(second_org)

    first = add_missing_sample_templates(first_db, first_org, uuid4())
    second = add_missing_sample_templates(second_db, second_org, uuid4())

    assert len(first) == len(second) == 6
    assert {template.organization_id for template in first} == {first_org}
    assert {template.organization_id for template in second} == {second_org}
