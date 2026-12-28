from datetime import date, timedelta


class VyaparTrackTestApi:
    """Domain-specific test helper wrapping HTTP API calls for readable E2E assertions."""

    def __init__(self, test_env: dict):
        self.client = test_env["client"]
        self.admin_headers = test_env["admin_headers"]
        self.cashier_headers = test_env["cashier_headers"]
        self.customer_headers = test_env["customer_headers"]
        self.customer_id = test_env["customer_id"]
        self.store1_id = test_env["store1_id"]
        self.store2_id = test_env["store2_id"]

    def create_vendor(self, name: str, whatsapp_number: str = "", **extra):
        payload = {"name": name, "whatsapp_number": whatsapp_number, **extra}
        return self.client.post(
            f"/api/v1/stores/{self.store1_id}/vendors", json=payload, headers=self.admin_headers
        )

    def create_product(self, sku: str, name: str, selling_price: float, **extra):
        payload = {"sku": sku, "name": name, "selling_price": selling_price, **extra}
        return self.client.post(
            f"/api/v1/stores/{self.store1_id}/products", json=payload, headers=self.admin_headers
        )

    def add_batch(self, product_id: int, quantity: int, **extra):
        payload = {"product_id": product_id, "quantity": quantity, **extra}
        return self.client.post(
            f"/api/v1/stores/{self.store1_id}/batches", json=payload, headers=self.admin_headers
        )

    def get_inventory(self):
        return self.client.get(
            f"/api/v1/stores/{self.store1_id}/inventory", headers=self.admin_headers
        ).json()

    def get_inventory_item(self, product_id: int):
        return next(item for item in self.get_inventory() if item["id"] == product_id)

    def create_pos_sale(self, items: list[dict], payment_method: str = "CASH", **extra):
        payload = {"items": items, "payment_method": payment_method, **extra}
        return self.client.post(
            f"/api/v1/stores/{self.store1_id}/sales/pos", json=payload, headers=self.cashier_headers
        )

    def return_sale(self, sale_id: int, sale_item_id: int, qty_to_return: int, reason: str):
        payload = {
            "items": [{"sale_item_id": sale_item_id, "qty_to_return": qty_to_return}],
            "reason": reason,
        }
        return self.client.post(
            f"/api/v1/stores/{self.store1_id}/sales/{sale_id}/return",
            json=payload,
            headers=self.cashier_headers,
        )

    def place_online_order(
        self,
        items: list[dict],
        customer_name: str,
        customer_phone: str,
        delivery_address: str,
        payment_method: str = "UPI",
        headers: dict | None = None,
    ):
        payload = {
            "items": items,
            "customer_name": customer_name,
            "customer_phone": customer_phone,
            "delivery_address": delivery_address,
            "payment_method": payment_method,
        }
        return self.client.post(
            f"/api/v1/storefront/{self.store1_id}/orders", json=payload, headers=headers
        )


def test_multistore_cashier_isolation(test_env):
    api = VyaparTrackTestApi(test_env)
    response = api.client.get(
        f"/api/v1/stores/{api.store2_id}/inventory", headers=api.cashier_headers
    )
    assert response.status_code == 403


