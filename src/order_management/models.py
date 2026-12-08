"""Core data models for order management.

Money is stored as integer cents (``*_cents``) everywhere in the
public API to avoid floating-point rounding errors.  Yuan-denominated
input is converted to cents at the import boundary (see ``io_csv``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum


class OrderStatus(Enum):
    """Lifecycle status of an order."""

    PENDING_PAYMENT = "待付款"
    PENDING_SHIPMENT = "待发货"
    SHIPPED = "已发货"
    COMPLETED = "已完成"
    REFUND_PENDING = "退款中"
    REFUNDED = "已退款"
    CANCELLED = "已取消"

    @property
    def label(self) -> str:
        return self.value

    @classmethod
    def from_value(cls, value: str) -> "OrderStatus":
        """Parse a status from its enum name or Chinese label."""
        text = str(value).strip()
        for member in cls:
            if text == member.name or text == member.value:
                return member
        # Accept a few common English aliases used by shop exports.
        aliases = {
            "pending_payment": cls.PENDING_PAYMENT,
            "unpaid": cls.PENDING_PAYMENT,
            "pending_shipment": cls.PENDING_SHIPMENT,
            "to_ship": cls.PENDING_SHIPMENT,
            "shipped": cls.SHIPPED,
            "completed": cls.COMPLETED,
            "refund_pending": cls.REFUND_PENDING,
            "refunding": cls.REFUND_PENDING,
            "refunded": cls.REFUNDED,
            "cancelled": cls.CANCELLED,
            "canceled": cls.CANCELLED,
        }
        key = text.lower()
        if key in aliases:
            return aliases[key]
        raise ValueError(f"unknown order status: {value!r}")


def yuan_to_cents(value: str | int | float | Decimal) -> int:
    """Convert a yuan amount (e.g. ``"129.00"``) to integer cents."""
    amount = Decimal(str(value))
    return int((amount * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def cents_to_yuan(cents: int) -> Decimal:
    """Convert integer cents back to a yuan ``Decimal`` with 2 places."""
    return (Decimal(cents) / Decimal("100")).quantize(Decimal("0.01"))


@dataclass(frozen=True)
class OrderItem:
    """One line item of an order."""

    sku: str
    quantity: int
    unit_price_cents: int
    name: str = ""

    @property
    def subtotal_cents(self) -> int:
        return self.quantity * self.unit_price_cents


@dataclass
class Order:
    """A single e-commerce order."""

    order_id: str
    channel: str = "unknown"
    status: OrderStatus = OrderStatus.PENDING_PAYMENT
    items: list[OrderItem] = field(default_factory=list)
    total_amount_cents: int = 0
    created_at: datetime | None = None
    paid_at: datetime | None = None
    shipped_at: datetime | None = None
    recipient_name: str = ""
    recipient_phone: str = ""
    address_province: str = ""
    address_city: str = ""
    address_district: str = ""
    address_detail: str = ""
    carrier: str = "unassigned"
    warehouse: str = "default"

    @property
    def items_total_cents(self) -> int:
        return sum(item.subtotal_cents for item in self.items)

    @property
    def total_quantity(self) -> int:
        return sum(item.quantity for item in self.items)

    @property
    def full_address(self) -> str:
        parts = [
            self.address_province,
            self.address_city,
            self.address_district,
            self.address_detail,
        ]
        return "".join(part for part in parts if part)

    def to_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "channel": self.channel,
            "status": self.status.name,
            "status_label": self.status.label,
            "total_amount_cents": self.total_amount_cents,
            "total_amount": str(cents_to_yuan(self.total_amount_cents)),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "paid_at": self.paid_at.isoformat() if self.paid_at else None,
            "shipped_at": self.shipped_at.isoformat() if self.shipped_at else None,
            "recipient_name": self.recipient_name,
            "recipient_phone": self.recipient_phone,
            "address_province": self.address_province,
            "address_city": self.address_city,
            "address_district": self.address_district,
            "address_detail": self.address_detail,
            "carrier": self.carrier,
            "warehouse": self.warehouse,
            "items": [
                {
                    "sku": item.sku,
                    "name": item.name,
                    "quantity": item.quantity,
                    "unit_price_cents": item.unit_price_cents,
                    "unit_price": str(cents_to_yuan(item.unit_price_cents)),
                }
                for item in self.items
            ],
        }


@dataclass(frozen=True)
class AuditLogEntry:
    """One recorded status transition."""

    order_id: str
    from_status: OrderStatus
    to_status: OrderStatus
    at: datetime
    actor: str = "system"
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "from_status": self.from_status.name,
            "to_status": self.to_status.name,
            "at": self.at.isoformat(),
            "actor": self.actor,
            "reason": self.reason,
        }

    def __str__(self) -> str:
        return (
            f"{self.at.isoformat()} {self.order_id} "
            f"{self.from_status.label}->{self.to_status.label} "
            f"by {self.actor}"
            + (f" ({self.reason})" if self.reason else "")
        )
