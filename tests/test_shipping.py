import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from order_management import (
    Order,
    OrderItem,
    OrderStatus,
    generate_picking_lists,
    generate_waybills,
    shippable_orders,
    summarize_sku,
)


def order(order_id, status=OrderStatus.PENDING_SHIPMENT, warehouse="WH-A",
          carrier="SF", items=None):
    return Order(
        order_id=order_id,
        status=status,
        warehouse=warehouse,
        carrier=carrier,
        items=items or [OrderItem("SKU1", 2, 1000)],
        total_amount_cents=2000,
        recipient_name="张三",
        recipient_phone="13800000000",
        address_province="浙江省",
        address_city="杭州市",
        address_district="西湖区",
        address_detail="文三路 100 号",
    )


class TestShipping(unittest.TestCase):
    def setUp(self):
        self.orders = [
            order("B2", warehouse="WH-A", carrier="SF",
                  items=[OrderItem("SKU1", 1, 1000), OrderItem("SKU2", 3, 500)]),
            order("A1", warehouse="WH-A", carrier="SF",
                  items=[OrderItem("SKU1", 2, 1000)]),
            order("C3", warehouse="WH-A", carrier="YTO",
                  items=[OrderItem("SKU2", 1, 500)]),
            order("D4", warehouse="WH-B", carrier="SF",
                  items=[OrderItem("SKU3", 5, 200)]),
            order("E5", status=OrderStatus.PENDING_PAYMENT),
            order("F6", status=OrderStatus.SHIPPED),
        ]

    def test_only_pending_shipment_is_shippable(self):
        ids = [o.order_id for o in shippable_orders(self.orders)]
        self.assertEqual(ids, ["A1", "B2", "C3", "D4"])

    def test_grouping_by_warehouse_and_carrier(self):
        lists = generate_picking_lists(self.orders)
        keys = [(p.warehouse, p.carrier) for p in lists]
        self.assertEqual(keys, [("WH-A", "SF"), ("WH-A", "YTO"), ("WH-B", "SF")])
        self.assertEqual(lists[0].order_ids, ["A1", "B2"])

    def test_sku_summary_per_picking_list(self):
        lists = generate_picking_lists(self.orders)
        self.assertEqual(lists[0].sku_summary, {"SKU1": 3, "SKU2": 3})
        self.assertEqual(lists[0].total_items, 6)
        self.assertEqual(lists[1].sku_summary, {"SKU2": 1})

    def test_global_sku_summary(self):
        summary = summarize_sku(shippable_orders(self.orders))
        self.assertEqual(summary, {"SKU1": 3, "SKU2": 4, "SKU3": 5})

    def test_waybills_carry_address_and_items(self):
        waybills = generate_waybills(self.orders)
        self.assertEqual([w.order_id for w in waybills], ["A1", "B2", "C3", "D4"])
        first = waybills[1]
        self.assertEqual(first.sku_quantities, {"SKU1": 1, "SKU2": 3})
        self.assertEqual(first.total_quantity, 4)
        self.assertEqual(first.full_address, "浙江省杭州市西湖区文三路 100 号")
        self.assertEqual(first.recipient_phone, "13800000000")

    def test_empty_input(self):
        self.assertEqual(generate_picking_lists([]), [])
        self.assertEqual(generate_waybills([]), [])
        self.assertEqual(summarize_sku([]), {})


if __name__ == "__main__":
    unittest.main()