def test_multivendor_lowest_price_fifo_and_partial_returns(test_env):
    api = VyaparTrackTestApi(test_env)
    expensive_vendor = api.create_vendor("Beta Garments", "919900445566").json()
    cheap_vendor = api.create_vendor("Alpha Textiles", "919900112233").json()

    shirt = api.create_product(
        "SHIRT-01",
        "Cotton Formal Shirt",
        750.0,
        category="MENSWEAR",
        gst_rate=10.0,
        max_discount_pct=10.0,
        low_stock_threshold=5,
        is_visible_on_ui=True,
    ).json()
    saree = api.create_product(
        "SAREE-01",
        "Silk Festive Saree",
        2000.0,
        category="ETHNIC_WEAR",
        gst_rate=5.0,
        max_discount_pct=10.0,
        low_stock_threshold=5,
        is_visible_on_ui=True,
    ).json()

    # Older batch from Beta @ Rs.500 (qty 5), newer batch from Alpha @ Rs.400 (qty 5)
    api.add_batch(shirt["id"], 5, vendor_id=expensive_vendor["id"], cost_price=500.0)
    api.add_batch(shirt["id"], 5, vendor_id=cheap_vendor["id"], cost_price=400.0)
    api.add_batch(saree["id"], 10, vendor_id=cheap_vendor["id"], cost_price=1500.0)

    comparison_res = api.client.get(
        f"/api/v1/stores/{api.store1_id}/products/{shirt['id']}/vendors",
        headers=api.admin_headers,
    )
    assert comparison_res.status_code == 200
    assert comparison_res.json()["lowest_price_vendor"]["vendor_name"] == "Alpha Textiles"
    assert comparison_res.json()["lowest_price_vendor"]["latest_cost_price"] == 400.0

    rejected_sale = api.create_pos_sale(
        [{"product_id": shirt["id"], "qty": 1, "discount_pct": 25.0}],
        payment_method="CASH",
        customer_phone="9876543210",
    )
    assert rejected_sale.status_code == 400

    # GST-inclusive prices: 6 Shirts (4500, 10% GST -> 4090.91 taxable) + 2 Sarees (4000, 5% GST -> 3809.52 taxable)
    sale_res = api.create_pos_sale(
        [
            {"product_id": shirt["id"], "qty": 6, "discount_pct": 0.0},
            {"product_id": saree["id"], "qty": 2, "discount_pct": 0.0},
        ],
        payment_method="UPI",
        customer_phone="9876543210",
    )
    assert sale_res.status_code == 201
    sale = sale_res.json()
    assert sale["status"] == "DELIVERED"
    assert sale["total_amount"] == 8500.0
    assert sale["total_cost"] == 5900.0
    assert sale["subtotal"] == 7900.43
    assert sale["gst_amount"] == 599.57
    assert sale["gross_profit"] == 2000.43
    assert len(sale["alerts"]) == 1
    assert "Alpha Textiles" in sale["alerts"][0]["message"]

    # Partial return of 2 Shirts restores 1 @ 400 + 1 @ 500 = 900 cost
    shirt_sale_item = next(item for item in sale["items"] if item["product_id"] == shirt["id"])
    return_res = api.return_sale(sale["id"], shirt_sale_item["id"], 2, "Size exchange")
    assert return_res.status_code == 200
    returned_sale = return_res.json()
    assert returned_sale["status"] == "DELIVERED"
    assert returned_sale["total_amount"] == 7000.0
    assert returned_sale["total_cost"] == 5000.0
    assert returned_sale["subtotal"] == 6536.79
    assert returned_sale["gross_profit"] == 1536.79
    assert api.get_inventory_item(shirt["id"])["available_qty"] == 6


def test_storefront_ui_visibility_preview_and_online_delivery(test_env):
    api = VyaparTrackTestApi(test_env)
    visible_product = api.create_product(
        "KURTI-01", "Printed Cotton Kurti", 500.0, category="WOMENSWEAR", gst_rate=5.0, is_visible_on_ui=True
    ).json()
    hidden_product = api.create_product(
        "TAG-01", "Internal Garment Hanger", 30.0, category="OTHERS", gst_rate=5.0, is_visible_on_ui=False
    ).json()
    api.add_batch(visible_product["id"], 30, cost_price=320.0)
    api.add_batch(hidden_product["id"], 30, cost_price=15.0)

    storefront = api.client.get(f"/api/v1/storefront/{api.store1_id}").json()
    catalog_names = [item["name"] for item in storefront["products"]]
    assert "Printed Cotton Kurti" in catalog_names
    assert "Internal Garment Hanger" not in catalog_names

    unauth_order = api.place_online_order(
        [{"product_id": visible_product["id"], "qty": 1}],
        "Guest",
        "919876543210",
        "Guest Address 1",
    )
    assert unauth_order.status_code == 401

    hidden_order = api.place_online_order(
        [{"product_id": hidden_product["id"], "qty": 1}],
        "Customer A",
        "919876543210",
        "Customer Delivery Address 1",
        headers=api.customer_headers,
    )
    assert hidden_order.status_code == 404

    api.client.patch(
        f"/api/v1/stores/{api.store1_id}/ui-settings",
        json={"ui_enabled": False, "ui_theme_color": "#0F766E"},
        headers=api.admin_headers,
    )
    assert api.client.get(f"/api/v1/storefront/{api.store1_id}").status_code == 403
    preview_res = api.client.get(
        f"/api/v1/storefront/{api.store1_id}?preview=true", headers=api.admin_headers
    )
    assert preview_res.status_code == 200
    assert preview_res.json()["store"]["ui_theme_color"] == "#0F766E"

    api.client.patch(
        f"/api/v1/stores/{api.store1_id}/ui-settings", json={"ui_enabled": True}, headers=api.admin_headers
    )
    estimate_res = api.client.post(
        f"/api/v1/storefront/{api.store1_id}/bulk-estimate",
        json={
            "product_id": visible_product["id"],
            "requested_qty": 10,
            "is_inquiry": True,
            "customer_contact": "919876543210",
        },
    )
    assert estimate_res.status_code == 200
    assert estimate_res.json()["estimated_total"] == 5000.0
    assert estimate_res.json()["taxable_amount"] == 4761.9
    assert estimate_res.json()["gst_amount"] == 238.1

    online_order = api.place_online_order(
        [{"product_id": visible_product["id"], "qty": 4}],
        "Customer A",
        "919876543210",
        "Customer Delivery Address 1",
        headers=api.customer_headers,
    ).json()
    assert online_order["channel"] == "ONLINE"
    assert online_order["status"] == "PLACED"
    assert online_order["customer_id"] == api.customer_id

    my_orders = api.client.get(
        f"/api/v1/storefront/{api.store1_id}/my-orders", headers=api.customer_headers
    )
    assert my_orders.status_code == 200
    assert len(my_orders.json()) == 1

    for next_status in ("PACKED", "OUT_FOR_DELIVERY", "DELIVERED"):
        update_res = api.client.patch(
            f"/api/v1/stores/{api.store1_id}/sales/{online_order['id']}/status",
            json={"status": next_status},
            headers=api.admin_headers,
        )
        assert update_res.status_code == 200
        assert update_res.json()["status"] == next_status

    summary = api.client.get(
        f"/api/v1/stores/{api.store1_id}/analytics/daily-summary", headers=api.admin_headers
    ).json()
    assert summary["online_orders_count"] == 1
    assert summary["bulk_order_intents"] == 1


