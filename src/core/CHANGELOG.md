# Changelog

## [4.0.0] - 2026-12-12

### Removed

- The `code_node` module (`programgarden_core.code_node`).
- Error codes `DEEP_VALIDATION_*`, `SEMANTIC_*`, `DRY_RUN_CREDENTIAL_MISSING` and
  `DRY_RUN_DEPENDENCY_FAILURE`.

### Changed

- **Breaking.** `sync_interval_sec` of the real-time account nodes defaults to 30 (was 60).
- A membership test in an expression that can only give one answer raises `ExpressionMembershipError`
  (an `ExpressionError`, code `EXPRESSION_MEMBERSHIP_ROW_TYPE`) with the expression as written and
  the fix: a text, number or None against record rows (`'AAPL' in nodes.account.positions`), a
  record against plain values, and `x in nodes.<id>`. Compare against one field instead, for
  example `'AAPL' in nodes.account.positions.map('symbol').all()`.
- The historical data nodes no longer list `interval` in their field schema. Saved workflows that
  use it still load.
- `days` in `SessionGateNode` and `TradingHoursFilterNode` also accepts full English and Korean
  weekday names; an unknown weekday is rejected.
- `SymbolFilterNode` accepts any value type in its rows and rejects a row without a text `symbol`.
- List methods such as `flatten`, `filter` and `first` can be chained on lists inside expressions.
- Version aligned with `programgarden`, `programgarden-finance` and
  `programgarden-community` 4.0.0.

### Added

- `OverseasFuturesOrderFlowNode` and `OverseasFuturesTradeTapeNode`.
- Historical data nodes: `bar_unit`, `bar_size` and `max_pages`.
  `KoreaStockHistoricalDataNode` also gains minute and year bars and `exchgubun` (`K`, `U`, `N`).
- `OverseasFuturesRealMarketDataNode.include_orderbook` (default `False`).
- `PositionSizingNode`: `fixed_amount_currency`, `fixed_amount_fx_rate`,
  `fixed_amount_fx_rate_from` (default `fixed`) and `fixed_amount_fx_rate_source`.
- `SessionGateNode` accepts the `XKRX` exchange calendar.
- Every node accepts optional `change_notes`. They are metadata and are never executed.
- `NodeChangeNote`, `NODE_METADATA_KEYS` and `SymbolCapExceeded` are exported.
- `BaseExecutionListener.on_system_notice`.
- Error codes `FIELD_VALUE_OUT_OF_RANGE`, `PLUGIN_PRODUCT_UNSUPPORTED` and
  `CONDITION_WHOLE_LIST_PER_ITEM`.
- Order diagnostics: `EmptyOrderReason.MARKET_CLOSED` (`market_closed`),
  `EmptyOrderReason.CLOSE_SIDE_MISMATCH` (`close_side_mismatch`) and
  `EmptyOrderReason.CLOSE_ALREADY_SENT` (`close_already_sent`); `MARKET_CLOSED_REJECT_CODES` and
  `is_market_closed_reject(market, rsp_cd)` (overseas stock code `02611`).
- `ExpressionMembershipError` is exported from `programgarden_core.expression`.

### Fixed

- A node list output read with dot syntax (`nodes.<id>.<port>`) can be iterated and measured inside
  expressions: `len(...)`, `sorted(...)`, `list(...)`, `sum(...)`, `max(...)`, `min(...)`,
  `', '.join(...)` and `x in ...` give the list's real answer.
- A list output read with dot syntax inside a row, dict, list or tuple literal
  (`{{ [{"u": nodes.guard.unverified}] }}`) is plain data in the result.

## [3.0.0] - 2026-10-22

First release from the public ProgramGarden repository. Earlier versions remain
available on PyPI.

### Changed

- The CodeNode support module keeps the node declaration and its shipped import
  whitelist. Executing user code runs only on the ProgramGarden platform.
- Version aligned with `programgarden`, `programgarden-finance` and
  `programgarden-community` 3.0.0.
