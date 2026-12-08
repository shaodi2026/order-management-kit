"""CSV / JSON import and export for orders.

CSV layout (one row per order; header row required)::

    order_id,channel,status,created_at,paid_at,total_amount,
    recipient_name,recipient_phone,address_province,address_city,
    address_district,address_detail,carrier,warehouse,items

- ``status`` accepts the enum name (``PENDING_SHIPMENT``) or the
  Chinese label (``待发货``).
- ``created_at`` / ``paid_at`` are ISO-8601 datetimes; empty means
  unknown.
- ``total_amount`` is in yuan (``129.00``); it is converted to cents.
  A ``total_amount_cents`` column, when present and non-empty, takes
  precedence.
- ``items`` encodes line items as ``SKU:quantity:unit_price_yuan``
  entries separated by ``;`` — e.g. ``SKU001:2:59.00;SKU002:1:10.50``.
  An item name may be appended after a fourth colon:
  ``SKU001:2:59.00:保温杯``.

JSON layout: a list of objects shaped like
:meth:`order_management.models.Order.to_dict` output.  ``total_amount``
(yuan) or ``total_amount_cents`` are both accepted, as are
``unit_price`` / ``unit_price_cents`` per item.

Import is strict about malformed rows: a bad row raises ``ValueError``
naming the row number instead of being silently dropped, so a broken
shop export cannot quietly lose orders.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from pathlib import Path

from .models import Order, OrderItem, OrderStatus, cents_to_yuan, yuan_to_cents

CSV_FIELDS = [
    "order_id",
    "channel",
    "status",
    "created_at",
    "paid_at",
    "shipped_at",
    "total_amount",
    "recipient_name",
    "recipient_phone",
    "address_province",
    "address_city",
    "address_district",
    "address_detail",
    "carrier",
    "warehouse",
    "items",
]


def _parse_dt(value: str | None) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return datetime.fromisoformat(text)


def _parse_items_cell(cell: str, row_no: int) -> list[OrderItem]:
    items: list[OrderItem] = []
    text = (cell or "").strip()
    if not text:
        return items
    for entry in text.split(";"):
        entry = entry.strip()
        if not entry:
            continue
        parts = entry.split(":")
        if len(parts) < 3:
            raise ValueError(
                f"row {row_no}: malformed items entry {entry!r} "
                "(expected SKU:quantity:unit_price_yuan)"
            )
        sku = parts[0].strip()
        try:
            quantity = int(parts[1])
            unit_price_cents = yuan_to_cents(parts[2].strip())
        except ValueError as exc:
            raise ValueError(f"row {row_no}: malformed items entry {entry!r}: {exc}") from exc
        name = parts[3].strip() if len(parts) > 3 else ""
        items.append(
            OrderItem(sku=sku, quantity=quantity, unit_price_cents=unit_price_cents, name=name)
        )
    return items


def _order_from_mapping(row: dict, row_no: int) -> Order:
    order_id = str(row.get("order_id") or "").strip()
    if not order_id:
        raise ValueError(f"row {row_no}: missing order_id")
    status_text = str(row.get("status") or "PENDING_PAYMENT").strip()
    try:
        status = OrderStatus.from_value(status_text)
    except ValueError as exc:
        raise ValueError(f"row {row_no}: {exc}") from exc

    cents_value = row.get("total_amount_cents")
    if cents_value is not None and str(cents_value).strip() != "":
        try:
            total_cents = int(str(cents_value).strip())
        except ValueError as exc:
            raise ValueError(f"row {row_no}: bad total_amount_cents {cents_value!r}") from exc
    elif row.get("total_amount") is not None and str(row.get("total_amount")).strip() != "":
        try:
            total_cents = yuan_to_cents(str(row["total_amount"]).strip())
        except Exception as exc:
            raise ValueError(f"row {row_no}: bad total_amount {row['total_amount']!r}") from exc
    else:
        total_cents = 0

    raw_items = row.get("items")
    if isinstance(raw_items, list):
        items = []
        for raw in raw_items:
            if not isinstance(raw, dict) or not raw.get("sku"):
                raise ValueError(f"row {row_no}: malformed item {raw!r}")
            if raw.get("unit_price_cents") is not None:
                price_cents = int(raw["unit_price_cents"])
            else:
                price_cents = yuan_to_cents(str(raw.get("unit_price", "0")))
            items.append(
                OrderItem(
                    sku=str(raw["sku"]),
                    quantity=int(raw.get("quantity", 0)),
                    unit_price_cents=price_cents,
                    name=str(raw.get("name", "")),
                )
            )
    else:
        items = _parse_items_cell(str(raw_items or ""), row_no)

    try:
        created_at = _parse_dt(row.get("created_at"))
        paid_at = _parse_dt(row.get("paid_at"))
        shipped_at = _parse_dt(row.get("shipped_at"))
    except ValueError as exc:
        raise ValueError(f"row {row_no}: bad datetime: {exc}") from exc

    return Order(
        order_id=order_id,
        channel=str(row.get("channel") or "unknown").strip() or "unknown",
        status=status,
        items=items,
        total_amount_cents=total_cents,
        created_at=created_at,
        paid_at=paid_at,
        shipped_at=shipped_at,
        recipient_name=str(row.get("recipient_name") or ""),
        recipient_phone=str(row.get("recipient_phone") or ""),
        address_province=str(row.get("address_province") or ""),
        address_city=str(row.get("address_city") or ""),
        address_district=str(row.get("address_district") or ""),
        address_detail=str(row.get("address_detail") or ""),
        carrier=str(row.get("carrier") or "unassigned").strip() or "unassigned",
        warehouse=str(row.get("warehouse") or "default").strip() or "default",
    )


def parse_orders_csv(text: str) -> list[Order]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or "order_id" not in reader.fieldnames:
        raise ValueError("CSV header must include order_id")
    orders = []
    for row_no, row in enumerate(reader, start=2):
        if row is None or all(
            value is None or str(value).strip() == "" for value in row.values()
        ):
            continue
        orders.append(_order_from_mapping(row, row_no))
    return orders


def load_orders_csv(path: str | Path) -> list[Order]:
    return parse_orders_csv(Path(path).read_text(encoding="utf-8-sig"))


def parse_orders_json(text: str) -> list[Order]:
    data = json.loads(text)
    if isinstance(data, dict) and "orders" in data:
        data = data["orders"]
    if not isinstance(data, list):
        raise ValueError("JSON input must be a list of orders (or {'orders': [...]})")
    return [_order_from_mapping(row, index + 1) for index, row in enumerate(data)]


def load_orders_json(path: str | Path) -> list[Order]:
    return parse_orders_json(Path(path).read_text(encoding="utf-8-sig"))


def load_orders(path: str | Path) -> list[Order]:
    """Load orders from a ``.csv`` or ``.json`` file by suffix."""
    suffix = Path(path).suffix.lower()
    if suffix == ".csv":
        return load_orders_csv(path)
    if suffix == ".json":
        return load_orders_json(path)
    raise ValueError(f"unsupported order file suffix: {suffix!r} (expected .csv or .json)")


def _format_items_cell(order: Order) -> str:
    parts = []
    for item in order.items:
        entry = f"{item.sku}:{item.quantity}:{cents_to_yuan(item.unit_price_cents)}"
        if item.name:
            entry += f":{item.name}"
        parts.append(entry)
    return ";".join(parts)


def dump_orders_csv(orders: list[Order]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for order in orders:
        writer.writerow(
            {
                "order_id": order.order_id,
                "channel": order.channel,
                "status": order.status.name,
                "created_at": order.created_at.isoformat() if order.created_at else "",
                "paid_at": order.paid_at.isoformat() if order.paid_at else "",
                "shipped_at": order.shipped_at.isoformat() if order.shipped_at else "",
                "total_amount": str(cents_to_yuan(order.total_amount_cents)),
                "recipient_name": order.recipient_name,
                "recipient_phone": order.recipient_phone,
                "address_province": order.address_province,
                "address_city": order.address_city,
                "address_district": order.address_district,
                "address_detail": order.address_detail,
                "carrier": order.carrier,
                "warehouse": order.warehouse,
                "items": _format_items_cell(order),
            }
        )
    return buffer.getvalue()


def dump_orders_json(orders: list[Order]) -> str:
    return json.dumps(
        [order.to_dict() for order in orders], ensure_ascii=False, indent=2
    )


def export_orders_csv(orders: list[Order], path: str | Path) -> Path:
    target = Path(path)
    target.write_text(dump_orders_csv(orders), encoding="utf-8")
    return target


def export_orders_json(orders: list[Order], path: str | Path) -> Path:
    target = Path(path)
    target.write_text(dump_orders_json(orders), encoding="utf-8")
    return target