def test_missing_cost_full_return_online_cancel_and_duplicate_guard(test_env):
    api = VyaparTrackTestApi(test_env)
    shawl = api.create_product(
        "OLD-SHAWL-01",
        "Old Label Woollen Shawl",
        600.0,
        category="WINTER_WEAR",
        gst_rate=5.0,
        is_visible_on_ui=True,
    ).json()

    api.add_batch(shawl["id"], 10, is_cost_unknown=True)
    summary = api.client.get(
        f"/api/v1/stores/{api.store1_id}/analytics/daily-summary", headers=api.admin_headers
    ).json()
    assert any(entry["product_id"] == shawl["id"] for entry in summary["missing_cost_items"])

    cost_fix = api.client.patch(
        f"/api/v1/stores/{api.store1_id}/products/{shawl['id']}/cost-price",
        json={"cost_price": 350.0},
        headers=api.admin_headers,
    )
    assert cost_fix.status_code == 200
    assert cost_fix.json()["is_cost_unknown"] is False

    sale = api.create_pos_sale(
        [{"product_id": shawl["id"], "qty": 2}], payment_method="CASH", customer_phone="9876500001"
    ).json()
    duplicate_sale = api.create_pos_sale(
        [{"product_id": shawl["id"], "qty": 2}], payment_method="CASH", customer_phone="9876500001"
    )
    assert duplicate_sale.status_code == 409

    full_return = api.return_sale(sale["id"], sale["items"][0]["id"], 2, "Full return")
    assert full_return.status_code == 200
    assert full_return.json()["status"] == "RETURNED"
    assert full_return.json()["gross_profit"] == 0.0

    online_order = api.place_online_order(
        [{"product_id": shawl["id"], "qty": 3}],
        "Customer B",
        "919876543210",
        "Customer Delivery Address 2",
        headers=api.customer_headers,
    ).json()
    cancel_res = api.client.patch(
        f"/api/v1/stores/{api.store1_id}/sales/{online_order['id']}/status",
        json={"status": "CANCELLED"},
        headers=api.admin_headers,
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"
    assert api.get_inventory_item(shawl["id"])["available_qty"] == 10


def test_password_reset_and_email_change_via_mail_verification(test_env):
    client = test_env["client"]

    reset_req = client.post("/api/v1/auth/password-reset/request", json={"email": "admin@test.in"})
    assert reset_req.status_code == 200
    reset_otp = reset_req.json()["dev_otp_code"]
    assert len(reset_otp) == 6

    bad_confirm = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "admin@test.in", "code": "000000", "new_password": "NewAdmin@999"},
    )
    assert bad_confirm.status_code == 400

    ok_confirm = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "admin@test.in", "code": reset_otp, "new_password": "NewAdmin@999"},
    )
    assert ok_confirm.status_code == 200

    reuse_confirm = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "admin@test.in", "code": reset_otp, "new_password": "Another@999"},
    )
    assert reuse_confirm.status_code == 400

    assert client.post("/api/v1/auth/login", json={"email": "admin@test.in", "password": "Pass@123"}).status_code == 401
    assert (
        client.post("/api/v1/auth/login", json={"email": "admin@test.in", "password": "NewAdmin@999"}).status_code
        == 200
    )

    bad_email_req = client.post(
        "/api/v1/auth/email-change/request",
        json={"current_email": "admin@test.in", "current_password": "WrongPassword", "new_email": "owner@apparel.in"},
    )
    assert bad_email_req.status_code == 401

    email_req = client.post(
        "/api/v1/auth/email-change/request",
        json={"current_email": "admin@test.in", "current_password": "NewAdmin@999", "new_email": "owner@apparel.in"},
    )
    assert email_req.status_code == 200
    assert email_req.json()["recipient"] == "owner@apparel.in"
    email_otp = email_req.json()["dev_otp_code"]

    email_confirm = client.post(
        "/api/v1/auth/email-change/confirm",
        json={"current_email": "admin@test.in", "new_email": "owner@apparel.in", "code": email_otp},
    )
    assert email_confirm.status_code == 200
    assert email_confirm.json()["user"]["email"] == "owner@apparel.in"

    assert (
        client.post("/api/v1/auth/login", json={"email": "admin@test.in", "password": "NewAdmin@999"}).status_code
        == 401
    )
    assert (
        client.post("/api/v1/auth/login", json={"email": "owner@apparel.in", "password": "NewAdmin@999"}).status_code
        == 200
    )


