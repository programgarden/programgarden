# Changelog

## [4.0.0] - 2026-12-12

### Removed

- The module `programgarden_finance.ls.replay_transport`. In 3.0.0 it was still importable but did
  nothing. Requests always use the live LS HTTP transport.

### Changed

- **Breaking.** `SetupOptions.rate_limit_seconds` must be greater than 0. In 3.0.0, 0 or a negative
  value switched the limit off without a message. It now also accepts a fractional window (`1.5`).
- `t8451`, `g3202` and `g3203` are paced at 1 call per second by default (was 3), and `t1403` at 1
  (was 2).
- `t8451`, `t1463` and `CSPAQ22200` count their one-second window from the previous call's reply,
  not from its send (`rate_limit_from_reply`). A call still waiting for its reply keeps its slot.
- The response codes `IGW40012` and `IGW40014` are not treated as temporary failures.
- The overseas account trackers treat an HTTP error on the holdings read as a failed read. The
  futures tracker also does so for an answer without the holdings block.
- Account tracker messages about empty holdings, balances and open orders are logged at debug level.
- Version aligned with `programgarden`, `programgarden-core` and
  `programgarden-community` 4.0.0.

### Added

- `SetupOptions.rate_limit_from_reply` (default `False`).
- `SetupOptions.log_failures` (default `True`) turns per-request failure logs off.
- `account_tracker` accepts `tick_subscriptions` (default `True`) for all three products.
- `req_async` of `g3101`, `o3105`, `o3127` and `t8407` accepts an optional `session`.
- `NON_TRANSIENT_RSP_CODES` in `programgarden_finance.ls.token_errors`.

### Fixed

- The rate limiters release the next call only after the full window, and read a monotonic clock,
  so a clock adjustment never holds a slot longer or frees it early.
- The overseas stock account tracker accepts the LS code `00136` (query completed) for its
  pending-order query and reads its rows like those of `00000`.
- A real-time (re)connect refreshes an expired token before it registers again.
- The reconnect wait returns to 1 second only after a connection stayed up 30 seconds. Connections
  that keep dropping wait 1, 2, 4 ... up to 120 seconds.

## [3.0.0] - 2026-10-22

First release from the public ProgramGarden repository. Earlier versions remain
available on PyPI.

### Changed

- Requests always use the live LS HTTP transport; the recorded-response replay
  transport is not part of this package.
- Version aligned with `programgarden`, `programgarden-core` and
  `programgarden-community` 3.0.0.
