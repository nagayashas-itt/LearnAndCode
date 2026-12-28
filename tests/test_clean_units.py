from pathlib import Path
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

VYAPARTRACK_ROOT = str(Path(__file__).resolve().parent.parent)
if VYAPARTRACK_ROOT not in sys.path:
    sys.path.insert(0, VYAPARTRACK_ROOT)

from backend.core.exceptions import (
    AuthenticationError,
    ConflictError,
    ForbiddenOperationError,
    ResourceNotFoundError,
    ValidationError,
    register_exception_handlers,
)
from backend.services.customer_service import normalize_customer_phone
from backend.services.inventory_service import normalize_sizes, parse_sizes_list, resolve_product_image_url
from backend.services.pos_service import split_gst_inclusive
from backend.services.rule_engine import evaluate_low_stock_status, validate_cashier_discount
from database.models import Product


def test_split_gst_inclusive_preserves_exact_sum():
    inclusive_total = 1050.0
    taxable, gst_amount = split_gst_inclusive(inclusive_total, 5.0)
    assert round(taxable + gst_amount, 2) == inclusive_total
    assert taxable == 1000.0
    assert gst_amount == 50.0


def test_split_gst_inclusive_zero_rate_returns_full_taxable():
    taxable, gst_amount = split_gst_inclusive(799.0, 0.0)
    assert taxable == 799.0
    assert gst_amount == 0.0


def test_parse_sizes_list_deduplicates_case_insensitively_preserving_order():
    parsed = parse_sizes_list("S, m, M, L , s, XL")
    assert parsed == ["S", "m", "L", "XL"]
    assert normalize_sizes(["28", " 30 ", "28", "32"]) == "28, 30, 32"


def test_normalize_customer_phone_extracts_canonical_10_digits():
    phone_key, display_phone = normalize_customer_phone("+91 98765-43210")
    assert phone_key == "9876543210"
    assert display_phone == "+91 98765-43210"


def test_normalize_customer_phone_rejects_short_numbers():
    with pytest.raises(ValidationError):
        normalize_customer_phone("12345")


def test_evaluate_low_stock_status_detects_threshold_and_zero_stock():
    product = Product(store_id=1, sku="TST-1", name="Test Shirt", selling_price=500.0, low_stock_threshold=10)
    assert evaluate_low_stock_status(product, available_qty=0)["is_out_of_stock"] is True
    assert evaluate_low_stock_status(product, available_qty=9)["is_low_stock"] is True
    assert evaluate_low_stock_status(product, available_qty=10)["is_low_stock"] is False


def test_evaluate_low_stock_status_detects_weekly_demand_floor():
    product = Product(store_id=1, sku="TST-2", name="Test Kurta", selling_price=900.0, low_stock_threshold=5)
    # 20% of 100 weekly demand = 20 -> 15 available should trigger low stock even though threshold is 5.
    result = evaluate_low_stock_status(product, available_qty=15, avg_weekly_demand=100.0)
    assert result["is_low_stock"] is True


def test_validate_cashier_discount_blocks_excess_discount():
    product = Product(store_id=1, sku="TST-3", name="Denim", selling_price=1200.0, max_discount_pct=10.0)
    validate_cashier_discount(product, 10.0)
    with pytest.raises(ValidationError):
        validate_cashier_discount(product, 12.5)


@pytest.mark.parametrize(
    ("exc_cls", "expected_status"),
    [
        (ValidationError, 400),
        (AuthenticationError, 401),
        (ForbiddenOperationError, 403),
        (ResourceNotFoundError, 404),
        (ConflictError, 409),
    ],
)
def test_domain_exceptions_translate_to_expected_http_statuses(exc_cls, expected_status):
    probe_app = FastAPI()
    register_exception_handlers(probe_app)

    @probe_app.get("/probe")
    def _trigger_error():
        raise exc_cls("boom")

    client = TestClient(probe_app)
    response = client.get("/probe")
    assert response.status_code == expected_status
    assert response.json() == {"detail": "boom"}


def test_resolve_product_image_url_applies_custom_keyword_and_category_defaults():
    assert (
        resolve_product_image_url("SH-1", "Formal Shirt", "MENSWEAR", "https://cdn.example.com/shirt.jpg")
        == "https://cdn.example.com/shirt.jpg"
    )
    assert resolve_product_image_url("WN-1", "Fleece Winter Hoodie", "MENSWEAR") == "/static/images/products/jacket-07.jpg"
    assert resolve_product_image_url("NEW-9", "Festive Lehenga", "ETHNIC_WEAR") == "/static/images/products/saree-05.jpg"