def test_apparel_sizes_management_and_order_validation(test_env):
    api = VyaparTrackTestApi(test_env)
    pants_res = api.create_product(
        "PANT-01",
        "Chino Formal Trousers",
        1299.0,
        category="MENSWEAR",
        gst_rate=5.0,
        available_sizes="30, 32, 34",
        is_visible_on_ui=True,
    )
    assert pants_res.status_code == 201
    pants = pants_res.json()
    assert pants["available_sizes"] == ["30", "32", "34"]

    api.add_batch(pants["id"], 10, cost_price=700.0)
    size_update = api.client.patch(
        f"/api/v1/stores/{api.store1_id}/products/{pants['id']}/sizes",
        json={"available_sizes": "30, 32, 36"},
        headers=api.admin_headers,
    )
    assert size_update.status_code == 200
    assert size_update.json()["available_sizes"] == ["30", "32", "36"]

    storefront = api.client.get(f"/api/v1/storefront/{api.store1_id}").json()
    storefront_pants = next(item for item in storefront["products"] if item["id"] == pants["id"])
    assert storefront_pants["available_sizes"] == ["30", "32", "36"]

    invalid_size_order = api.place_online_order(
        [{"product_id": pants["id"], "qty": 1, "selected_size": "34"}],
        "Customer A",
        "919876543210",
        "Customer Delivery Address 1",
        headers=api.customer_headers,
    )
    assert invalid_size_order.status_code == 400

    valid_size_order = api.place_online_order(
        [{"product_id": pants["id"], "qty": 1, "selected_size": "32"}],
        "Customer A",
        "919876543210",
        "Customer Delivery Address 1",
        headers=api.customer_headers,
    )
    assert valid_size_order.status_code == 201
    assert valid_size_order.json()["items"][0]["selected_size"] == "32"


