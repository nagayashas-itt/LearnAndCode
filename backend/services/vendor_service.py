from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.core.exceptions import ResourceNotFoundError, ValidationError
from backend.schemas.schemas import VendorCreateRequest, VendorProductMappingRequest, VendorUpdateRequest
from backend.services.audit_service import record_audit_log
from backend.services.rule_engine import rank_vendors_for_product
from backend.services.store_service import get_store_or_404
from database.models import Product, Vendor, VendorProduct, utcnow
from database.repositories import inventory_repository, vendor_repository

DEFAULT_INITIAL_SUPPLY_RATIO = 0.70


def _validate_vendor_whatsapp(raw_whatsapp: str) -> str:
    cleaned = (raw_whatsapp or "").strip()
    if cleaned and len("".join(ch for ch in cleaned if ch.isdigit())) < 10:
        raise ValidationError("Vendor WhatsApp number must contain at least 10 digits")
    return cleaned


def create_vendor(db: Session, store_id: int, payload: VendorCreateRequest, admin_id: Optional[int] = None) -> Vendor:
    """Register a store vendor and optionally map an initial product supply price."""
    get_store_or_404(db, store_id)
    whatsapp_number = _validate_vendor_whatsapp(payload.whatsapp_number or payload.phone)
    vendor = Vendor(
        store_id=store_id,
        name=payload.name.strip(),
        phone=payload.phone.strip(),
        whatsapp_number=whatsapp_number,
        address=payload.address.strip(),
    )
    vendor_repository.add_vendor(db, vendor)
    record_audit_log(db, store_id, admin_id, "CREATE_VENDOR", "VENDOR", vendor.id, f"Created vendor {vendor.name}")

    if payload.product_id is not None:
        _attach_initial_product_mapping(db, store_id, vendor, payload, admin_id)

    db.commit()
    db.refresh(vendor)
    return vendor


def update_vendor(
    db: Session,
    store_id: int,
    vendor_id: int,
    payload: VendorUpdateRequest,
    admin_id: Optional[int] = None,
) -> Vendor:
    """Update vendor contact details such as WhatsApp number, name, phone, or address."""
    vendor = _require_vendor_in_store(db, store_id, vendor_id)
    if payload.name is not None:
        cleaned_name = payload.name.strip()
        if len(cleaned_name) < 2:
            raise ValidationError("Vendor name must be at least 2 characters")
        vendor.name = cleaned_name
    if payload.phone is not None:
        vendor.phone = payload.phone.strip()
    if payload.whatsapp_number is not None:
        vendor.whatsapp_number = _validate_vendor_whatsapp(payload.whatsapp_number)
    if payload.address is not None:
        vendor.address = payload.address.strip()

    record_audit_log(
        db,
        store_id,
        admin_id,
        "UPDATE_VENDOR",
        "VENDOR",
        vendor.id,
        f"Updated vendor {vendor.name} (whatsapp={vendor.whatsapp_number})",
    )
    db.commit()
    db.refresh(vendor)
    return vendor


def list_store_vendors(db: Session, store_id: int) -> list[dict[str, Any]]:
    """List store vendors along with their mapped and batch-supplied apparel products."""
    get_store_or_404(db, store_id)
    vendors = vendor_repository.list_vendors_in_store(db, store_id)
    products_by_id = {product.id: product for product in inventory_repository.list_products_in_store(db, store_id)}
    mapped_by_vendor = _collect_vendor_product_associations(db, store_id, products_by_id)

    return [
        {
            "id": vendor.id,
            "name": vendor.name,
            "phone": vendor.phone,
            "whatsapp_number": vendor.whatsapp_number,
            "address": vendor.address,
            "mapped_products": list(mapped_by_vendor.get(vendor.id, {}).values()),
        }
        for vendor in vendors
    ]


def upsert_vendor_product_mapping(
    db: Session, store_id: int, payload: VendorProductMappingRequest, admin_id: Optional[int] = None
) -> VendorProduct:
    """Create or update an explicit vendor-to-product supply price quote."""
    vendor = _require_vendor_in_store(db, store_id, payload.vendor_id)
    product = _require_product_in_store(db, store_id, payload.product_id)

    supply_price = round(float(payload.supply_price), 2)
    mapping = _save_or_update_mapping(db, store_id, vendor.id, product.id, supply_price, payload.notes.strip())

    record_audit_log(
        db,
        store_id,
        admin_id,
        "MAP_VENDOR_PRODUCT",
        "VENDOR_PRODUCT",
        vendor.id,
        f"Mapped {vendor.name} -> {product.name} @ Rs.{supply_price:.2f}",
    )
    db.commit()
    db.refresh(mapping)
    return mapping


