# Changelog

## [4.0.0] - 2026-12-12

### Removed

- An internal clock helper of the plugins package that 3.0.0 shipped. Plugins read the wall clock.

### Added

- New plugin `PriceChange`: passes a symbol when its latest close moved by at least `percent` percent
  from a basis price: the previous daily close (`prev_close`), today's daily open (`today_open`) or
  the close `lookback_bars` bars back (`bars_ago`). `direction` is `up` or `down`, `max_percent` is
  an optional upper bound, and `trigger` is `state` or `edge`. `prev_close` and `today_open` need
  daily bars of Korean or US stocks. On those daily bars a latest bar that is not the exchange's
  today fails the symbol with `stale_bar`. Unusable data fails the symbol with a reason, never a 0.
- New plugin `PriceLevel`: passes a symbol when its latest close is at or above (`above`) or at or
  below (`below`) a fixed `price`, with the same `stale_bar` rule on daily bars of Korean or US
  stocks. The price is compared as given, with no split adjustment.
- The package now holds 88 plugins (69 technical, 19 position).
- `MovingAverageCross.ma_type`: `sma` (default), `ema` or `wma`, used for both lines. An unknown
  value fails every symbol with `invalid_ma_type`; with `ema` or `wma` a non-finite close fails the
  symbol with `non_finite_close`.
- `trigger` (`state` or `edge`, default `state`) on `ATR`, `BollingerBands`, `CCI`, `CMF`, `CMO`,
  `ConnorsRSI`, `FisherTransform`, `KDJ`, `KeltnerChannel`, `MACD`, `MFI`, `MeanReversion`,
  `MovingAverageCross`, `PriceChannel`, `QQE`, `RSI`, `SchaffTrendCycle`, `TurtleBreakout`,
  `UltimateOscillator`, `VWAP`, `VolatilityBreakout`, `WilliamsR` and `ZScore`. `edge` signals
  only on the bar where the condition first becomes true.
- `StopLoss.stop_ticks` and `ProfitTarget.target_ticks`: a distance in ticks from the entry price,
  instead of a percent. A position whose tick size is unknown is skipped with a reason.
- Korean stocks are listed as supported by `BollingerBands`, `CMF`, `DynamicStopLoss`, `MACD`,
  `MFI`, `MaxPositionLimit`, `MovingAverageCross`, `PriceChannel`, `ProfitTarget`, `RSI`,
  `SqueezeMomentum`, `Stochastic`, `StopLoss`, `TimeBasedExit`, `TrailingStop`, `VolumeSpike` and
  `ZScore`; overseas futures by `ConnorsRSI` and `CoppockCurve`.
- `DrawdownProtection` outputs `drawdown_basis` and `drawdown_basis_reason`; `DynamicStopLoss`
  outputs `atr_source`.

### Changed

- With too few bars, `RSI`, `RSIDivergence` and `VolumeSpike` fail the symbol with an
  `insufficient_data` error and `DynamicStopLoss` skips it with a reason. No substitute value is used.
- `TrailingStop` no longer requires `date`.
- `DrawdownProtection` no longer measures a short position from a high.
- `TimeBasedExit.max_hold_days` accepts 0 (every held position is an exit target).
- `TurtleBreakout` accepts `entry_period`, `exit_period` and `atr_period` from 1, and reports
  `invalid_period` for a value that cannot be used.
- Version aligned with `programgarden`, `programgarden-core` and
  `programgarden-finance` 4.0.0.

### Fixed

- `MovingAverageCross`: the per-bar `values[].time_series` reads the short and the long line at the
  same bar. Rows start on the first bar where both lines exist, and `signal` marks the true
  crosses, so backtests that read these markers change. The live decision (`passed_symbols`,
  `failed_symbols`, `symbol_results`, `result`) is unchanged.

## [3.0.0] - 2026-10-22

First release from the public ProgramGarden repository. Earlier versions remain
available on PyPI.

### Changed

- Version aligned with `programgarden`, `programgarden-core` and
  `programgarden-finance` 3.0.0. Plugin behavior is unchanged.