def test_admin_profile_store_profile_and_password_update(test_env):
    api = VyaparTrackTestApi(test_env)
    profile_res = api.client.patch(
        "/api/v1/auth/me",
        json={
            "name": "Ramesh Kumar Sharma",
            "business_title": "Founder & Proprietor",
            "phone": "9876543210",
            "avatar_url": "https://example.com/avatar.jpg",
        },
        headers=api.admin_headers,
    )
    assert profile_res.status_code == 200
    profile_body = profile_res.json()
    assert profile_body["name"] == "Ramesh Kumar Sharma"
    assert profile_body["business_title"] == "Founder & Proprietor"
    assert profile_body["phone"] == "9876543210"
    assert profile_body["avatar_url"] == "https://example.com/avatar.jpg"

    me_body = api.client.get("/api/v1/auth/me", headers=api.admin_headers).json()
    assert me_body["name"] == "Ramesh Kumar Sharma"
    assert me_body["business_title"] == "Founder & Proprietor"

    forbidden_store_update = api.client.patch(
        f"/api/v1/stores/{api.store1_id}",
        json={"name": "Cashier Hijack", "city": "Jaipur"},
        headers=api.cashier_headers,
    )
    assert forbidden_store_update.status_code == 403

    store_update = api.client.patch(
        f"/api/v1/stores/{api.store1_id}",
        json={"name": "Royal Apparel Flagship", "city": "Jaipur", "address": "MI Road", "phone": "9111122222"},
        headers=api.admin_headers,
    )
    assert store_update.status_code == 200
    assert store_update.json()["name"] == "Royal Apparel Flagship"
    assert api.client.get(f"/api/v1/stores/{api.store1_id}").json()["address"] == "MI Road"

    assert (
        api.client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "WrongPass", "new_password": "NewPass@2026"},
            headers=api.admin_headers,
        ).status_code
        == 401
    )
    assert (
        api.client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "Pass@123", "new_password": "NewPass@2026"},
            headers=api.admin_headers,
        ).status_code
        == 200
    )
    assert (
        api.client.post("/api/v1/auth/login", json={"email": "admin@test.in", "password": "NewPass@2026"}).status_code
        == 200
    )


def test_per_size_inventory_quantities_and_fifo(test_env):
    api = VyaparTrackTestApi(test_env)
    shirt = api.create_product(
        "SHIRT-SZ-01",
        "Linen Formal Shirt",
        999.0,
        category="MENSWEAR",
        gst_rate=5.0,
        available_sizes="S, M, L",
        is_visible_on_ui=True,
    ).json()

    size_stock_res = api.client.put(
        f"/api/v1/stores/{api.store1_id}/products/{shirt['id']}/size-stock",
        json={
            "available_sizes": ["S", "M", "L"],
            "size_quantities": {"S": 5, "M": 10, "L": 3},
            "cost_price": 500.0,
        },
        headers=api.admin_headers,
    )
    assert size_stock_res.status_code == 200
    assert size_stock_res.json()["size_stock"] == {"S": 5, "M": 10, "L": 3}
    assert size_stock_res.json()["available_qty"] == 18

    batch_xl = api.add_batch(shirt["id"], 4, size="XL", cost_price=520.0)
    assert batch_xl.status_code == 201
    assert batch_xl.json()["size"] == "XL"

    storefront = api.client.get(f"/api/v1/storefront/{api.store1_id}").json()
    storefront_shirt = next(item for item in storefront["products"] if item["id"] == shirt["id"])
    assert storefront_shirt["has_size_tracking"] is True
    assert storefront_shirt["size_stock"] == {"S": 5, "M": 10, "L": 3, "XL": 4}
    assert storefront_shirt["available_qty"] == 22

    # Ordering 4 units of Size L (only 3 left) fails even though total stock is 22
    oversized_order = api.place_online_order(
        [{"product_id": shirt["id"], "qty": 4, "selected_size": "L"}],
        "Customer Size Check",
        "919876543210",
        "MG Road, Bengaluru",
        headers=api.customer_headers,
    )
    assert oversized_order.status_code == 400

    pos_medium = api.create_pos_sale(
        [{"product_id": shirt["id"], "qty": 2, "selected_size": "M"}],
        payment_method="CASH",
        customer_phone="9876500002",
    )
    assert pos_medium.status_code == 201
    after_sale = api.get_inventory_item(shirt["id"])
    assert after_sale["size_stock"] == {"S": 5, "M": 8, "L": 3, "XL": 4}
    assert after_sale["available_qty"] == 20

    sale_item_id = pos_medium.json()["items"][0]["id"]
    return_res = api.return_sale(pos_medium.json()["id"], sale_item_id, 1, "Size exchange")
    assert return_res.status_code == 200
    after_return = api.get_inventory_item(shirt["id"])
    assert after_return["size_stock"] == {"S": 5, "M": 9, "L": 3, "XL": 4}

    bulk_estimate_l = api.client.post(
        f"/api/v1/storefront/{api.store1_id}/bulk-estimate",
        json={"product_id": shirt["id"], "requested_qty": 5, "selected_size": "L"},
    )
    assert bulk_estimate_l.status_code == 200
    assert bulk_estimate_l.json()["available_qty"] == 3
    assert bulk_estimate_l.json()["in_stock"] is False


