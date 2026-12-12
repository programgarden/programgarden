# Changelog

## [4.0.0] - 2026-12-12

A major release. It refuses or removes features that 3.0.0 still accepted, and it carries the
order-safety fixes made since 3.0.0.

### Removed

- Dry run is not part of the open-source build. A run whose options ask for it is refused before
  anything runs (`RunOptionRefused`, a `NotImplementedError`), a stored run that asked for it is
  refused by `restore` and `resume_async`, and no order is sent. 3.0.0 accepted the `dry_run` option.
- The semantic-rule exports (`analyze_workflow_semantics`, `normalize_severities`, `ALL_RULES`,
  `RULE_*`, `*_SEMANTIC_SEVERITIES`). In 3.0.0 they were still importable but did nothing.
- The internal placeholder modules that 3.0.0 shipped. They did nothing or refused.
- `WorkflowJob.get_state()` no longer has the `dry_run_sampling` entry, and node error details no
  longer carry the `dry_run` and `deep_validate` flags.

### Changed

- **Breaking.** `context_params={"deep_validate": True}` is refused with `RunOptionRefused`. Deep
  validation runs on the ProgramGarden platform only. In 3.0.0 only `WorkflowExecutor.deep_validate`
  and `ProgramGarden.validate_deep` were refused.
- **Breaking.** Executing a CodeNode always fails with `CODE_NODE_DISABLED` and
  `CodeNode runs on the ProgramGarden platform only.` In 3.0.0 the default run failed with the
  same message but without that code.
- **Breaking.** Real-time market data nodes check the current price at a fixed interval by default
  (1 s for overseas stocks and overseas futures, 3 s for Korean stocks) instead of subscribing to
  every trade. An overseas futures node that feeds the order flow or trade tape node, or that sets
  `include_orderbook`, still receives trades.
- A read node (quotes, bars, open orders, fundamentals, futures orderable quantity)
  that states its own `symbol` or `symbols` and reads no `{{ item }}` runs once instead of once per
  row of the list in front of it. A quote node wired after an open-orders node now reads its own
  symbols, not the pending orders' symbols. `WorkflowJob.read_step_run_once_shape(node_type, config)`
  tells which of these shapes a saved node can take. See the auto-iterate guide.
- After a node fails, the rest of that cycle runs only the protective exits that do
  not depend on the failed node: an order downstream of a `StopLoss`, `ProfitTarget`,
  `TrailingStop`, `DrawdownProtection`, `TimeBasedExit`, `PartialTakeProfit` or `DynamicStopLoss`
  condition, or an overseas futures order that carries `close_side`. Every other node is not run.
  The cycle still ends failed with the first error, and a `PARTIAL_CYCLE_RUN` notification is sent.
  In 3.0.0 any node failure ended the cycle at once.
- A membership test in an expression that can only give one answer (for example a text against
  record rows) fails its node with `ExpressionMembershipError`. The message gives the fix.
- An overseas stock order that LS refuses because the session is closed (code `02611`, no order
  number) is not a failed order in a job that runs again (a `ScheduleNode`, a stay-connected
  real-time node or a persistent task): `order_result.reason` is `market_closed`, the node does not
  fail and no reject notice is sent. In a one-shot run it stays a failed order.
- CodeNode validation now also checks the code's syntax, that it defines `execute`, and the
  declared outputs.
- Broker startup checks require a complete answer: every expected block, row and quantity and,
  for the overseas queries, an echo of the query. Recognized "no records" answers are accepted.
  An answer that cannot be confirmed stops the start.
- Orders that depend on an account read are not sent when that read failed. The order result
  gives the reason.
- Position sizing refuses symbols in different trading currencies sharing one balance, and
  never uses cash held in another currency.
- The overseas futures balance's `orderable_amount` is the USD amount only; other currencies are in
  `by_currency`. It no longer falls back to a sum across currencies.
- Historical data nodes read several pages (`max_pages`, default 10, at most 20).
- A condition plugin that times out or runs out of memory fails its node, and the error details
  carry `CONDITION_PLUGIN_TIMEOUT` or `CONDITION_PLUGIN_MEMORY`. A batch that times out is no
  longer counted as symbols that did not pass.
- `SQLiteNode` binds a list, tuple or dict parameter as JSON text; read it with `json_each(:p)` or
  `json_extract(:p, ...)`. Using such a parameter directly in a comparison, `IN (...)`, `LIKE`,
  `BETWEEN` or arithmetic fails the node with a reason. Before, binding it failed.
- The local SQLite table `workflow_orders` gains three columns: `broker_order_date`, `price_type`
  and `placed_at`. An existing database is migrated in place when a run starts; older rows keep NULL.
