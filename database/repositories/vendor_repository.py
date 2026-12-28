from typing import Optional

from sqlalchemy.orm import Session

from database.models import Vendor, VendorProduct


def list_vendors_in_store(db: Session, store_id: int) -> list[Vendor]:
    """List all registered vendors belonging to a store in creation order."""
    return db.query(Vendor).filter(Vendor.store_id == store_id).order_by(Vendor.id.asc()).all()


def get_vendor_by_id(db: Session, vendor_id: int) -> Optional[Vendor]:
    """Fetch a vendor by primary key."""
    return db.get(Vendor, vendor_id)


def get_vendor_in_store(db: Session, store_id: int, vendor_id: int) -> Optional[Vendor]:
    """Fetch a vendor verifying it belongs to store_id."""
    return db.query(Vendor).filter(Vendor.id == vendor_id, Vendor.store_id == store_id).first()


def add_vendor(db: Session, vendor: Vendor) -> Vendor:
    """Stage a new Vendor and flush to obtain its ID."""
    db.add(vendor)
    db.flush()
    return vendor


def get_vendor_product_mapping(
    db: Session, store_id: int, vendor_id: int, product_id: int
) -> Optional[VendorProduct]:
    """Look up an explicit vendor-to-product quote mapping within a store."""
    return (
        db.query(VendorProduct)
        .filter(
            VendorProduct.store_id == store_id,
            VendorProduct.vendor_id == vendor_id,
            VendorProduct.product_id == product_id,
        )
        .first()
    )


def list_vendor_mappings_in_store(db: Session, store_id: int) -> list[VendorProduct]:
    """List all explicit vendor-to-product supply quotes for a store."""
    return db.query(VendorProduct).filter(VendorProduct.store_id == store_id).all()


def list_vendor_mappings_for_product(db: Session, product_id: int) -> list[VendorProduct]:
    """List all explicit vendor supply quotes for a single product."""
    return db.query(VendorProduct).filter(VendorProduct.product_id == product_id).all()


def add_vendor_product_mapping(db: Session, mapping: VendorProduct) -> VendorProduct:
    """Stage a new VendorProduct quote mapping and flush."""
    db.add(mapping)
    db.flush()
    return mapping


def delete_vendor_product_mapping(db: Session, mapping: VendorProduct) -> None:
    """Mark a VendorProduct quote mapping for deletion within the current transaction."""
    db.delete(mapping)
