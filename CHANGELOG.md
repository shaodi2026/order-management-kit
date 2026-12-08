# Changelog

All notable changes to this project are documented here.
The format follows Keep a Changelog, and versions follow Semantic Versioning.

## [1.0.0] - 2026-12-09

### Added

- Order import/export for CSV and JSON with strict per-row error
  reporting (`io_csv`), including yuan-to-cents conversion.
- Order status state machine: 待付款 → 待发货 → 已发货 → 已完成，
  with a refund branch （退款中 → 已退款） and unpaid cancellation.
  Illegal transitions raise `InvalidTransitionError` and leave the
  order unchanged; every accepted transition writes an audit entry.
- `OrderManager` in-memory store with convenience transition methods.
- Shipping list generation grouped by warehouse and carrier, with
  per-SKU pick summaries and per-order waybill data.
- Anomaly detection: overdue unpaid, missing/incomplete address,
  negative/zero/mismatched amounts, and duplicate order ids.
- Statistics reports grouped by status, date and channel, with
  refund rate, average order value, and overdue-unshipped /
  overdue-unpaid warnings.
- Multi-file `unittest` suite, including a randomized cross-check
  against an independent brute-force reference implementation.
- Runnable end-to-end demo in `examples/demo.py`.