- Holdings and order records are more robust.
- Requires `programgarden-core`, `programgarden-finance` and `programgarden-community` 4.0.0.

### Added

- `OverseasFuturesOrderFlowNode` and `OverseasFuturesTradeTapeNode` can be run.
- `WorkflowExecutor.resume_async` starts a stopped workflow again. When its earlier orders
  are still open it can report them (`prior_open_orders="ask"`, the default), keep them, or
  cancel them. Cancelling is available for overseas stocks only.
- A sell order without a quantity takes the held, sellable quantity from an upstream account
  node of the same product. It fails with a reason when there is none. In overseas futures
  this applies only when the order carries `close_side` `sell`.
- `PositionSizingNode` can size a `fixed_amount` stated in another currency, with a given
  rate or, for KRW and USD, the overseas stock account's own rate.
- New validation checks: `FIELD_VALUE_OUT_OF_RANGE`, `PLUGIN_PRODUCT_UNSUPPORTED` and
  `CONDITION_WHOLE_LIST_PER_ITEM` (warning).

### Fixed

- Overseas futures: an order item that came from an account holding row (it carries `close_side`)
  can no longer grow or reverse that holding. An order whose side is not the holding's `close_side`
  is not sent (`reason: close_side_mismatch`). Within one run, closes of the same account, symbol
  and side are capped at the held quantity: a later close is cut to what is left, or not sent
  (`reason: close_already_sent`). A close is not sent either when the account read shows no such
  holding. Both reasons are non-events like `no_signal`, so the node does not fail, and a
  `PROTECTIVE_EXIT_SKIPPED_DIRECTION` notification tells when a close was held back. Orders whose
  item has no `close_side`, and stock orders, are unchanged.
- An order node (new, modify or cancel) with a literal symbol and quantity behind a `ConditionNode`
  that passed no symbol is no longer run inside a `SplitNode` branch, on a real-time re-run, or
  behind a skipped `IfNode`. The main flow already skipped it (`reason: no_signal`,
  `skipped_by: no_upstream_signal`). On a real-time tick, the notices, AI agent calls and orders
  behind the skipped order wait for the tick that orders. A skipped `IfNode` takes neither branch.
- A node that joins branches behind different `IfNode` gates is skipped when every gate closed. It
  runs when at least one incoming edge is live.
- An order node with several order rows is also marked failed when an earlier row was refused by
  the broker. Before, only the last row counted.
- An auto-iterated node whose first item raised no longer loses the later items' outputs, such as
  an order the broker accepted for a later item. The raised item's `error` stays in the merged output.
- A node wired behind `account -> ThrottleNode` is no longer repeated once per held symbol.
- An overseas stock order is no longer confirmed as filled with another day's order that had the
  same LS order number. The confirmation reads the order's own book (the Seoul date, then the New
  York date when it differs) and accepts a row only when symbol, side and ordered quantity are this
  order's and a limit order is not filled worse than its limit. Otherwise the order stays `open`.
- The order-history check of an overseas stock run records verified fills and cancellations in
  bounded passes, newest orders first, at start and in the periodic check, instead of giving up on
  a ledger with many dates or unresolved orders. One order that cannot be resolved no longer stops
  the others.
- A `ConditionNode` whose plugin does not resolve (a mistyped name, or a pinned version that is not
  registered) fails with `CONDITION_PLUGIN_NOT_FOUND` instead of passing every symbol. A blank
  plugin name is refused as `MISSING_PLUGIN`.
- A plugin period (`period`, `period<N>`, `*_period`) below 1 fails the node with `invalid_period`
  instead of giving a signal, also inside auto-iterate and `SplitNode` branches. Validation reports
  `FIELD_VALUE_OUT_OF_RANGE`.
- An overseas stock MOO or MOC buy is refused by the order node with a plain reason and the
  diagnostic `PG_SELL_ONLY_PRICE_TYPE` (LS takes these order types for sells only). Before, the
  order error was a request validation text.

## [3.0.0] - 2026-10-22

First release from the public ProgramGarden repository. Earlier versions remain
available on PyPI.

### Changed

- Deep validation (`WorkflowExecutor.deep_validate`), runtime identity and workflow
  replay run only on the ProgramGarden platform. Calling `deep_validate` in this
  package raises `NotImplementedError`. Structural validation (`validate`) and
  `dry_run` are unchanged.
- CodeNode execution runs only on the ProgramGarden platform. Workflows that contain
  a CodeNode still parse and pass structural validation; executing the node fails
  with `CodeNode runs on the ProgramGarden platform only.`
- Broker startup checks perform the generic checks only (transport, complete
  response, standard success code). Responses outside that path return the generic
  startup error.
- Requires `programgarden-core`, `programgarden-finance` and
  `programgarden-community` 3.0.0.
