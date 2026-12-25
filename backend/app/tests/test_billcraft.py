from decimal import Decimal
from app.services.tax_service import calculate_document_taxes, amount_to_indian_words
from app.document_engine.html_renderer import resolve_safe_tokens


def test_intra_state_gst_calculation():
    result = calculate_document_taxes(
        is_gst=True,
        business_state="Gujarat",
        place_of_supply="Gujarat",
        items=[{"name": "Office Chair", "hsnSac": "9401", "quantity": 2, "unitPrice": 5000, "gstRate": 18}],
    )
    assert result["supplyType"] == "intra_state"
    assert result["subtotal"] == 10000.0
    assert result["cgstTotal"] == 900.0
    assert result["sgstTotal"] == 900.0
    assert result["igstTotal"] == 0.0
    assert result["grandTotal"] == 11800.0
    assert result["amountInWords"] == "Rupees Eleven Thousand Eight Hundred Only"


def test_inter_state_igst_calculation():
    result = calculate_document_taxes(
        is_gst=True,
        business_state="Gujarat",
        place_of_supply="Maharashtra",
        items=[{"name": "LED Monitor", "hsnSac": "8528", "quantity": 1, "unitPrice": 10000, "gstRate": 18}],
    )
    assert result["supplyType"] == "inter_state"
    assert result["cgstTotal"] == 0.0
    assert result["sgstTotal"] == 0.0
    assert result["igstTotal"] == 1800.0
    assert result["grandTotal"] == 11800.0


def test_tax_inclusive_pricing():
    result = calculate_document_taxes(
        is_gst=True,
        business_state="Gujarat",
        place_of_supply="Gujarat",
        items=[{"name": "Item", "quantity": 1, "unitPrice": 1180, "gstRate": 18, "taxInclusive": True}],
    )
    assert result["taxableTotal"] == 1000.0
    assert result["totalTax"] == 180.0
    assert result["grandTotal"] == 1180.0


def test_safe_token_interpolation_blocks_xss():
    rendered = resolve_safe_tokens("Customer: {{customer_name}} | {{__proto__}}", {"customer_name": "<script>alert(1)</script>"})
    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered
    assert amount_to_indian_words(Decimal("11800")) == "Rupees Eleven Thousand Eight Hundred Only"


def test_local_storage_ignores_optional_s3_and_does_not_init_s3(tmp_path, monkeypatch):
    import sys
    from app.core.config import Settings
    from app.storage.driver import LocalStorageDriver, get_storage_driver

    monkeypatch.setitem(sys.modules, "boto3", None)
    cfg = Settings(
        STORAGE_DRIVER="local",
        LOCAL_STORAGE_DIR=str(tmp_path / "billcraft-local"),
        S3_BUCKET=None,
        S3_REGION=None,
        S3_ENDPOINT_URL=None,
        S3_ACCESS_KEY_ID=None,
        S3_SECRET_ACCESS_KEY=None,
    )
    driver = get_storage_driver(cfg)
    assert isinstance(driver, LocalStorageDriver)
    assert driver.driver_name == "local"

    key = "documents/org1/invoices/INV-1.pdf"
    driver.save_bytes(key, b"%PDF-1.4 test")
    assert driver.exists(key)
    assert driver.read_bytes(key) == b"%PDF-1.4 test"
    assert (tmp_path / "billcraft-local" / key).is_file()


def test_s3_storage_requires_bucket_and_validates_credentials_only_in_s3_mode():
    import pytest
    from app.core.config import Settings

    with pytest.raises(ValueError, match="S3_BUCKET"):
        Settings(STORAGE_DRIVER="s3", S3_BUCKET=None)

    with pytest.raises(ValueError, match="S3_ACCESS_KEY_ID"):
        Settings(
            STORAGE_DRIVER="s3",
            S3_BUCKET="billcraft-pdfs",
            S3_ENDPOINT_URL="https://demo.r2.cloudflarestorage.com",
            S3_ACCESS_KEY_ID=None,
            S3_SECRET_ACCESS_KEY=None,
        )

    cfg = Settings(
        STORAGE_DRIVER="s3",
        S3_BUCKET="billcraft-pdfs",
        S3_REGION="auto",
        S3_ENDPOINT_URL="https://demo.r2.cloudflarestorage.com",
        S3_ACCESS_KEY_ID="test-access-key",
        S3_SECRET_ACCESS_KEY="test-secret-key",
    )
    assert cfg.STORAGE_DRIVER == "s3"
    assert cfg.S3_BUCKET == "billcraft-pdfs"

