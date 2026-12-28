from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class RoleEnum(str, Enum):
    ADMIN = "ADMIN"
    CASHIER = "CASHIER"
    CUSTOMER = "CUSTOMER"


class CategoryEnum(str, Enum):
    MENSWEAR = "MENSWEAR"
    WOMENSWEAR = "WOMENSWEAR"
    KIDSWEAR = "KIDSWEAR"
    ETHNIC_WEAR = "ETHNIC_WEAR"
    WINTER_WEAR = "WINTER_WEAR"
    ACCESSORIES = "ACCESSORIES"
    FABRICS = "FABRICS"
    OTHERS = "OTHERS"


class PaymentMethodEnum(str, Enum):
    CASH = "CASH"
    UPI = "UPI"
    CARD = "CARD"
    CREDIT = "CREDIT"


class OnlineOrderStatusEnum(str, Enum):
    PLACED = "PLACED"
    PACKED = "PACKED"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class UserRegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=150)
    password: str = Field(..., min_length=6, max_length=100)
    role: RoleEnum = RoleEnum.CUSTOMER
    store_id: Optional[int] = None


class UserLoginRequest(BaseModel):
    email: str
    password: str


class StoreCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    city: str = Field(..., min_length=2, max_length=80)
    address: str = ""
    phone: str = ""


class StoreUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    city: Optional[str] = Field(default=None, min_length=2, max_length=80)
    address: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=30)


class StoreUISettingsRequest(BaseModel):
    ui_enabled: Optional[bool] = None
    ui_theme_color: Optional[str] = None
    ui_banner_text: Optional[str] = None
    ui_layout: Optional[str] = Field(default=None, pattern="^(grid|list)$")
    ui_show_bulk_estimator: Optional[bool] = None
    ui_allow_online_delivery: Optional[bool] = None


class VendorCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    phone: str = ""
    whatsapp_number: str = ""
    address: str = ""
    product_id: Optional[int] = None
    supply_price: Optional[float] = Field(default=None, gt=0)


class VendorUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=30)
    whatsapp_number: Optional[str] = Field(default=None, max_length=30)
    address: Optional[str] = Field(default=None, max_length=255)


class VendorProductMappingRequest(BaseModel):
    vendor_id: int
    product_id: int
    supply_price: float = Field(..., gt=0)
    notes: str = Field(default="", max_length=200)


class ProductCreateRequest(BaseModel):
    sku: str = Field(..., min_length=1, max_length=60)
    name: str = Field(..., min_length=1, max_length=150)
    category: CategoryEnum = CategoryEnum.OTHERS
    selling_price: float = Field(..., gt=0)
    gst_rate: float = Field(default=0.0, ge=0.0, le=28.0)
    max_discount_pct: float = Field(default=10.0, ge=0.0, le=100.0)
    low_stock_threshold: int = Field(default=10, ge=0)
    is_visible_on_ui: bool = True
    image_url: str = Field(default="", max_length=500)
    available_sizes: str | list[str] = ""


class ProductUIVisibilityRequest(BaseModel):
    is_visible_on_ui: bool


class ProductSizesUpdateRequest(BaseModel):
    available_sizes: str | list[str] = ""


class ProductSizeStockUpdateRequest(BaseModel):
    available_sizes: str | list[str] = ""
    size_quantities: dict[str, int] = Field(default_factory=dict)
    vendor_id: Optional[int] = None
    cost_price: Optional[float] = Field(default=None, ge=0)


class ProductCostUpdateRequest(BaseModel):
    cost_price: float = Field(..., gt=0)


class StockBatchCreateRequest(BaseModel):
    product_id: int
    vendor_id: Optional[int] = None
    size: str = Field(default="", max_length=40)
    quantity: int = Field(..., gt=0)
    cost_price: Optional[float] = Field(default=None, ge=0)
    is_cost_unknown: bool = False
    gst_rate: Optional[float] = Field(default=None, ge=0.0, le=28.0)
    bill_reference: str = ""


class SaleItemRequest(BaseModel):
    product_id: int
    qty: int = Field(..., gt=0)
    discount_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    selected_size: str = Field(default="", max_length=40)


class POSSaleCreateRequest(BaseModel):
    items: list[SaleItemRequest] = Field(..., min_length=1)
    payment_method: PaymentMethodEnum = PaymentMethodEnum.CASH
    customer_name: str = "Walk-in Customer"
    customer_phone: str = Field(..., min_length=10, max_length=30)


class ReturnItemRequest(BaseModel):
    sale_item_id: int
    qty_to_return: int = Field(..., gt=0)


class SaleReturnRequest(BaseModel):
    items: list[ReturnItemRequest] = Field(..., min_length=1)
    reason: str = "Customer return"


class BulkEstimateRequest(BaseModel):
    product_id: int
    requested_qty: int = Field(..., gt=0)
    selected_size: str = Field(default="", max_length=40)
    customer_contact: str = ""
    is_inquiry: bool = False


class OnlineOrderCreateRequest(BaseModel):
    items: list[SaleItemRequest] = Field(..., min_length=1)
    customer_name: str = Field(..., min_length=2, max_length=120)
    customer_phone: str = Field(..., min_length=10, max_length=30)
    delivery_address: str = Field(..., min_length=5, max_length=255)
    payment_method: PaymentMethodEnum = PaymentMethodEnum.UPI


class OnlineOrderStatusUpdateRequest(BaseModel):
    status: OnlineOrderStatusEnum


class PasswordResetRequestSchema(BaseModel):
    email: str = Field(..., min_length=5, max_length=150)


class PasswordResetConfirmSchema(BaseModel):
    email: str = Field(..., min_length=5, max_length=150)
    code: str = Field(..., min_length=6, max_length=10)
    new_password: str = Field(..., min_length=6, max_length=100)


class EmailChangeRequestSchema(BaseModel):
    current_email: str = Field(..., min_length=5, max_length=150)
    current_password: str = Field(..., min_length=1)
    new_email: str = Field(..., min_length=5, max_length=150)


class EmailChangeConfirmSchema(BaseModel):
    current_email: str = Field(..., min_length=5, max_length=150)
    new_email: str = Field(..., min_length=5, max_length=150)
    code: str = Field(..., min_length=6, max_length=10)


class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=30)
    business_title: Optional[str] = Field(default=None, max_length=80)
    avatar_url: Optional[str] = Field(default=None, max_length=500)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=100)
