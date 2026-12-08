"""Randomized cross-check against an independent brute-force reference.

The reference functions below re-derive statistics and anomaly codes
with plain loops written directly from the documented definitions.
They deliberately do not call the library's stats/anomaly helpers, so
a bug in the library cannot hide by agreeing with itself.
"""
import random
import sys
import unittest
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from order_management import (
    Order,
    OrderItem,
    OrderStatus,
    detect_anomalies,
    generate_picking_lists,
    summarize,
)

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
UNPAID_TIMEOUT = 24.0
SHIP_TIMEOUT = 48.0


def random_orders(rng: random.Random, count: int) -> list[Order]:
    orders = []
    statuses = list(OrderStatus)
    channels = ["taobao", "jd", "pdd", "douyin"]
    skus = ["SKU-A", "SKU-B", "SKU-C", "SKU-D"]
    for i in range(count):
        # Occasionally reuse an id to exercise duplicate detection.
        order_id = f"R{rng.randrange(max(1, count - 3)):04d}" if rng.random() < 0.15 else f"R{i:04d}"
        items = []
        for _ in range(rng.randrange(0, 4)):
            items.append(
                OrderItem(
                    sku=rng.choice(skus),
                    quantity=rng.choice([0, 1, 1, 2, 3]),
                    unit_price_cents=rng.choice([-100, 0, 199, 500, 1299, 5000]),
                )
            )
        items_total = sum(it.quantity * it.unit_price_cents for it in items)
        roll = rng.random()
        if roll < 0.55:
            total = items_total
        elif roll < 0.65:
            total = 0
        elif roll < 0.75:
            total = -rng.randrange(1, 1000)
        else:
            total = items_total + rng.choice([-500, 1, 777])
        created = NOW - timedelta(hours=rng.choice([1, 5, 23, 25, 60, 200]))
        status = rng.choice(statuses)
        paid = None
        if status is not OrderStatus.PENDING_PAYMENT and rng.random() < 0.8:
            paid = created + timedelta(hours=rng.choice([1, 10, 90]))
        address_ok = rng.random() < 0.7
        orders.append(
            Order(
                order_id=order_id,
                channel=rng.choice(channels),
                status=status,
                items=items,
                total_amount_cents=total,
                created_at=created,
                paid_at=paid,
                recipient_name="买家" if address_ok else "",
                recipient_phone="13800000000" if address_ok else rng.choice(["", "123"]),
                address_province="浙江省" if address_ok else "",
                address_city="杭州市" if address_ok else "",
                address_district="西湖区",
                address_detail="文三路100号1幢" if address_ok else rng.choice(["", "某路1号"]),
                carrier=rng.choice(["SF", "YTO", "ZTO"]),
                warehouse=rng.choice(["WH-A", "WH-B"]),
            )
        )
    return orders


def reference_stats(orders):
    total_orders = len(orders)
    gross = 0
    net = 0
    valid = 0
    refunds = 0
    by_status = {}
    by_date = {}
    by_channel = {}
    overdue_ship = []
    overdue_unpaid = []
    for o in orders:
        gross += o.total_amount_cents
        if o.status not in (OrderStatus.CANCELLED, OrderStatus.REFUNDED):
            net += o.total_amount_cents
            valid += 1
        if o.status in (OrderStatus.REFUND_PENDING, OrderStatus.REFUNDED):
            refunds += 1
        for table, key in (
            (by_status, o.status.name),
            (by_date, o.created_at.date().isoformat()),
            (by_channel, o.channel),
        ):
            entry = table.setdefault(key, [0, 0])
            entry[0] += 1
            entry[1] += o.total_amount_cents
        if o.status is OrderStatus.PENDING_SHIPMENT:
            since = o.paid_at if o.paid_at is not None else o.created_at
            if NOW > since + timedelta(hours=SHIP_TIMEOUT):
                overdue_ship.append(o.order_id)
        if o.status is OrderStatus.PENDING_PAYMENT:
            if NOW > o.created_at + timedelta(hours=UNPAID_TIMEOUT):
                overdue_unpaid.append(o.order_id)
    return {
        "total_orders": total_orders,
        "gross": gross,
        "net": net,
        "valid": valid,
        "aov": net / valid if valid else 0.0,
        "refunds": refunds,
        "refund_rate": refunds / total_orders if total_orders else 0.0,
        "by_status": by_status,
        "by_date": by_date,
        "by_channel": by_channel,
        "overdue_ship": sorted(overdue_ship),
        "overdue_unpaid": sorted(overdue_unpaid),
    }


