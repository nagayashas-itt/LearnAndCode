from sqlalchemy.orm import Session

from database.models import Product, StockBatch, Store, User, Vendor

_CLOTHING_CATALOG_SPEC = [
    {
        "sku": "SHIRT-01",
        "name": "Cotton Formal Shirt",
        "category": "MENSWEAR",
        "selling_price": 899.0,
        "gst_rate": 5.0,
        "max_discount_pct": 10.0,
        "low_stock_threshold": 10,
        "is_visible_on_ui": True,
        "image_url": "/static/images/products/shirt-01.jpg",
        "available_sizes": "S, M, L, XL, XXL",
        "is_cost_unknown": False,
        "estimated_cost_price": 450.0,
        "batches": [
            ("surat", 6, 480.0, "STM-101", "S"),
            ("surat", 8, 480.0, "STM-101", "M"),
            ("surat", 6, 480.0, "STM-101", "L"),
            ("surat", 5, 480.0, "STM-101", "XL"),
            ("tiruppur", 4, 450.0, "TKH-102", "M"),
            ("tiruppur", 6, 450.0, "TKH-102", "L"),
            ("tiruppur", 5, 450.0, "TKH-102", "XL"),
            ("tiruppur", 5, 450.0, "TKH-102", "XXL"),
        ],
    },
    {
        "sku": "TSHIRT-02",
        "name": "Round Neck Cotton T-Shirt",
        "category": "MENSWEAR",
        "selling_price": 499.0,
        "gst_rate": 5.0,
        "max_discount_pct": 15.0,
        "low_stock_threshold": 15,
        "is_visible_on_ui": True,
        "image_url": "/static/images/products/tshirt-02.jpg",
        "available_sizes": "S, M, L, XL",
        "is_cost_unknown": False,
        "estimated_cost_price": 220.0,
        "batches": [
            ("tiruppur", 10, 220.0, "TKH-103", "S"),
            ("tiruppur", 12, 220.0, "TKH-103", "M"),
            ("tiruppur", 10, 220.0, "TKH-103", "L"),
            ("tiruppur", 8, 220.0, "TKH-103", "XL"),
        ],
    },
    {
        "sku": "JEANS-03",
        "name": "Slim Fit Denim Jeans",
        "category": "MENSWEAR",
        "selling_price": 1499.0,
        "gst_rate": 12.0,
        "max_discount_pct": 10.0,
        "low_stock_threshold": 8,
        "is_visible_on_ui": True,
        "image_url": "/static/images/products/jeans-03.jpg",
        "available_sizes": "28, 30, 32, 34, 36",
        "is_cost_unknown": False,
        "estimated_cost_price": 820.0,
        "batches": [
            ("surat", 5, 820.0, "STM-104", "28"),
            ("surat", 7, 820.0, "STM-104", "30"),
            ("surat", 6, 820.0, "STM-104", "32"),
            ("tiruppur", 6, 860.0, "TKH-105", "34"),
            ("tiruppur", 6, 860.0, "TKH-105", "36"),
        ],
    },
    {
        "sku": "KURTI-04",
        "name": "Printed Rayon Kurti",
        "category": "WOMENSWEAR",
        "selling_price": 799.0,
        "gst_rate": 5.0,
        "max_discount_pct": 12.0,
        "low_stock_threshold": 10,
        "is_visible_on_ui": True,
        "image_url": "/static/images/products/kurti-04.jpg",
        "available_sizes": "S, M, L, XL",
        "is_cost_unknown": False,
        "estimated_cost_price": 410.0,
        "batches": [
            ("jaipur", 6, 410.0, "JEL-201", "S"),
            ("jaipur", 10, 410.0, "JEL-201", "M"),
            ("jaipur", 8, 410.0, "JEL-201", "L"),
            ("jaipur", 6, 410.0, "JEL-201", "XL"),
        ],
    },
    {
        "sku": "SAREE-05",
        "name": "Silk Festive Saree",
        "category": "ETHNIC_WEAR",
        "selling_price": 2499.0,
        "gst_rate": 5.0,
        "max_discount_pct": 10.0,
        "low_stock_threshold": 6,
        "is_visible_on_ui": True,
        "image_url": "/static/images/products/saree-05.jpg",
        "available_sizes": "Free Size",
        "is_cost_unknown": False,
        "estimated_cost_price": 1550.0,
        "batches": [("surat", 4, 1550.0, "STM-106", "Free Size")],
    },
    {
        "sku": "KIDS-06",
        "name": "Kids Cotton Polo Set",
        "category": "KIDSWEAR",
        "selling_price": 649.0,
        "gst_rate": 5.0,
        "max_discount_pct": 10.0,
        "low_stock_threshold": 10,
        "is_visible_on_ui": True,
        "image_url": "/static/images/products/kids-06.jpg",
        "available_sizes": "4-5Y, 6-7Y, 8-9Y",
        "is_cost_unknown": False,
        "estimated_cost_price": 340.0,
        "batches": [
            ("tiruppur", 8, 340.0, "TKH-107", "4-5Y"),
            ("tiruppur", 8, 340.0, "TKH-107", "6-7Y"),
            ("tiruppur", 6, 340.0, "TKH-107", "8-9Y"),
        ],
    },
    {
        "sku": "JACKET-07",
        "name": "Fleece Zip Winter Hoodie",
        "category": "WINTER_WEAR",
        "selling_price": 1299.0,
        "gst_rate": 12.0,
        "max_discount_pct": 10.0,
        "low_stock_threshold": 8,
        "is_visible_on_ui": True,
        "image_url": "/static/images/products/jacket-07.jpg",
        "available_sizes": "M, L, XL, XXL",
        "is_cost_unknown": False,
        "estimated_cost_price": 720.0,
        "batches": [
            ("tiruppur", 4, 720.0, "TKH-108", "M"),
            ("tiruppur", 5, 720.0, "TKH-108", "L"),
            ("tiruppur", 4, 720.0, "TKH-108", "XL"),
            ("tiruppur", 2, 720.0, "TKH-108", "XXL"),
        ],
    },
    {
        "sku": "DUPATTA-08",
        "name": "Handloom Embroidered Dupatta",
        "category": "ACCESSORIES",
        "selling_price": 599.0,
        "gst_rate": 5.0,
        "max_discount_pct": 10.0,
        "low_stock_threshold": 8,
        "is_visible_on_ui": False,
        "image_url": "/static/images/products/dupatta-08.jpg",
        "available_sizes": "Free Size",
        "is_cost_unknown": True,
        "estimated_cost_price": None,
        "batches": [(None, 12, None, "LBL-001", "Free Size")],
    },
]


