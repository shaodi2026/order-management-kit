"""Abnormal-order detection.

Rules (each produces one :class:`Anomaly` with a stable ``code``):

- ``OVERDUE_UNPAID``     待付款 longer than the unpaid timeout.
- ``ADDRESS_MISSING``    a required address component is empty
                         (recipient, phone, province, city or detail).
- ``ADDRESS_INCOMPLETE`` address present but implausible: detail
                         shorter than 5 characters, or phone with
                         fewer than 7 digits.
- ``AMOUNT_NEGATIVE``    declared total, a unit price, or a quantity
                         is negative / non-positive.
- ``AMOUNT_ZERO``        declared total is exactly zero.
- ``AMOUNT_MISMATCH``    declared total differs from the sum of line
                         items (only checked when items exist and the
                         total is positive, so zero/negative orders
                         are reported once, under their own code).
- ``DUPLICATE_ORDER_ID`` the same order_id appears more than once in
                         the inspected collection (one anomaly per
                         occurrence after the first).

``ADDRESS_MISSING`` takes precedence over ``ADDRESS_INCOMPLETE`` for
the same order, so an order never carries both codes.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .models import Order, OrderStatus

DEFAULT_UNPAID_TIMEOUT_HOURS = 24.0
MIN_ADDRESS_DETAIL_LEN = 5
MIN_PHONE_DIGITS = 7

CODE_OVERDUE_UNPAID = "OVERDUE_UNPAID"
CODE_ADDRESS_MISSING = "ADDRESS_MISSING"
CODE_ADDRESS_INCOMPLETE = "ADDRESS_INCOMPLETE"
CODE_AMOUNT_NEGATIVE = "AMOUNT_NEGATIVE"
CODE_AMOUNT_ZERO = "AMOUNT_ZERO"
CODE_AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
CODE_DUPLICATE_ORDER_ID = "DUPLICATE_ORDER_ID"

ALL_CODES = (
    CODE_OVERDUE_UNPAID,
    CODE_ADDRESS_MISSING,
    CODE_ADDRESS_INCOMPLETE,
    CODE_AMOUNT_NEGATIVE,
    CODE_AMOUNT_ZERO,
    CODE_AMOUNT_MISMATCH,
    CODE_DUPLICATE_ORDER_ID,
)


@dataclass(frozen=True)
class Anomaly:
    order_id: str
    code: str
    message: str
    severity: str = "warning"

    def to_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "code": self.code,
            "message": self.message,
            "severity": self.severity,
        }

    def __str__(self) -> str:
        return f"{self.order_id} [{self.code}] {self.message}"


def _phone_digits(phone: str) -> int:
    return sum(1 for ch in phone if ch.isdigit())


def _address_missing_fields(order: Order) -> list[str]:
    missing = []
    if not order.recipient_name.strip():
        missing.append("recipient_name")
    if not order.recipient_phone.strip():
        missing.append("recipient_phone")
    if not order.address_province.strip():
        missing.append("address_province")
    if not order.address_city.strip():
        missing.append("address_city")
    if not order.address_detail.strip():
        missing.append("address_detail")
    return missing


def detect_for_order(
    order: Order,
    *,
    now: datetime | None = None,
    unpaid_timeout_hours: float = DEFAULT_UNPAID_TIMEOUT_HOURS,
) -> list[Anomaly]:
    """All single-order anomalies (everything except duplicates)."""
    moment = now if now is not None else datetime.now(timezone.utc)
    found: list[Anomaly] = []

    if order.status is OrderStatus.PENDING_PAYMENT and order.created_at is not None:
        deadline = order.created_at + timedelta(hours=unpaid_timeout_hours)
        if moment > deadline:
            hours = (moment - order.created_at).total_seconds() / 3600.0
            found.append(
                Anomaly(
                    order.order_id,
                    CODE_OVERDUE_UNPAID,
                    f"超时未付款：已等待 {hours:.1f} 小时（阈值 {unpaid_timeout_hours:g} 小时）",
                    severity="warning",
                )
            )

    missing = _address_missing_fields(order)
    if missing:
        found.append(
            Anomaly(
                order.order_id,
                CODE_ADDRESS_MISSING,
                "地址缺失：" + ", ".join(missing),
                severity="error",
            )
        )
    elif (
        len(order.address_detail.strip()) < MIN_ADDRESS_DETAIL_LEN
        or _phone_digits(order.recipient_phone) < MIN_PHONE_DIGITS
    ):
        found.append(
            Anomaly(
                order.order_id,
                CODE_ADDRESS_INCOMPLETE,
                "地址不完整：详细地址过短或手机号位数不足",
                severity="error",
            )
        )

    negative_parts = []
    if order.total_amount_cents < 0:
        negative_parts.append("total_amount_cents<0")
    for item in order.items:
        if item.unit_price_cents < 0:
            negative_parts.append(f"{item.sku}:unit_price<0")
        if item.quantity <= 0:
            negative_parts.append(f"{item.sku}:quantity<=0")
    if negative_parts:
        found.append(
            Anomaly(
                order.order_id,
                CODE_AMOUNT_NEGATIVE,
                "金额异常（负数/非正数量）：" + ", ".join(negative_parts),
                severity="error",
            )
        )
    elif order.total_amount_cents == 0:
        found.append(
            Anomaly(
                order.order_id,
                CODE_AMOUNT_ZERO,
                "金额异常：订单金额为零",
                severity="error",
            )
        )
    elif order.items and order.total_amount_cents != order.items_total_cents:
        found.append(
            Anomaly(
                order.order_id,
                CODE_AMOUNT_MISMATCH,
                f"金额异常：订单金额 {order.total_amount_cents} 分与明细合计 "
                f"{order.items_total_cents} 分不符",
                severity="error",
            )
        )
    return found


def detect_anomalies(
    orders: list[Order],
    *,
    now: datetime | None = None,
    unpaid_timeout_hours: float = DEFAULT_UNPAID_TIMEOUT_HOURS,
) -> list[Anomaly]:
    """Detect anomalies across a collection, including duplicates.

    Results are sorted by ``(order_id, code)`` for determinism.
    """
    moment = now if now is not None else datetime.now(timezone.utc)
    found: list[Anomaly] = []
    counts = Counter(order.order_id for order in orders)
    seen: Counter = Counter()
    for order in orders:
        found.extend(
            detect_for_order(order, now=moment, unpaid_timeout_hours=unpaid_timeout_hours)
        )
        seen[order.order_id] += 1
        if counts[order.order_id] > 1 and seen[order.order_id] > 1:
            found.append(
                Anomaly(
                    order.order_id,
                    CODE_DUPLICATE_ORDER_ID,
                    f"重复订单号：{order.order_id} 共出现 {counts[order.order_id]} 次",
                    severity="error",
                )
            )
    found.sort(key=lambda a: (a.order_id, a.code))
    return found


def anomalies_by_order(anomalies: list[Anomaly]) -> dict[str, list[Anomaly]]:
    grouped: dict[str, list[Anomaly]] = {}
    for anomaly in anomalies:
        grouped.setdefault(anomaly.order_id, []).append(anomaly)
    return grouped


def anomaly_counts(anomalies: list[Anomaly]) -> dict[str, int]:
    counts = Counter(a.code for a in anomalies)
    return {code: counts.get(code, 0) for code in ALL_CODES}