def test_vendor_product_mapping_and_lowest_price_ranking(test_env):
    api = VyaparTrackTestApi(test_env)
    jacket = api.create_product(
        "JKT-MAP-01",
        "Quilted Denim Jacket",
        1799.0,
        category="WINTER_WEAR",
        gst_rate=12.0,
        is_visible_on_ui=True,
    ).json()

    metro_res = api.create_vendor(
        "Metro Denim Co",
        "919900011111",
        product_id=jacket["id"],
        supply_price=950.0,
    )
    assert metro_res.status_code == 201

    prime_id = api.create_vendor("Prime Apparel Suppliers", "919900022222").json()["id"]
    mapping_res = api.client.post(
        f"/api/v1/stores/{api.store1_id}/vendor-mappings",
        json={"vendor_id": prime_id, "product_id": jacket["id"], "supply_price": 840.0},
        headers=api.admin_headers,
    )
    assert mapping_res.status_code == 201
    assert mapping_res.json()["supply_price"] == 840.0

    vendors_list = api.client.get(
        f"/api/v1/stores/{api.store1_id}/vendors", headers=api.admin_headers
    ).json()
    prime_row = next(vendor for vendor in vendors_list if vendor["id"] == prime_id)
    assert len(prime_row["mapped_products"]) == 1
    assert prime_row["mapped_products"][0]["supply_price"] == 840.0

    comparison = api.client.get(
        f"/api/v1/stores/{api.store1_id}/products/{jacket['id']}/vendors",
        headers=api.admin_headers,
    ).json()
    assert comparison["lowest_price_vendor"]["vendor_name"] == "Prime Apparel Suppliers"
    assert comparison["lowest_price_vendor"]["latest_cost_price"] == 840.0
    assert comparison["lowest_price_vendor"]["avg_cost_price"] == 840.0
    assert comparison["lowest_price_vendor"]["batches_supplied"] == 0

    unmap_res = api.client.delete(
        f"/api/v1/stores/{api.store1_id}/vendor-mappings/{prime_id}/{jacket['id']}",
        headers=api.admin_headers,
    )
    assert unmap_res.status_code == 200
    after_unmap = api.client.get(
        f"/api/v1/stores/{api.store1_id}/products/{jacket['id']}/vendors",
        headers=api.admin_headers,
    ).json()
    assert after_unmap["lowest_price_vendor"]["vendor_name"] == "Metro Denim Co"


def test_previous_sales_date_and_channel_filters(test_env):
    api = VyaparTrackTestApi(test_env)
    polo = api.create_product("TEE-HIST-1", "Cotton Polo", 600.0, gst_rate=5.0).json()
    api.add_batch(polo["id"], 10, cost_price=300.0)

    sale_res = api.create_pos_sale(
        [{"product_id": polo["id"], "qty": 2}],
        payment_method="UPI",
        customer_name="Previous Buyer",
        customer_phone="9876500003",
    )
    assert sale_res.status_code == 201
    sale_day = sale_res.json()["created_at"][:10]

    in_range = api.client.get(
        f"/api/v1/stores/{api.store1_id}/sales?start_date={sale_day}&end_date={sale_day}&limit=50",
        headers=api.admin_headers,
    )
    assert in_range.status_code == 200
    assert any(sale["customer_name"] == "Previous Buyer" for sale in in_range.json())

    future_day = (date.today() + timedelta(days=5)).isoformat()
    out_of_range = api.client.get(
        f"/api/v1/stores/{api.store1_id}/sales?start_date={future_day}&end_date={future_day}",
        headers=api.admin_headers,
    )
    assert out_of_range.status_code == 200
    assert out_of_range.json() == []


def test_compulsory_phone_and_repeat_customer_mapping(test_env):
    api = VyaparTrackTestApi(test_env)
    kurta = api.create_product(
        "CUST-01", "Festive Cotton Kurta", 1000.0, gst_rate=5.0, is_visible_on_ui=True
    ).json()
    api.add_batch(kurta["id"], 20, cost_price=500.0)

    assert (
        api.create_pos_sale([{"product_id": kurta["id"], "qty": 1}], customer_name="No Phone").status_code == 422
    )
    assert (
        api.create_pos_sale([{"product_id": kurta["id"], "qty": 1}], customer_phone="12345").status_code == 422
    )
    assert (
        api.place_online_order(
            [{"product_id": kurta["id"], "qty": 1}],
            "Short Phone",
            "99999",
            "MG Road Bengaluru",
            headers=api.customer_headers,
        ).status_code
        == 422
    )

    first_sale = api.create_pos_sale(
        [{"product_id": kurta["id"], "qty": 1}],
        payment_method="CASH",
        customer_name="Ananya Rao",
        customer_phone="9876512345",
    )
    assert first_sale.status_code == 201
    store_customer_id = first_sale.json()["store_customer_id"]
    assert store_customer_id is not None

    repeat_sale = api.create_pos_sale(
        [{"product_id": kurta["id"], "qty": 2}],
        payment_method="UPI",
        customer_name="Walk-in Customer",
        customer_phone="+91 98765-12345",
    )
    assert repeat_sale.status_code == 201
    assert repeat_sale.json()["store_customer_id"] == store_customer_id
    assert repeat_sale.json()["customer_name"] == "Ananya Rao"

    lookup = api.client.get(
        f"/api/v1/stores/{api.store1_id}/customers/lookup?phone=9876512345",
        headers=api.cashier_headers,
    ).json()
    assert lookup["found"] is True
    assert lookup["customer"]["id"] == store_customer_id
    assert lookup["customer"]["total_orders"] == 2
    assert lookup["customer"]["total_spent"] == 3000.0

    customers = api.client.get(
        f"/api/v1/stores/{api.store1_id}/customers", headers=api.admin_headers
    ).json()
    matching_profiles = [row for row in customers if row["phone_key"] == "9876512345"]
    assert len(matching_profiles) == 1