def seed_clothing_catalog(db: Session, store_id: int) -> None:
    """Seed initial Clothing Industry vendors, apparel products, and stock batches for a store."""
    if db.query(Product).filter(Product.store_id == store_id).first() is not None:
        return

    vendor_ids = _create_default_vendors(db, store_id)
    for item_spec in _CLOTHING_CATALOG_SPEC:
        _create_seeded_product(db, store_id, item_spec, vendor_ids)


def seed_demo_data(db: Session, password_hasher) -> None:
    """Seed default store, role accounts, and initial clothing catalog on first startup."""
    if db.query(Store).first() is not None:
        _backfill_existing_demo_size_batches(db)
        return

    primary_store = Store(
        name="Main Clothing Store",
        city="Primary Branch",
        address="",
        phone="",
        ui_enabled=True,
        ui_theme_color="#13425E",
        ui_banner_text="Curated Apparel Collection • Live Stock & Online Delivery",
    )
    db.add(primary_store)
    db.flush()

    _create_default_users(db, password_hasher, primary_store.id)
    seed_clothing_catalog(db, primary_store.id)
    db.commit()


def _create_default_vendors(db: Session, store_id: int) -> dict[str, int]:
    """Insert baseline apparel suppliers and return a lookup map of short key -> vendor ID."""
    vendors = {
        "surat": Vendor(store_id=store_id, name="Surat Textile Mills", phone="", whatsapp_number="", address=""),
        "tiruppur": Vendor(store_id=store_id, name="Tiruppur Knitwear Hub", phone="", whatsapp_number="", address=""),
        "jaipur": Vendor(store_id=store_id, name="Jaipur Ethnic Looms", phone="", whatsapp_number="", address=""),
    }
    db.add_all(vendors.values())
    db.flush()
    return {vendor_key: vendor.id for vendor_key, vendor in vendors.items()}