def delete_vendor_product_mapping(
    db: Session, store_id: int, vendor_id: int, product_id: int, admin_id: Optional[int] = None
) -> None:
    """Remove an explicit vendor-to-product supply mapping."""
    mapping = vendor_repository.get_vendor_product_mapping(db, store_id, vendor_id, product_id)
    if mapping is None:
        raise ResourceNotFoundError("Vendor-product mapping not found")
    vendor_repository.delete_vendor_product_mapping(db, mapping)
    record_audit_log(
        db,
        store_id,
        admin_id,
        "UNMAP_VENDOR_PRODUCT",
        "VENDOR_PRODUCT",
        vendor_id,
        f"Unmapped vendor={vendor_id}, product={product_id}",
    )
    db.commit()


def compare_product_vendors(db: Session, store_id: int, product_id: int) -> dict[str, Any]:
    """Compare all vendors for a product ranked by lowest supply cost alongside FIFO batch history."""
    product = _require_product_in_store(db, store_id, product_id)
    ranked_vendors = rank_vendors_for_product(db, product.id)
    batches = inventory_repository.list_all_batches_for_product(db, product.id)

    return {
        "product_id": product.id,
        "product_name": product.name,
        "vendors_ranked": ranked_vendors,
        "lowest_price_vendor": ranked_vendors[0] if ranked_vendors else None,
        "fifo_batches": [
            {
                "batch_id": batch.id,
                "vendor_id": batch.vendor_id,
                "size": batch.size or "",
                "remaining_qty": batch.remaining_qty,
                "cost_price": batch.cost_price,
                "received_at": batch.received_at.isoformat(),
            }
            for batch in batches
        ],
    }


def _save_or_update_mapping(
    db: Session, store_id: int, vendor_id: int, product_id: int, supply_price: float, notes: str
) -> VendorProduct:
    mapping = vendor_repository.get_vendor_product_mapping(db, store_id, vendor_id, product_id)
    if mapping is None:
        mapping = VendorProduct(
            store_id=store_id,
            vendor_id=vendor_id,
            product_id=product_id,
            supply_price=supply_price,
            notes=notes,
            updated_at=utcnow(),
        )
        return vendor_repository.add_vendor_product_mapping(db, mapping)

    mapping.supply_price = supply_price
    mapping.notes = notes
    mapping.updated_at = utcnow()
    return mapping


def _require_vendor_in_store(db: Session, store_id: int, vendor_id: int) -> Vendor:
    vendor = vendor_repository.get_vendor_in_store(db, store_id, vendor_id)
    if vendor is None:
        raise ResourceNotFoundError("Vendor not found in this store")
    return vendor


def _require_product_in_store(db: Session, store_id: int, product_id: int) -> Product:
    product = inventory_repository.get_product_in_store(db, store_id, product_id)
    if product is None:
        raise ResourceNotFoundError(f"Product {product_id} not found in store {store_id}")
    return product


def _attach_initial_product_mapping(
    db: Session,
    store_id: int,
    vendor: Vendor,
    payload: VendorCreateRequest,
    admin_id: Optional[int],
) -> None:
    product = _require_product_in_store(db, store_id, payload.product_id)
    fallback_cost = product.estimated_cost_price or (product.selling_price * DEFAULT_INITIAL_SUPPLY_RATIO)
    resolved_price = round(float(payload.supply_price if payload.supply_price is not None else fallback_cost), 2)
    vendor_repository.add_vendor_product_mapping(
        db,
        VendorProduct(
            store_id=store_id,
            vendor_id=vendor.id,
            product_id=product.id,
            supply_price=resolved_price,
            updated_at=utcnow(),
        ),
    )
    record_audit_log(
        db,
        store_id,
        admin_id,
        "MAP_VENDOR_PRODUCT",
        "VENDOR_PRODUCT",
        vendor.id,
        f"Mapped vendor={vendor.name} -> product={product.name} @ {resolved_price:.2f}",
    )


def _build_vendor_product_entry(product: Product, supply_price: Optional[float], source: str) -> dict[str, Any]:
    return {
        "product_id": product.id,
        "product_name": product.name,
        "sku": product.sku,
        "supply_price": supply_price,
        "source": source,
    }


def _collect_vendor_product_associations(
    db: Session, store_id: int, products_by_id: dict[int, Product]
) -> dict[int, dict[int, dict[str, Any]]]:
    """Merge explicit vendor mappings with historical batch deliveries, preferring explicit quotes."""
    mapped_by_vendor: dict[int, dict[int, dict[str, Any]]] = {}

    for mapping in vendor_repository.list_vendor_mappings_in_store(db, store_id):
        product = products_by_id.get(mapping.product_id)
        if product is not None:
            mapped_by_vendor.setdefault(mapping.vendor_id, {})[product.id] = _build_vendor_product_entry(
                product, mapping.supply_price, "MAPPED"
            )

    for batch in inventory_repository.list_vendor_batches_in_store(db, store_id):
        if batch.vendor_id is None:
            continue
        product = products_by_id.get(batch.product_id)
        if product is None:
            continue
        vendor_products = mapped_by_vendor.setdefault(batch.vendor_id, {})
        if product.id not in vendor_products:
            vendor_products[product.id] = _build_vendor_product_entry(product, batch.cost_price, "BATCH")

    return mapped_by_vendor
