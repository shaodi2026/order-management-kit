import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from order_management import Order, OrderItem, OrderStatus, summarize

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def order(order_id, status, cents, channel="taobao", days_ago=0, paid_hours_ago=None):
    created = NOW - timedelta(days=days_ago)
    paid = NOW - timedelta(hours=paid_hours_ago) if paid_hours_ago is not None else None
    return Order(
        order_id=order_id,
        status=status,
        total_amount_cents=cents,
        channel=channel,
        created_at=created,
        paid_at=paid,
        items=[OrderItem("SKU1", 1, cents)] if cents > 0 else [],
    )


class TestStats(unittest.TestCase):
    def setUp(self):
        self.orders = [
            order("1", OrderStatus.COMPLETED, 10000, channel="taobao", days_ago=1),
            order("2", OrderStatus.SHIPPED, 20000, channel="taobao", days_ago=1),
            order("3", OrderStatus.PENDING_SHIPMENT, 30000, channel="jd",
                  days_ago=0, paid_hours_ago=100),
            order("4", OrderStatus.PENDING_SHIPMENT, 5000, channel="jd",
                  days_ago=0, paid_hours_ago=5),
            order("5", OrderStatus.REFUNDED, 8000, channel="jd", days_ago=2),
            order("6", OrderStatus.REFUND_PENDING, 7000, channel="pdd", days_ago=2),
            order("7", OrderStatus.CANCELLED, 4000, channel="pdd", days_ago=2),
            order("8", OrderStatus.PENDING_PAYMENT, 6000, channel="taobao", days_ago=3),
        ]
        self.report = summarize(self.orders, now=NOW)

    def test_totals(self):
        self.assertEqual(self.report.total_orders, 8)
        self.assertEqual(self.report.total_amount_cents, 90000)
        # net excludes refunded (8000) and cancelled (4000)
        self.assertEqual(self.report.net_amount_cents, 78000)
        self.assertEqual(self.report.valid_order_count, 6)

    def test_average_order_value(self):
        self.assertAlmostEqual(self.report.average_order_value_cents, 78000 / 6)

    def test_refund_rate(self):
        self.assertEqual(self.report.refund_count, 2)
        self.assertAlmostEqual(self.report.refund_rate, 0.25)

    def test_by_status_zero_filled(self):
        self.assertEqual(self.report.by_status["COMPLETED"].count, 1)
        self.assertEqual(self.report.by_status["PENDING_SHIPMENT"].count, 2)
        self.assertEqual(self.report.by_status["PENDING_SHIPMENT"].amount_cents, 35000)
        self.assertEqual(set(self.report.by_status), {s.name for s in OrderStatus})

    def test_by_channel(self):
        self.assertEqual(self.report.by_channel["taobao"].count, 3)
        self.assertEqual(self.report.by_channel["jd"].amount_cents, 43000)

    def test_by_date(self):
        self.assertEqual(self.report.by_date["2026-12-08"].count, 2)
        self.assertEqual(self.report.by_date["2026-12-09"].count, 2)

    def test_overdue_unshipped_warning(self):
        self.assertEqual(self.report.overdue_unshipped, ["3"])

    def test_overdue_unpaid_warning(self):
        self.assertEqual(self.report.overdue_unpaid, ["8"])

    def test_empty(self):
        report = summarize([], now=NOW)
        self.assertEqual(report.total_orders, 0)
        self.assertEqual(report.refund_rate, 0.0)
        self.assertEqual(report.average_order_value_cents, 0.0)


if __name__ == "__main__":
    unittest.main()