def test_public_registration_restricted_and_admin_staff_provisioning(test_env):
    api = VyaparTrackTestApi(test_env)

    # Anonymous callers cannot self-register as ADMIN or CASHIER
    for blocked_role in ("ADMIN", "CASHIER"):
        blocked = api.client.post(
            "/api/v1/auth/register",
            json={
                "name": "Unauthorized Staff",
                "email": f"{blocked_role.lower()}@rogue.in",
                "password": "Password@123",
                "role": blocked_role,
                "store_id": api.store1_id,
            },
        )
        assert blocked.status_code == 403

    # Anonymous callers can self-register as CUSTOMER
    customer_res = api.client.post(
        "/api/v1/auth/register",
        json={
            "name": "New Buyer",
            "email": "buyer@shop.in",
            "password": "Password@123",
            "role": "CUSTOMER",
        },
    )
    assert customer_res.status_code == 201
    assert customer_res.json()["role"] == "CUSTOMER"

    # Cashiers and customers cannot provision staff accounts
    forbidden_staff = api.client.post(
        "/api/v1/auth/users",
        json={
            "name": "Store Staff",
            "email": "staff2@shop.in",
            "password": "Password@123",
            "role": "CASHIER",
            "store_id": api.store1_id,
        },
        headers=api.cashier_headers,
    )
    assert forbidden_staff.status_code == 403

    # Authenticated Admin can provision CASHIER and ADMIN accounts
    cashier_res = api.client.post(
        "/api/v1/auth/users",
        json={
            "name": "Store Staff",
            "email": "staff2@shop.in",
            "password": "Password@123",
            "role": "CASHIER",
            "store_id": api.store1_id,
        },
        headers=api.admin_headers,
    )
    assert cashier_res.status_code == 201
    assert cashier_res.json()["role"] == "CASHIER"
    assert cashier_res.json()["store_id"] == api.store1_id


def test_order_tracking_ownership_malformed_jwt_and_missing_vendor_reorder(test_env):
    import jwt
    from backend.core.config import JWT_ALGORITHM, SECRET_KEY

    api = VyaparTrackTestApi(test_env)
    product = api.create_product("SEC-01", "Silk Kurta", 950.0, gst_rate=5.0, is_visible_on_ui=True).json()
    api.add_batch(product["id"], 10, cost_price=500.0)

    # Reorder without any linked vendor returns 404 instead of 200 error dict
    reorder_res = api.client.post(
        f"/api/v1/stores/{api.store1_id}/analytics/whatsapp-reorder?product_id={product['id']}&reorder_qty=10",
        headers=api.admin_headers,
    )
    assert reorder_res.status_code == 404

    order = api.place_online_order(
        [{"product_id": product["id"], "qty": 1}],
        "Primary Buyer",
        "9876511111",
        "MG Road Bengaluru",
        headers=api.customer_headers,
    ).json()

    # Unauthenticated order tracking is blocked (401)
    assert api.client.get(f"/api/v1/storefront/{api.store1_id}/orders/{order['id']}").status_code == 401

    # Another customer cannot view someone else's order (403)
    api.client.post(
        "/api/v1/auth/register",
        json={"name": "Other Buyer", "email": "other@shop.in", "password": "Password@123", "role": "CUSTOMER"},
    )
    other_token = api.client.post(
        "/api/v1/auth/login", json={"email": "other@shop.in", "password": "Password@123"}
    ).json()["access_token"]
    other_res = api.client.get(
        f"/api/v1/storefront/{api.store1_id}/orders/{order['id']}",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert other_res.status_code == 403

    # Owning customer and store Admin can view the order (200)
    assert (
        api.client.get(
            f"/api/v1/storefront/{api.store1_id}/orders/{order['id']}", headers=api.customer_headers
        ).status_code
        == 200
    )
    assert (
        api.client.get(
            f"/api/v1/storefront/{api.store1_id}/orders/{order['id']}", headers=api.admin_headers
        ).status_code
        == 200
    )

    # Malformed token subject returns 401 cleanly instead of 500
    bad_sub_token = jwt.encode({"sub": "not-an-int", "role": "ADMIN"}, SECRET_KEY, algorithm=JWT_ALGORITHM)
    bad_res = api.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_sub_token}"})
    assert bad_res.status_code == 401


