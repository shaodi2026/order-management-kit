"""order-management-kit: e-commerce order lifecycle, shipping and stats.

Zero-dependency toolkit covering CSV/JSON order import, a status
state machine with audit logging, picking-list / waybill generation,
abnormal-order detection and order statistics reports.
"""
from .anomaly import (
    ALL_CODES,
    Anomaly,
    anomalies_by_order,
    anomaly_counts,
    detect_anomalies,
    detect_for_order,
)
from .io_csv import (
    dump_orders_csv,
    dump_orders_json,
    export_orders_csv,
    export_orders_json,
    load_orders,
    load_orders_csv,
    load_orders_json,
    parse_orders_csv,
    parse_orders_json,
)
from .models import (
    AuditLogEntry,
    Order,
    OrderItem,
    OrderStatus,
    cents_to_yuan,
    yuan_to_cents,
)
from .shipping import (
    PickingList,
    Waybill,
    format_picking_list,
    generate_picking_lists,
    generate_waybills,
    make_waybill,
    shippable_orders,
    sku_quantities,
    summarize_sku,
)
from .state_machine import (
    ALLOWED_TRANSITIONS,
    InvalidTransitionError,
    OrderManager,
    allowed_transitions,
    can_transition,
    transition,
)
from .stats import (
    GroupStats,
    StatsReport,
    find_overdue_unpaid,
    find_overdue_unshipped,
    format_report,
    summarize,
    summarize_by_channel,
    summarize_by_date,
    summarize_by_status,
)

__version__ = "1.0.0"

__all__ = [
    "ALL_CODES",
    "ALLOWED_TRANSITIONS",
    "Anomaly",
    "AuditLogEntry",
    "GroupStats",
    "InvalidTransitionError",
    "Order",
    "OrderItem",
    "OrderManager",
    "OrderStatus",
    "PickingList",
    "StatsReport",
    "Waybill",
    "allowed_transitions",
    "anomalies_by_order",
    "anomaly_counts",
    "can_transition",
    "cents_to_yuan",
    "detect_anomalies",
    "detect_for_order",
    "dump_orders_csv",
    "dump_orders_json",
    "export_orders_csv",
    "export_orders_json",
    "find_overdue_unpaid",
    "find_overdue_unshipped",
    "format_picking_list",
    "format_report",
    "generate_picking_lists",
    "generate_waybills",
    "load_orders",
    "load_orders_csv",
    "load_orders_json",
    "make_waybill",
    "parse_orders_csv",
    "parse_orders_json",
    "shippable_orders",
    "sku_quantities",
    "summarize",
    "summarize_by_channel",
    "summarize_by_date",
    "summarize_by_status",
    "transition",
    "yuan_to_cents",
]
