import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from order_management import (
    OrderStatus,
    dump_orders_csv,
    dump_orders_json,
    parse_orders_csv,
    parse_orders_json,
    yuan_to_cents,
)

CSV_TEXT = """order_id,channel,status,created_at,paid_at,total_amount,recipient_name,recipient_phone,address_province,address_city,address_district,address_detail,carrier,warehouse,items
202612090001,taobao,待发货,2026-12-09T09:00:00+00:00,2026-12-09T09:05:00+00:00,128.50,张三,13800000000,浙江省,杭州市,西湖区,文三路100号,SF,WH-A,SKU001:2:59.00:保温杯;SKU002:1:10.50
202612090002,jd,PENDING_PAYMENT,2026-12-09T10:00:00+00:00,,59.00,李四,13911112222,广东省,深圳市,南山区,科技园路8号,YTO,WH-B,SKU001:1:59.00
"""

JSON_TEXT = """[
  {
    "order_id": "J1",
    "channel": "pdd",
    "status": "已发货",
    "created_at": "2026-12-08T08:00:00+00:00",
    "total_amount": "20.00",
    "recipient_name": "王五",
    "items": [{"sku": "SKU9", "quantity": 4, "unit_price": "5.00", "name": "贴纸"}]
  }
]"""


class TestIo(unittest.TestCase):
    def test_csv_import(self):
        orders = parse_orders_csv(CSV_TEXT)
        self.assertEqual(len(orders), 2)
        first = orders[0]
        self.assertEqual(first.status, OrderStatus.PENDING_SHIPMENT)
        self.assertEqual(first.total_amount_cents, 12850)
        self.assertEqual(first.items_total_cents, 12850)
        self.assertEqual(first.items[0].name, "保温杯")
        self.assertEqual(first.full_address, "浙江省杭州市西湖区文三路100号")
        self.assertIsNone(orders[1].paid_at)

    def test_json_import(self):
        orders = parse_orders_json(JSON_TEXT)
        self.assertEqual(orders[0].status, OrderStatus.SHIPPED)
        self.assertEqual(orders[0].total_amount_cents, 2000)
        self.assertEqual(orders[0].items[0].unit_price_cents, 500)

    def test_json_wrapped_orders_key(self):
        orders = parse_orders_json('{"orders": ' + JSON_TEXT + "}")
        self.assertEqual(len(orders), 1)

    def test_csv_roundtrip(self):
        orders = parse_orders_csv(CSV_TEXT)
        again = parse_orders_csv(dump_orders_csv(orders))
        self.assertEqual(
            [(o.order_id, o.total_amount_cents, o.status) for o in again],
            [(o.order_id, o.total_amount_cents, o.status) for o in orders],
        )
        self.assertEqual(again[0].items[0].name, "保温杯")

    def test_json_roundtrip(self):
        orders = parse_orders_json(JSON_TEXT)
        again = parse_orders_json(dump_orders_json(orders))
        self.assertEqual(again[0].order_id, "J1")
        self.assertEqual(again[0].items_total_cents, 2000)

    def test_bad_row_reports_row_number(self):
        bad = CSV_TEXT.replace("SKU001:2:59.00:保温杯", "BROKEN")
        with self.assertRaises(ValueError) as ctx:
            parse_orders_csv(bad)
        self.assertIn("row 2", str(ctx.exception))

    def test_missing_order_id_rejected(self):
        with self.assertRaises(ValueError):
            parse_orders_csv("order_id,status\n,PENDING_PAYMENT\n")

    def test_yuan_to_cents_rounding(self):
        self.assertEqual(yuan_to_cents("0.005"), 1)
        self.assertEqual(yuan_to_cents("10"), 1000)
        self.assertEqual(yuan_to_cents("-3.50"), -350)


if __name__ == "__main__":
    unittest.main()
