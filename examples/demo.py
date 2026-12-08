"""End-to-end demo: import -> transitions -> shipping -> anomalies -> stats.

Run from the repository root:

    PYTHONPATH=src python3 examples/demo.py
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from order_management import (
    InvalidTransitionError,
    OrderManager,
    OrderStatus,
    detect_anomalies,
    format_picking_list,
    format_report,
    generate_picking_lists,
    parse_orders_csv,
    summarize,
)

NOW = datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc)

CSV_TEXT = """order_id,channel,status,created_at,paid_at,total_amount,recipient_name,recipient_phone,address_province,address_city,address_district,address_detail,carrier,warehouse,items
202612090001,taobao,PENDING_PAYMENT,2026-12-09T09:12:00+00:00,,128.50,张三,13800000000,浙江省,杭州市,西湖区,文三路100号2幢,SF,WH-A,SKU001:2:59.00:保温杯;SKU002:1:10.50:杯垫
202612090002,jd,PENDING_SHIPMENT,2026-12-07T08:30:00+00:00,2026-12-07T08:35:00+00:00,299.00,李四,13911112222,广东省,深圳市,南山区,科技园路8号3栋,YTO,WH-B,SKU003:1:299.00:机械键盘
202612090003,pdd,PENDING_SHIPMENT,2026-12-09T11:20:00+00:00,2026-12-09T11:21:00+00:00,45.90,王五,13722223333,浙江省,宁波市,鄞州区,钱湖北路66号,SF,WH-A,SKU001:1:45.90:保温杯
202612090004,taobao,PENDING_PAYMENT,2026-12-06T20:00:00+00:00,,88.00,赵六,,江苏省,南京市,鼓楼区,,ZTO,WH-A,SKU004:2:44.00:数据线
202612090005,douyin,SHIPPED,2026-12-08T15:40:00+00:00,2026-12-08T15:42:00+00:00,199.00,钱七,13633334444,四川省,成都市,武侯区,天府大道100号,SF,WH-B,SKU005:1:199.00:蓝牙耳机
202612090006,jd,COMPLETED,2026-12-05T10:05:00+00:00,2026-12-05T10:06:00+00:00,59.00,孙八,13544445555,浙江省,杭州市,滨江区,江南大道88号,YTO,WH-A,SKU001:1:59.00:保温杯
202612090007,pdd,PENDING_SHIPMENT,2026-12-09T13:00:00+00:00,2026-12-09T13:01:00+00:00,120.00,周九,13455556666,浙江省,温州市,鹿城区,人民路12号,SF,WH-A,SKU002:4:10.50:杯垫
"""


def main() -> None:
    orders = parse_orders_csv(CSV_TEXT)
    manager = OrderManager(orders)
    print(f"导入订单: {len(manager)} 单")

    print("\n== 状态流转 ==")
    manager.pay("202612090001", actor="payment-gateway", reason="买家付款", at=NOW)
    manager.complete("202612090005", actor="buyer", reason="确认收货", at=NOW)
    manager.request_refund("202612090006", actor="buyer", reason="七天无理由", at=NOW)
    manager.confirm_refund("202612090006", actor="finance", reason="退款到账", at=NOW)
    try:
        manager.ship("202612090004", actor="warehouse", at=NOW)
    except InvalidTransitionError as exc:
        print(f"非法流转被拒绝: {exc}")
    for entry in manager.audit_log:
        print(f"审计: {entry}")

    print("\n== 发货清单 ==")
    picking_lists = generate_picking_lists(manager.orders)
    for picking in picking_lists:
        print(format_picking_list(picking))
        for waybill in picking.waybills:
            print(
                f"  面单 {waybill.order_id} -> {waybill.recipient_name} "
                f"{waybill.full_address} 共{waybill.total_quantity}件"
            )

    print("\n== 异常订单 ==")
    anomalies = detect_anomalies(manager.orders, now=NOW)
    for anomaly in anomalies:
        print(anomaly)
    print(f"异常合计: {len(anomalies)} 条")

    print("\n== 统计报表 ==")
    report = summarize(manager.orders, now=NOW)
    print(format_report(report))


if __name__ == "__main__":
    main()