def _create_seeded_product(db: Session, store_id: int, item_spec: dict, vendor_ids: dict[str, int]) -> None:
    """Create a seeded apparel product together with its size-wise opening stock batches."""
    product = Product(
        store_id=store_id,
        sku=item_spec["sku"],
        name=item_spec["name"],
        category=item_spec["category"],
        selling_price=item_spec["selling_price"],
        gst_rate=item_spec["gst_rate"],
        max_discount_pct=item_spec["max_discount_pct"],
        low_stock_threshold=item_spec["low_stock_threshold"],
        is_visible_on_ui=item_spec["is_visible_on_ui"],
        image_url=item_spec["image_url"],
        available_sizes=item_spec["available_sizes"],
        is_cost_unknown=item_spec["is_cost_unknown"],
        estimated_cost_price=item_spec["estimated_cost_price"],
    )
    db.add(product)
    db.flush()
    for vendor_key, batch_qty, cost_price, bill_reference, size_label in item_spec["batches"]:
        db.add(
            StockBatch(
                store_id=store_id,
                product_id=product.id,
                vendor_id=vendor_ids[vendor_key] if vendor_key else None,
                size=size_label,
                initial_qty=batch_qty,
                remaining_qty=batch_qty,
                cost_price=cost_price,
                gst_rate=item_spec["gst_rate"],
                bill_reference=bill_reference,
            )
        )


def _create_default_users(db: Session, password_hasher, primary_store_id: int) -> None:
    """Provision the default Admin, Cashier (bound to Store #1), and Customer accounts."""
    db.add_all(
        [
            User(
                name="Store Admin",
                email="admin@vyapartrack.in",
                password_hash=password_hasher("Admin@123"),
                role="ADMIN",
                store_id=None,
            ),
            User(
                name="Store Cashier",
                email="cashier@vyapartrack.in",
                password_hash=password_hasher("Cashier@123"),
                role="CASHIER",
                store_id=primary_store_id,
            ),
            User(
                name="Store Customer",
                email="customer@vyapartrack.in",
                password_hash=password_hasher("Customer@123"),
                role="CUSTOMER",
                store_id=None,
            ),
        ]
    )
    db.flush()


def _split_batch_across_sizes(db: Session, product: Product, batch: StockBatch, sizes: list[str]) -> None:
    """Distribute an un-sized legacy batch evenly across configured sizes while zeroing the source."""
    if len(sizes) == 1:
        batch.size = sizes[0]
        return

    base_qty, remainder = divmod(batch.remaining_qty, len(sizes))
    batch.remaining_qty = 0
    for index, size_label in enumerate(sizes):
        allocated_qty = base_qty + (1 if index < remainder else 0)
        if allocated_qty <= 0:
            continue
        db.add(
            StockBatch(
                store_id=batch.store_id,
                product_id=product.id,
                vendor_id=batch.vendor_id,
                size=size_label,
                initial_qty=allocated_qty,
                remaining_qty=allocated_qty,
                cost_price=batch.cost_price,
                gst_rate=batch.gst_rate,
                bill_reference=batch.bill_reference,
                received_at=batch.received_at,
            )
        )


def _backfill_existing_demo_size_batches(db: Session) -> None:
    """Split legacy un-sized batches across available sizes in existing DB so every size shows independent stock."""
    products = db.query(Product).filter(Product.available_sizes != "").all()
    changed = False
    for product in products:
        sizes = [size.strip() for size in product.available_sizes.split(",") if size.strip()]
        if not sizes:
            continue
        has_any_sized = (
            db.query(StockBatch.id).filter(StockBatch.product_id == product.id, StockBatch.size != "").first()
            is not None
        )
        if has_any_sized:
            continue
        unsized_active = (
            db.query(StockBatch)
            .filter(StockBatch.product_id == product.id, StockBatch.size == "", StockBatch.remaining_qty > 0)
            .all()
        )
        for batch in unsized_active:
            _split_batch_across_sizes(db, product, batch, sizes)
            changed = True
    if changed:
        db.commit()
