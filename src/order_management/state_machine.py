"""Order status state machine with audit logging.

Legal flow::

    待付款 (PENDING_PAYMENT)
      -> 待发货 (PENDING_SHIPMENT)   payment received
      -> 已取消 (CANCELLED)          unpaid order cancelled
    待发货 (PENDING_SHIPMENT)
      -> 已发货 (SHIPPED)            parcel handed to carrier
      -> 退款中 (REFUND_PENDING)
    已发货 (SHIPPED)
      -> 已完成 (COMPLETED)          buyer confirmed / auto-confirmed
      -> 退款中 (REFUND_PENDING)
    已完成 (COMPLETED)
      -> 退款中 (REFUND_PENDING)     after-sales refund
    退款中 (REFUND_PENDING)
      -> 已退款 (REFUNDED)

``REFUNDED`` and ``CANCELLED`` are terminal.  Every other transition
is rejected with :class:`InvalidTransitionError` and leaves the order
unchanged.  Every accepted transition appends an
:class:`~order_management.models.AuditLogEntry`.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .models import AuditLogEntry, Order, OrderStatus

ALLOWED_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.PENDING_PAYMENT: frozenset(
        {OrderStatus.PENDING_SHIPMENT, OrderStatus.CANCELLED}
    ),
    OrderStatus.PENDING_SHIPMENT: frozenset(
        {OrderStatus.SHIPPED, OrderStatus.REFUND_PENDING}
    ),
    OrderStatus.SHIPPED: frozenset(
        {OrderStatus.COMPLETED, OrderStatus.REFUND_PENDING}
    ),
    OrderStatus.COMPLETED: frozenset({OrderStatus.REFUND_PENDING}),
    OrderStatus.REFUND_PENDING: frozenset({OrderStatus.REFUNDED}),
    OrderStatus.REFUNDED: frozenset(),
    OrderStatus.CANCELLED: frozenset(),
}

TERMINAL_STATUSES = frozenset({OrderStatus.REFUNDED, OrderStatus.CANCELLED})


class InvalidTransitionError(ValueError):
    """Raised when a status transition is not allowed."""

    def __init__(self, order_id: str, from_status: OrderStatus, to_status: OrderStatus):
        self.order_id = order_id
        self.from_status = from_status
        self.to_status = to_status
        allowed = ", ".join(
            sorted(s.label for s in ALLOWED_TRANSITIONS.get(from_status, frozenset()))
        ) or "无（终态）"
        super().__init__(
            f"order {order_id}: illegal transition "
            f"{from_status.label} -> {to_status.label}; allowed: {allowed}"
        )


def allowed_transitions(status: OrderStatus) -> frozenset[OrderStatus]:
    return ALLOWED_TRANSITIONS[status]


def can_transition(from_status: OrderStatus, to_status: OrderStatus) -> bool:
    return to_status in ALLOWED_TRANSITIONS.get(from_status, frozenset())


def _now(at: datetime | None) -> datetime:
    return at if at is not None else datetime.now(timezone.utc)


def transition(
    order: Order,
    to_status: OrderStatus,
    *,
    actor: str = "system",
    reason: str = "",
    at: datetime | None = None,
    audit_log: list[AuditLogEntry] | None = None,
) -> AuditLogEntry:
    """Move ``order`` to ``to_status`` or raise ``InvalidTransitionError``.

    On success the order status (and ``paid_at`` / ``shipped_at`` where
    relevant) is updated and an audit entry is returned; when
    ``audit_log`` is given the entry is also appended to it.  On
    failure the order is left completely unchanged.
    """
    from_status = order.status
    if not can_transition(from_status, to_status):
        raise InvalidTransitionError(order.order_id, from_status, to_status)
    moment = _now(at)
    order.status = to_status
    if to_status is OrderStatus.PENDING_SHIPMENT and order.paid_at is None:
        order.paid_at = moment
    if to_status is OrderStatus.SHIPPED and order.shipped_at is None:
        order.shipped_at = moment
    entry = AuditLogEntry(
        order_id=order.order_id,
        from_status=from_status,
        to_status=to_status,
        at=moment,
        actor=actor,
        reason=reason,
    )
    if audit_log is not None:
        audit_log.append(entry)
    return entry


class OrderManager:
    """In-memory collection of orders plus their audit log."""

    def __init__(self, orders: list[Order] | None = None):
        self._orders: dict[str, Order] = {}
        self.audit_log: list[AuditLogEntry] = []
        for order in orders or []:
            self.add_order(order)

    def add_order(self, order: Order, *, allow_duplicate: bool = False) -> Order:
        if not allow_duplicate and order.order_id in self._orders:
            raise ValueError(f"duplicate order_id: {order.order_id}")
        self._orders[order.order_id] = order
        return order

    def add_orders(self, orders: list[Order]) -> int:
        for order in orders:
            self.add_order(order)
        return len(orders)

    def get(self, order_id: str) -> Order:
        try:
            return self._orders[order_id]
        except KeyError:
            raise KeyError(f"order not found: {order_id}") from None

    def __contains__(self, order_id: str) -> bool:
        return order_id in self._orders

    def __len__(self) -> int:
        return len(self._orders)

    @property
    def orders(self) -> list[Order]:
        return list(self._orders.values())

    def transition_order(
        self,
        order_id: str,
        to_status: OrderStatus,
        *,
        actor: str = "system",
        reason: str = "",
        at: datetime | None = None,
    ) -> AuditLogEntry:
        order = self.get(order_id)
        return transition(
            order, to_status, actor=actor, reason=reason, at=at,
            audit_log=self.audit_log,
        )

    def pay(self, order_id: str, **kwargs) -> AuditLogEntry:
        return self.transition_order(order_id, OrderStatus.PENDING_SHIPMENT, **kwargs)

    def ship(self, order_id: str, **kwargs) -> AuditLogEntry:
        return self.transition_order(order_id, OrderStatus.SHIPPED, **kwargs)

    def complete(self, order_id: str, **kwargs) -> AuditLogEntry:
        return self.transition_order(order_id, OrderStatus.COMPLETED, **kwargs)

    def request_refund(self, order_id: str, **kwargs) -> AuditLogEntry:
        return self.transition_order(order_id, OrderStatus.REFUND_PENDING, **kwargs)

    def confirm_refund(self, order_id: str, **kwargs) -> AuditLogEntry:
        return self.transition_order(order_id, OrderStatus.REFUNDED, **kwargs)

    def cancel(self, order_id: str, **kwargs) -> AuditLogEntry:
        return self.transition_order(order_id, OrderStatus.CANCELLED, **kwargs)

    def audit_for(self, order_id: str) -> list[AuditLogEntry]:
        return [entry for entry in self.audit_log if entry.order_id == order_id]
