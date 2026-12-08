# order-management-kit

[![Tests](https://github.com/xx6708603-sys/order-management-kit/actions/workflows/tests.yml/badge.svg)](https://github.com/xx6708603-sys/order-management-kit/actions/workflows/tests.yml) ![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)

零依赖的电商订单管理工具包（Python 3.11+，仅标准库）。覆盖中小电商日常订单处理全流程：CSV/JSON 订单导入、状态流转状态机、发货清单生成、异常订单标记、订单统计报表。

## 使用场景

- 多渠道（淘宝、京东、拼多多、抖音等）订单导出文件汇总处理，需要统一状态口径与审计留痕。
- 仓库按快递与仓库分组拣货、生成面单数据，对接打单软件或快递接口前的中间层。
- 运营每日巡检：超时未付款、地址缺失、金额对不上明细、重复订单号等异常订单筛查。
- 经营报表：按状态/日期/渠道的订单数与金额、退款率、平均客单价、超时未发货预警。
- 作为电商自动化服务的核心库：上层接店铺 API 定时拉单，下层输出拣货单、面单与报表。

## 功能一览

| 模块 | 能力 |
| --- | --- |
| `models` | `Order` / `OrderItem` / `OrderStatus`，金额统一用整数分，避免浮点误差 |
| `state_machine` | 待付款 → 待发货 → 已发货 → 已完成，退款分支（退款中 → 已退款）、未付款取消；非法流转抛 `InvalidTransitionError` 且订单不变；每次流转写审计日志 |
| `shipping` | 仅待发货订单可发货；按（仓库， 快递）分组生成拣货单、按 SKU 汇总拣货量、生成每单面单数据 |
| `anomaly` | 超时未付款、地址缺失/不完整、金额负数/零/与明细不符、重复订单号，共 7 类规则 |
| `stats` | 按状态/日期/渠道汇总订单数与金额、退款率、平均客单价、超时未发货/未付款预警 |
| `io_csv` | CSV 与 JSON 导入导出；坏行报错并指出行号，不静默丢单 |

状态机口径：

- 合法流转：待付款→待发货、待付款→已取消、待发货→已发货、待发货/已发货/已完成→退款中、退款中→已退款。已退款、已取消为终态。
- 统计口径：净金额与平均客单价排除已取消、已退款订单；退款率 =（退款中 + 已退款）/ 订单总数；分组金额为毛额。详见 `stats.py` 模块说明。

## 安装

零第三方依赖。克隆或下载本仓库后任选一种方式：

```bash
# 方式一：直接以源码运行（推荐试用）
PYTHONPATH=src python3 examples/demo.py

# 方式二：安装到当前环境
pip install .
```

要求 Python 3.11 或更高版本。

## Quick start

```python
from order_management import (
    OrderManager, OrderStatus, load_orders,
    generate_picking_lists, detect_anomalies, summarize, format_report,
)

# 1) 导入店铺导出的订单文件（.csv 或 .json）
manager = OrderManager(load_orders("orders.csv"))

# 2) 状态流转（非法流转会抛 InvalidTransitionError，审计自动留痕）
manager.pay("202612090001", actor="payment-gateway", reason="买家付款")
manager.ship("202612090001", actor="warehouse")
for entry in manager.audit_log:
    print(entry)

# 3) 发货清单：按仓库+快递分组，含 SKU 汇总与面单数据
for picking in generate_picking_lists(manager.orders):
    print(picking.warehouse, picking.carrier, picking.sku_summary)
    for waybill in picking.waybills:
        print(waybill.order_id, waybill.full_address, waybill.total_quantity)

# 4) 异常订单巡检
for anomaly in detect_anomalies(manager.orders):
    print(anomaly.order_id, anomaly.code, anomaly.message)

# 5) 统计报表
print(format_report(summarize(manager.orders)))
```

CSV 格式：一行一单，表头为
`order_id,channel,status,created_at,paid_at,total_amount,recipient_name,recipient_phone,address_province,address_city,address_district,address_detail,carrier,warehouse,items`。
其中 `status` 可用枚举名（`PENDING_SHIPMENT`）或中文标签（`待发货`）；`total_amount` 为元；`items` 形如 `SKU001:2:59.00:保温杯;SKU002:1:10.50`（SKU:数量:单价元[:品名]，分号分隔）。
JSON 格式：订单对象数组，结构与 `Order.to_dict()` 输出一致，金额可用 `total_amount`（元）或 `total_amount_cents`（分）。

## Demo 与真实输出

运行完整示例（导入 → 状态流转 → 发货清单 → 异常标记 → 统计报表）：

```bash
PYTHONPATH=src python3 examples/demo.py
```

以下为实际运行输出，逐字摘录：

```text
导入订单: 7 单

== 状态流转 ==
非法流转被拒绝: order 202612090004: illegal transition 待付款 -> 已发货; allowed: 已取消, 待发货
审计: 2026-12-09T18:00:00+00:00 202612090001 待付款->待发货 by payment-gateway (买家付款)
审计: 2026-12-09T18:00:00+00:00 202612090005 已发货->已完成 by buyer (确认收货)
审计: 2026-12-09T18:00:00+00:00 202612090006 已完成->退款中 by buyer (七天无理由)
审计: 2026-12-09T18:00:00+00:00 202612090006 退款中->已退款 by finance (退款到账)

== 发货清单 ==
拣货单 仓库=WH-A 快递=SF 订单数=3 总件数=8
  SKU汇总: SKU001x3, SKU002x5
  订单: 202612090001, 202612090003, 202612090007
  面单 202612090001 -> 张三 浙江省杭州市西湖区文三路100号2幢 共3件
  面单 202612090003 -> 王五 浙江省宁波市鄞州区钱湖北路66号 共1件
  面单 202612090007 -> 周九 浙江省温州市鹿城区人民路12号 共4件
拣货单 仓库=WH-B 快递=YTO 订单数=1 总件数=1
  SKU汇总: SKU003x1
  订单: 202612090002
  面单 202612090002 -> 李四 广东省深圳市南山区科技园路8号3栋 共1件

== 异常订单 ==
202612090004 [ADDRESS_MISSING] 地址缺失：recipient_phone, address_detail
202612090004 [OVERDUE_UNPAID] 超时未付款：已等待 70.0 小时（阈值 24 小时）
202612090007 [AMOUNT_MISMATCH] 金额异常：订单金额 12000 分与明细合计 4200 分不符
异常合计: 3 条

== 统计报表 ==
订单总数: 7
订单总金额(分): 93940
净金额(分): 88040
有效订单数: 6
平均客单价(分): 14673.33
退款订单数: 1
退款率: 0.1429
按状态:
  待付款(PENDING_PAYMENT): 1 单, 8800 分
  待发货(PENDING_SHIPMENT): 4 单, 59340 分
  已发货(SHIPPED): 0 单, 0 分
  已完成(COMPLETED): 1 单, 19900 分
  退款中(REFUND_PENDING): 0 单, 0 分
  已退款(REFUNDED): 1 单, 5900 分
  已取消(CANCELLED): 0 单, 0 分
按日期:
  2026-12-05: 1 单, 5900 分
  2026-12-06: 1 单, 8800 分
  2026-12-07: 1 单, 29900 分
  2026-12-08: 1 单, 19900 分
  2026-12-09: 3 单, 29440 分
按渠道:
  douyin: 1 单, 19900 分
  jd: 2 单, 35800 分
  pdd: 2 单, 16590 分
  taobao: 2 单, 21650 分
超时未发货预警: 202612090002
超时未付款预警: 202612090004
```

## 运行测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

测试覆盖状态机合法/非法流转、发货清单生成、异常标记各规则、统计汇总、CSV/JSON 往返，以及随机对照：随机生成订单集后，与独立暴力参考实现逐项对照统计与异常标记结果。

## 限制

- 内存模型：`OrderManager` 为进程内存储，不含数据库持久化；大批量订单需自行分片或落库后调用纯函数模块（`shipping` / `anomaly` / `stats` 均为无状态函数）。
- 地址完整性为规则判断（必填字段、详细地址长度、手机号位数），不做真实地址库校验与快递可达性校验。
- 金额口径以订单声明金额与明细合计比对为准，不处理优惠分摊、运费、税费的拆分规则；如店铺导出含运费，需在导入前并入明细或调整比对口径。
- 面单数据为结构化字段，不含快递公司面单模板渲染与电子面单接口调用。
- 时间比较要求带时区的 `datetime` 一致使用；导入的 ISO 时间字符串建议带时区偏移。

## 变现对接（电商自动化服务）

本工具包可作为电商自动化服务的可交付核心，按服务形态组合收费：

- 店铺订单自动化：对接淘宝/京东/拼多多开放平台定时拉单，自动流转状态、生成拣货单与面单数据、推送异常订单到企业微信/钉钉，按店铺月费或按单量阶梯收费。
- 仓配协同：按仓库与快递分组的拣货单直接对接打单软件与快递电子面单接口，减少人工分单错误，按仓或按单收费。
- 运营巡检与报表：每日自动生成异常清单与经营报表（退款率、客单价、超时预警），作为代运营或店铺诊断服务的交付物。
- 定制开发：以本包为底座承接订单中台、OMS 轻量系统开发，状态机与审计日志满足财务对账留痕要求。
- 培训与咨询：面向中小商家交付订单处理 SOP 与自动化培训，工具包作为配套实操材料。

合规提示：对接平台 API 时遵守各平台开放平台规则与数据使用授权；订单中的收货人姓名、电话、地址属个人信息，服务交付中应做最小化收集、加密存储与访问控制。

## 路线图

- 0.2：订单批量导入校验报告（逐行错误汇总而非首错即停）、导出 Excel 兼容的报表文件。
- 0.3：快递电子面单接口适配层（主流快递下单与轨迹查询）、拣货波次策略（按时效/区域分波）。
- 0.4：持久化适配示例（SQLite 落库与增量同步）、多店铺多仓权限模型。
- 1.0 后续：售后工单流（退货入仓、换货重发）、对账模块（平台账单与订单金额逐单核对）。

## 许可证

MIT，见 `LICENSE`。


## FAQ
### How can I process e-commerce orders from multiple platforms in one place?

Export orders as CSV/JSON from each platform and load them with load_orders(). The kit normalizes them into one model with a single status vocabulary and an audit log, so multi-channel orders can be shipped, checked, and reported consistently.
### How do shipping/picking lists work?

generate_picking_lists() takes orders in "awaiting shipment" status and groups them by warehouse and carrier, producing per-group picking lists with SKU totals plus label data for each order — ready to feed a label-printing tool or carrier API.
### What order problems does it catch automatically?

Seven anomaly rules: unpaid timeout, missing address, incomplete address, negative amount, zero amount, order total not matching line items, and duplicate order numbers. A daily run gives operations a ready-made exception list.
### How are refunds and cancellations handled?

They are explicit states in the state machine: awaiting-shipment/shipped/completed orders can move to "refunding" then "refunded"; unpaid orders can be cancelled. Refunded and cancelled are terminal states, and net revenue / average order value exclude them.
---

*Need this adapted to your files and rules, or done for you? Custom service: [AI Workflow Automation — n8n / Make, end to end](https://www.fiverr.com/dishaodev/build-your-ai-workflow-automation-with-n8n-or-make-end-to-end-4329) (from $60). Related open-source tools: [inventory-tracker-lite](https://github.com/xx6708603-sys/inventory-tracker-lite), [price-monitor-toolkit](https://github.com/xx6708603-sys/price-monitor-toolkit), [sales-report-automation](https://github.com/xx6708603-sys/sales-report-automation).*
