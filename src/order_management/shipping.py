"""Shipping list generation: picking lists and waybill data.

Only orders in ``PENDING_SHIPMENT`` (待发货) are shippable.  Picking
lists group those orders by ``(warehouse, carrier)`` so a warehouse
can pick one batch per carrier handover, aggregate the quantity to
pick per SKU, and carry one waybill record per order for label
printing / carrier API submission.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .models import Order, OrderStatus


@dataclass(frozen=True)
class Waybill:
    """Label / carrier-submission data for one parcel."""

    order_id: str
    carrier: str
    warehouse: str
    recipient_name: str
    recipient_phone: str
    full_address: str
    sku_quantities: dict[str, int]
    total_quantity: int
    total_amount_cents: int

    def to_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "carrier": self.carrier,
            "warehouse": self.warehouse,
            "recipient_name": self.recipient_name,
            "recipient_phone": self.recipient_phone,
            "full_address": self.full_address,
            "sku_quantities": dict(sorted(self.sku_quantities.items())),
            "total_quantity": self.total_quantity,
            "total_amount_cents": self.total_amount_cents,
        }


@dataclass
class PickingList:
    """One warehouse+carrier batch to pick and hand over."""

    warehouse: str
    carrier: str
    order_ids: list[str] = field(default_factory=list)
    sku_summary: dict[str, int] = field(default_factory=dict)
    waybills: list[Waybill] = field(default_factory=list)

    @property
    def order_count(self) -> int:
        return len(self.order_ids)

    @property
    def total_items(self) -> int:
        return sum(self.sku_summary.values())

    def to_dict(self) -> dict:
        return {
            "warehouse": self.warehouse,
            "carrier": self.carrier,
            "order_ids": list(self.order_ids),
            "order_count": self.order_count,
            "sku_summary": dict(sorted(self.sku_summary.items())),
            "total_items": self.total_items,
            "waybills": [w.to_dict() for w in self.waybills],
        }


def sku_quantities(order: Order) -> dict[str, int]:
    result: dict[str, int] = {}
    for item in order.items:
        result[item.sku] = result.get(item.sku, 0) + item.quantity
    return result


def make_waybill(order: Order) -> Waybill:
    return Waybill(
        order_id=order.order_id,
        carrier=order.carrier,
        warehouse=order.warehouse,
        recipient_name=order.recipient_name,
        recipient_phone=order.recipient_phone,
        full_address=order.full_address,
        sku_quantities=sku_quantities(order),
        total_quantity=order.total_quantity,
        total_amount_cents=order.total_amount_cents,
    )


def shippable_orders(orders: list[Order]) -> list[Order]:
    """Orders ready to ship, sorted by order_id for determinism."""
    return sorted(
        (o for o in orders if o.status is OrderStatus.PENDING_SHIPMENT),
        key=lambda o: o.order_id,
    )


def summarize_sku(orders: list[Order]) -> dict[str, int]:
    """Aggregate pick quantity per SKU across the given orders."""
    summary: dict[str, int] = {}
    for order in orders:
        for sku, qty in sku_quantities(order).items():
            summary[sku] = summary.get(sku, 0) + qty
    return dict(sorted(summary.items()))


def generate_waybills(orders: list[Order]) -> list[Waybill]:
    """Waybill data for every shippable order, sorted by order_id."""
    return [make_waybill(order) for order in shippable_orders(orders)]


def generate_picking_lists(orders: list[Order]) -> list[PickingList]:
    """Group shippable orders into picking lists by warehouse+carrier.

    The result is sorted by ``(warehouse, carrier)`` and each list's
    ``order_ids`` / ``waybills`` are sorted by order_id, so output is
    fully deterministic for a given input set.
    """
    groups: dict[tuple[str, str], PickingList] = {}
    for order in shippable_orders(orders):
        key = (order.warehouse, order.carrier)
        picking = groups.get(key)
        if picking is None:
            picking = PickingList(warehouse=order.warehouse, carrier=order.carrier)
            groups[key] = picking
        picking.order_ids.append(order.order_id)
        for sku, qty in sku_quantities(order).items():
            picking.sku_summary[sku] = picking.sku_summary.get(sku, 0) + qty
        picking.waybills.append(make_waybill(order))
    result = [groups[key] for key in sorted(groups)]
    for picking in result:
        picking.sku_summary = dict(sorted(picking.sku_summary.items()))
    return result


def format_picking_list(picking: PickingList) -> str:
    """Human-readable rendering of one picking list (for printouts)."""
    lines = [
        f"拣货单 仓库={picking.warehouse} 快递={picking.carrier} "
        f"订单数={picking.order_count} 总件数={picking.total_items}",
        "  SKU汇总: "
        + ", ".join(f"{sku}x{qty}" for sku, qty in picking.sku_summary.items()),
        "  订单: " + ", ".join(picking.order_ids),
    ]
    return "\n".join(lines)
