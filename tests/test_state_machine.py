import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from order_management import (
    InvalidTransitionError,
    Order,
    OrderManager,
    OrderStatus,
    allowed_transitions,
    can_transition,
    transition,
)

T0 = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)


def make_order(order_id="A1", status=OrderStatus.PENDING_PAYMENT):
    return Order(order_id=order_id, status=status, created_at=T0)


class TestLegalTransitions(unittest.TestCase):
    def test_full_happy_path(self):
        manager = OrderManager([make_order()])
        manager.pay("A1", at=T0, actor="buyer", reason="付款成功")
        self.assertEqual(manager.get("A1").status, OrderStatus.PENDING_SHIPMENT)
        self.assertEqual(manager.get("A1").paid_at, T0)
        manager.ship("A1", at=T0, actor="warehouse")
        self.assertEqual(manager.get("A1").status, OrderStatus.SHIPPED)
        self.assertEqual(manager.get("A1").shipped_at, T0)
        manager.complete("A1", at=T0)
        self.assertEqual(manager.get("A1").status, OrderStatus.COMPLETED)
        self.assertEqual(len(manager.audit_log), 3)

    def test_cancel_unpaid(self):
        order = make_order()
        entry = transition(order, OrderStatus.CANCELLED, at=T0)
        self.assertEqual(order.status, OrderStatus.CANCELLED)
        self.assertEqual(entry.from_status, OrderStatus.PENDING_PAYMENT)

    def test_refund_branch_from_each_paid_state(self):
        for start in (
            OrderStatus.PENDING_SHIPMENT,
            OrderStatus.SHIPPED,
            OrderStatus.COMPLETED,
        ):
            with self.subTest(start=start):
                order = make_order(status=start)
                transition(order, OrderStatus.REFUND_PENDING, at=T0)
                transition(order, OrderStatus.REFUNDED, at=T0)
                self.assertEqual(order.status, OrderStatus.REFUNDED)

    def test_audit_log_contents(self):
        log = []
        order = make_order()
        entry = transition(
            order, OrderStatus.PENDING_SHIPMENT,
            actor="payment-gateway", reason="微信支付", at=T0, audit_log=log,
        )
        self.assertEqual(log, [entry])
        self.assertEqual(entry.actor, "payment-gateway")
        self.assertEqual(entry.reason, "微信支付")
        self.assertIn("待付款->待发货", str(entry))

    def test_allowed_transitions_table(self):
        self.assertTrue(can_transition(OrderStatus.PENDING_PAYMENT, OrderStatus.PENDING_SHIPMENT))
        self.assertFalse(can_transition(OrderStatus.PENDING_PAYMENT, OrderStatus.SHIPPED))
        self.assertEqual(allowed_transitions(OrderStatus.REFUNDED), frozenset())
        self.assertEqual(allowed_transitions(OrderStatus.CANCELLED), frozenset())


class TestIllegalTransitions(unittest.TestCase):
    def test_skip_payment_rejected_and_order_unchanged(self):
        order = make_order()
        with self.assertRaises(InvalidTransitionError):
            transition(order, OrderStatus.SHIPPED, at=T0)
        self.assertEqual(order.status, OrderStatus.PENDING_PAYMENT)
        self.assertIsNone(order.shipped_at)

    def test_backwards_transition_rejected(self):
        order = make_order(status=OrderStatus.SHIPPED)
        with self.assertRaises(InvalidTransitionError):
            transition(order, OrderStatus.PENDING_SHIPMENT, at=T0)

    def test_same_status_rejected(self):
        order = make_order()
        with self.assertRaises(InvalidTransitionError):
            transition(order, OrderStatus.PENDING_PAYMENT, at=T0)

    def test_terminal_states_reject_everything(self):
        for terminal in (OrderStatus.REFUNDED, OrderStatus.CANCELLED):
            for target in OrderStatus:
                with self.subTest(terminal=terminal, target=target):
                    order = make_order(status=terminal)
                    with self.assertRaises(InvalidTransitionError):
                        transition(order, target, at=T0)

    def test_refund_pending_cannot_go_back(self):
        order = make_order(status=OrderStatus.REFUND_PENDING)
        with self.assertRaises(InvalidTransitionError):
            transition(order, OrderStatus.SHIPPED, at=T0)

    def test_unpaid_cannot_refund_directly(self):
        order = make_order()
        with self.assertRaises(InvalidTransitionError):
            transition(order, OrderStatus.REFUND_PENDING, at=T0)

    def test_error_message_names_allowed_targets(self):
        order = make_order()
        with self.assertRaises(InvalidTransitionError) as ctx:
            transition(order, OrderStatus.COMPLETED, at=T0)
        self.assertIn("待发货", str(ctx.exception))

    def test_manager_duplicate_and_missing(self):
        manager = OrderManager([make_order()])
        with self.assertRaises(ValueError):
            manager.add_order(make_order())
        with self.assertRaises(KeyError):
            manager.pay("NOPE", at=T0)


if __name__ == "__main__":
    unittest.main()