def reference_anomaly_codes(orders):
    """Return Counter of (order_id, code) from first principles."""
    result = Counter()
    id_counts = Counter(o.order_id for o in orders)
    seen = Counter()
    for o in orders:
        if o.status is OrderStatus.PENDING_PAYMENT:
            if NOW > o.created_at + timedelta(hours=UNPAID_TIMEOUT):
                result[(o.order_id, "OVERDUE_UNPAID")] += 1
        missing = (
            not o.recipient_name.strip()
            or not o.recipient_phone.strip()
            or not o.address_province.strip()
            or not o.address_city.strip()
            or not o.address_detail.strip()
        )
        if missing:
            result[(o.order_id, "ADDRESS_MISSING")] += 1
        else:
            digits = sum(1 for ch in o.recipient_phone if ch.isdigit())
            if len(o.address_detail.strip()) < 5 or digits < 7:
                result[(o.order_id, "ADDRESS_INCOMPLETE")] += 1
        negative = o.total_amount_cents < 0 or any(
            it.unit_price_cents < 0 or it.quantity <= 0 for it in o.items
        )
        if negative:
            result[(o.order_id, "AMOUNT_NEGATIVE")] += 1
        elif o.total_amount_cents == 0:
            result[(o.order_id, "AMOUNT_ZERO")] += 1
        elif o.items and o.total_amount_cents != sum(
            it.quantity * it.unit_price_cents for it in o.items
        ):
            result[(o.order_id, "AMOUNT_MISMATCH")] += 1
        seen[o.order_id] += 1
        if id_counts[o.order_id] > 1 and seen[o.order_id] > 1:
            result[(o.order_id, "DUPLICATE_ORDER_ID")] += 1
    return result


def reference_picking(orders):
    groups = {}
    for o in orders:
        if o.status is not OrderStatus.PENDING_SHIPMENT:
            continue
        key = (o.warehouse, o.carrier)
        group = groups.setdefault(key, {"ids": [], "sku": Counter()})
        group["ids"].append(o.order_id)
        for it in o.items:
            group["sku"][it.sku] += it.quantity
    for group in groups.values():
        group["ids"].sort()
    return groups


class TestRandomReference(unittest.TestCase):
    def check_dataset(self, orders):
        ref = reference_stats(orders)
        report = summarize(
            orders, now=NOW,
            ship_timeout_hours=SHIP_TIMEOUT,
            unpaid_timeout_hours=UNPAID_TIMEOUT,
        )
        self.assertEqual(report.total_orders, ref["total_orders"])
        self.assertEqual(report.total_amount_cents, ref["gross"])
        self.assertEqual(report.net_amount_cents, ref["net"])
        self.assertEqual(report.valid_order_count, ref["valid"])
        self.assertAlmostEqual(report.average_order_value_cents, ref["aov"], places=9)
        self.assertEqual(report.refund_count, ref["refunds"])
        self.assertAlmostEqual(report.refund_rate, ref["refund_rate"], places=12)
        for name, stats in report.by_status.items():
            expected = ref["by_status"].get(name, [0, 0])
            self.assertEqual([stats.count, stats.amount_cents], expected, name)
        for table_name, table, ref_table in (
            ("by_date", report.by_date, ref["by_date"]),
            ("by_channel", report.by_channel, ref["by_channel"]),
        ):
            self.assertEqual(set(table), set(ref_table), table_name)
            for key, stats in table.items():
                self.assertEqual([stats.count, stats.amount_cents], ref_table[key], key)
        self.assertEqual(report.overdue_unshipped, ref["overdue_ship"])
        self.assertEqual(report.overdue_unpaid, ref["overdue_unpaid"])

        found = Counter((a.order_id, a.code) for a in detect_anomalies(
            orders, now=NOW, unpaid_timeout_hours=UNPAID_TIMEOUT))
        self.assertEqual(found, reference_anomaly_codes(orders))

        ref_groups = reference_picking(orders)
        lists = generate_picking_lists(orders)
        self.assertEqual(
            {(p.warehouse, p.carrier) for p in lists}, set(ref_groups)
        )
        for picking in lists:
            expected = ref_groups[(picking.warehouse, picking.carrier)]
            self.assertEqual(picking.order_ids, expected["ids"])
            self.assertEqual(dict(picking.sku_summary), dict(expected["sku"]))

    def test_seeded_random_datasets(self):
        for seed in (1, 7, 42, 2026, 31337):
            with self.subTest(seed=seed):
                rng = random.Random(seed)
                self.check_dataset(random_orders(rng, 120))

    def test_empty_and_single(self):
        self.check_dataset([])
        rng = random.Random(99)
        self.check_dataset(random_orders(rng, 1))


if __name__ == "__main__":
    unittest.main()
