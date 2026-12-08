"""Order statistics reports.

Definitions (kept deliberately explicit so reports can be audited):

- ``total_amount_cents`` is the gross sum of every order's declared
  total, whatever its status.
- ``net_amount_cents`` excludes ``CANCELLED`` and ``REFUNDED``
  orders (money that will not be / is no longer kept).
- ``valid_order_count`` counts orders that are neither ``CANCELLED``
  nor ``REFUNDED``.
- ``average_order_value_cents`` (平均客单价) is
  ``net_amount_cents / valid_order_count`` (0 when there are no valid
  orders).
- ``refund_count`` counts ``REFUND_PENDING`` + ``REFUNDED`` orders;
  ``refund_rate`` (退款率) is ``refund_count / total_orders``.
- ``by_date`` groups by the calendar date of ``created_at`` (orders
  without a creation time fall under ``"unknown"``); amounts there
  are gross sums per group, as in ``by_status`` / ``by_channel``.
- ``overdue_unshipped`` lists 待发货 orders whose wait since
  ``paid_at`` (falling back to ``created_at``) exceeds the shipping
  timeout — the 超时未发货预警 list.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .models import Order, OrderStatus

DEFAULT_SHIP_TIMEOUT_HOURS = 48.0
_EXCLUDED_FROM_NET = frozenset({OrderStatus.CANCELLED, OrderStatus.REFUNDED})
_REFUND_STATUSES = frozenset({OrderStatus.REFUND_PENDING, OrderStatus.REFUNDED})


@dataclass
class GroupStats:
    count: int = 0
    amount_cents: int = 0

    def to_dict(self) -> dict:
        return {"count": self.count, "amount_cents": self.amount_cents}


@dataclass
class StatsReport:
    total_orders: int
    total_amount_cents: int
    net_amount_cents: int
    valid_order_count: int
    average_order_value_cents: float
    refund_count: int
    refund_rate: float
    by_status: dict[str, GroupStats] = field(default_factory=dict)
    by_date: dict[str, GroupStats] = field(default_factory=dict)
    by_channel: dict[str, GroupStats] = field(default_factory=dict)
    overdue_unshipped: list[str] = field(default_factory=list)
    overdue_unpaid: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "total_orders": self.total_orders,
            "total_amount_cents": self.total_amount_cents,
            "net_amount_cents": self.net_amount_cents,
            "valid_order_count": self.valid_order_count,
            "average_order_value_cents": self.average_order_value_cents,
            "refund_count": self.refund_count,
            "refund_rate": self.refund_rate,
            "by_status": {k: v.to_dict() for k, v in self.by_status.items()},
            "by_date": {k: v.to_dict() for k, v in self.by_date.items()},
            "by_channel": {k: v.to_dict() for k, v in self.by_channel.items()},
            "overdue_unshipped": list(self.overdue_unshipped),
            "overdue_unpaid": list(self.overdue_unpaid),
        }


def _group(orders: list[Order], key_fn) -> dict[str, GroupStats]:
    groups: dict[str, GroupStats] = {}
    for order in orders:
        key = key_fn(order)
        stats = groups.get(key)
        if stats is None:
            stats = GroupStats()
            groups[key] = stats
        stats.count += 1
        stats.amount_cents += order.total_amount_cents
    return dict(sorted(groups.items()))


def summarize_by_status(orders: list[Order]) -> dict[str, GroupStats]:
    """Counts/amounts for every status (zero-filled, enum order)."""
    grouped = _group(orders, lambda o: o.status.name)
    return {status.name: grouped.get(status.name, GroupStats()) for status in OrderStatus}


def summarize_by_date(orders: list[Order]) -> dict[str, GroupStats]:
    def key(order: Order) -> str:
        return order.created_at.date().isoformat() if order.created_at else "unknown"

    return _group(orders, key)


def summarize_by_channel(orders: list[Order]) -> dict[str, GroupStats]:
    return _group(orders, lambda o: o.channel)


def find_overdue_unshipped(
    orders: list[Order],
    *,
    now: datetime | None = None,
    ship_timeout_hours: float = DEFAULT_SHIP_TIMEOUT_HOURS,
) -> list[str]:
    moment = now if now is not None else datetime.now(timezone.utc)
    overdue = []
    for order in orders:
        if order.status is not OrderStatus.PENDING_SHIPMENT:
            continue
        since = order.paid_at or order.created_at
        if since is None:
            continue
        if moment > since + timedelta(hours=ship_timeout_hours):
            overdue.append(order.order_id)
    return sorted(overdue)


def find_overdue_unpaid(
    orders: list[Order],
    *,
    now: datetime | None = None,
    unpaid_timeout_hours: float = 24.0,
) -> list[str]:
    moment = now if now is not None else datetime.now(timezone.utc)
    overdue = []
    for order in orders:
        if order.status is not OrderStatus.PENDING_PAYMENT:
            continue
        if order.created_at is None:
            continue
        if moment > order.created_at + timedelta(hours=unpaid_timeout_hours):
            overdue.append(order.order_id)
    return sorted(overdue)


def summarize(
    orders: list[Order],
    *,
    now: datetime | None = None,
    ship_timeout_hours: float = DEFAULT_SHIP_TIMEOUT_HOURS,
    unpaid_timeout_hours: float = 24.0,
) -> StatsReport:
    moment = now if now is not None else datetime.now(timezone.utc)
    total_orders = len(orders)
    total_amount = sum(o.total_amount_cents for o in orders)
    valid = [o for o in orders if o.status not in _EXCLUDED_FROM_NET]
    net_amount = sum(o.total_amount_cents for o in valid)
    refund_count = sum(1 for o in orders if o.status in _REFUND_STATUSES)
    return StatsReport(
        total_orders=total_orders,
        total_amount_cents=total_amount,
        net_amount_cents=net_amount,
        valid_order_count=len(valid),
        average_order_value_cents=(net_amount / len(valid)) if valid else 0.0,
        refund_count=refund_count,
        refund_rate=(refund_count / total_orders) if total_orders else 0.0,
        by_status=summarize_by_status(orders),
        by_date=summarize_by_date(orders),
        by_channel=summarize_by_channel(orders),
        overdue_unshipped=find_overdue_unshipped(
            orders, now=moment, ship_timeout_hours=ship_timeout_hours
        ),
        overdue_unpaid=find_overdue_unpaid(
            orders, now=moment, unpaid_timeout_hours=unpaid_timeout_hours
        ),
    )


def format_report(report: StatsReport) -> str:
    """Plain-text rendering of a report (used by the demo)."""
    lines = [
        f"订单总数: {report.total_orders}",
        f"订单总金额(分): {report.total_amount_cents}",
        f"净金额(分): {report.net_amount_cents}",
        f"有效订单数: {report.valid_order_count}",
        f"平均客单价(分): {report.average_order_value_cents:.2f}",
        f"退款订单数: {report.refund_count}",
        f"退款率: {report.refund_rate:.4f}",
        "按状态:",
    ]
    for name, stats in report.by_status.items():
        label = OrderStatus[name].label
        lines.append(f"  {label}({name}): {stats.count} 单, {stats.amount_cents} 分")
    lines.append("按日期:")
    for date, stats in report.by_date.items():
        lines.append(f"  {date}: {stats.count} 单, {stats.amount_cents} 分")
    lines.append("按渠道:")
    for channel, stats in report.by_channel.items():
        lines.append(f"  {channel}: {stats.count} 单, {stats.amount_cents} 分")
    lines.append(
        "超时未发货预警: "
        + (", ".join(report.overdue_unshipped) if report.overdue_unshipped else "无")
    )
    lines.append(
        "超时未付款预警: "
        + (", ".join(report.overdue_unpaid) if report.overdue_unpaid else "无")
    )
    return "\n".join(lines)