def test_new_product_auto_image_and_custom_url(test_env):
    api = VyaparTrackTestApi(test_env)

    # 1. Creating a product without an explicit image_url auto-applies a matching apparel image in DB & Storefront
    auto_res = api.client.post(
        f"/api/v1/stores/{api.store1_id}/products",
        json={
            "sku": "KURTI-AUTO-1",
            "name": "Block Print Kurti",
            "category": "WOMENSWEAR",
            "selling_price": 899.0,
            "is_visible_on_ui": True,
        },
        headers=api.admin_headers,
    )
    assert auto_res.status_code == 201
    assert auto_res.json()["image_url"] == "/static/images/products/kurti-04.jpg"

    inv_items = api.client.get(f"/api/v1/stores/{api.store1_id}/inventory", headers=api.admin_headers).json()
    assert any(
        p["id"] == auto_res.json()["id"] and p["image_url"] == "/static/images/products/kurti-04.jpg"
        for p in inv_items
    )

    # 2. Providing a custom product image_url persists and surfaces on Storefront
    custom_url = "/static/images/products/shirt-01.jpg"
    prod_res = api.client.post(
        f"/api/v1/stores/{api.store1_id}/products",
        json={
            "sku": "SHIRT-CUSTOM-1",
            "name": "Custom Linen Shirt",
            "category": "MENSWEAR",
            "selling_price": 1299.0,
            "image_url": custom_url,
            "is_visible_on_ui": True,
        },
        headers=api.admin_headers,
    )
    assert prod_res.status_code == 201
    assert prod_res.json()["image_url"] == custom_url

    sf_res = api.client.get(f"/api/v1/storefront/{api.store1_id}")
    assert sf_res.status_code == 200
    sf_products = {p["sku"]: p for p in sf_res.json()["products"]}
    assert sf_products["KURTI-AUTO-1"]["image_url"] == "/static/images/products/kurti-04.jpg"
    assert sf_products["SHIRT-CUSTOM-1"]["image_url"] == custom_url


def test_vendor_whatsapp_update_and_validation(test_env):
    api = VyaparTrackTestApi(test_env)
    vendor = api.create_vendor("Surat Looms", "").json()
    product = api.create_product("WA-01", "Cotton Kurta", 999.0).json()
    api.client.post(
        f"/api/v1/stores/{api.store1_id}/vendor-mappings",
        json={"vendor_id": vendor["id"], "product_id": product["id"], "supply_price": 450.0},
        headers=api.admin_headers,
    )

    bad_patch = api.client.patch(
        f"/api/v1/stores/{api.store1_id}/vendors/{vendor['id']}",
        json={"whatsapp_number": "12345"},
        headers=api.admin_headers,
    )
    assert bad_patch.status_code == 400

    ok_patch = api.client.patch(
        f"/api/v1/stores/{api.store1_id}/vendors/{vendor['id']}",
        json={"name": "Surat Looms Updated", "whatsapp_number": "9876543210", "address": "Ring Road"},
        headers=api.admin_headers,
    )
    assert ok_patch.status_code == 200
    assert ok_patch.json()["whatsapp_number"] == "9876543210"
    assert ok_patch.json()["name"] == "Surat Looms Updated"

    reorder = api.client.post(
        f"/api/v1/stores/{api.store1_id}/analytics/whatsapp-reorder?product_id={product['id']}&reorder_qty=10",
        headers=api.admin_headers,
    )
    assert reorder.status_code == 200
    assert reorder.json()["recipient"] == "9876543210"
    assert reorder.json()["wa_link"].startswith("https://wa.me/9876543210?text=")


