import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from order_management import (
    Order,
    OrderItem,
    OrderStatus,
    detect_anomalies,
    detect_for_order,
)

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def healthy(order_id="H1", **overrides):
    data = dict(
        order_id=order_id,
        status=OrderStatus.PENDING_SHIPMENT,
        items=[OrderItem("SKU1", 2, 5000)],
        total_amount_cents=10000,
        created_at=NOW - timedelta(hours=2),
        paid_at=NOW - timedelta(hours=1),
        recipient_name="李四",
        recipient_phone="13911112222",
        address_province="广东省",
        address_city="深圳市",
        address_district="南山区",
        address_detail="科技园路 8 号 3 栋",
    )
    data.update(overrides)
    return Order(**data)


def codes(order, **kwargs):
    return [a.code for a in detect_for_order(order, now=NOW, **kwargs)]


class TestAnomalyRules(unittest.TestCase):
    def test_healthy_order_has_no_anomaly(self):
        self.assertEqual(codes(healthy()), [])

    def test_overdue_unpaid(self):
        order = healthy(
            status=OrderStatus.PENDING_PAYMENT,
            created_at=NOW - timedelta(hours=30),
            paid_at=None,
        )
        self.assertIn("OVERDUE_UNPAID", codes(order))

    def test_unpaid_within_timeout_ok(self):
        order = healthy(
            status=OrderStatus.PENDING_PAYMENT,
            created_at=NOW - timedelta(hours=23),
            paid_at=None,
        )
        self.assertNotIn("OVERDUE_UNPAID", codes(order))

    def test_paid_order_never_overdue_unpaid(self):
        order = healthy(created_at=NOW - timedelta(days=10))
        self.assertNotIn("OVERDUE_UNPAID", codes(order))

    def test_address_missing(self):
        order = healthy(address_detail="", recipient_phone="")
        result = codes(order)
        self.assertIn("ADDRESS_MISSING", result)
        self.assertNotIn("ADDRESS_INCOMPLETE", result)

    def test_address_incomplete_short_detail(self):
        order = healthy(address_detail="某路1号")
        self.assertIn("ADDRESS_INCOMPLETE", codes(order))

    def test_address_incomplete_short_phone(self):
        order = healthy(recipient_phone="12345")
        self.assertIn("ADDRESS_INCOMPLETE", codes(order))

    def test_amount_negative_total(self):
        order = healthy(total_amount_cents=-100)
        self.assertIn("AMOUNT_NEGATIVE", codes(order))
        self.assertNotIn("AMOUNT_MISMATCH", codes(order))

    def test_amount_negative_unit_price(self):
        order = healthy(items=[OrderItem("SKU1", 1, -500)], total_amount_cents=-500)
        self.assertIn("AMOUNT_NEGATIVE", codes(order))

    def test_amount_zero(self):
        order = healthy(total_amount_cents=0)
        self.assertIn("AMOUNT_ZERO", codes(order))
        self.assertNotIn("AMOUNT_MISMATCH", codes(order))

    def test_amount_mismatch(self):
        order = healthy(total_amount_cents=9999)
        self.assertIn("AMOUNT_MISMATCH", codes(order))

    def test_amount_match_ok(self):
        order = healthy(
            items=[OrderItem("A", 3, 333), OrderItem("B", 1, 1)],
            total_amount_cents=1000,
        )
        self.assertEqual(codes(order), [])

    def test_duplicate_order_id(self):
        orders = [healthy("DUP"), healthy("OK"), healthy("DUP"), healthy("DUP")]
        found = detect_anomalies(orders, now=NOW)
        dup = [a for a in found if a.code == "DUPLICATE_ORDER_ID"]
        self.assertEqual(len(dup), 2)
        self.assertTrue(all(a.order_id == "DUP" for a in dup))

    def test_results_sorted_deterministically(self):
        orders = [
            healthy("Z9", total_amount_cents=0),
            healthy("A1", address_detail=""),
        ]
        found = detect_anomalies(orders, now=NOW)
        keys = [(a.order_id, a.code) for a in found]
        self.assertEqual(keys, sorted(keys))


if __name__ == "__main__":
    unittest.main()
