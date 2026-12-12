# MovingAverageCross 플러그인

## 개요

이동평균선 크로스오버 조건을 평가하는 플러그인입니다.

- **골든크로스**: 단기 MA가 장기 MA를 상향 돌파 → 매수 신호
- **데드크로스**: 단기 MA가 장기 MA를 하향 돌파 → 매도 신호

`ma_type` 으로 이동평균 종류(단순·지수·가중)를 고를 수 있습니다 (스키마 버전은 3.0.0 그대로).
기본값은 `sma` 이며, `ma_type` 을 쓰지 않은 기존 워크플로우의 결과는 이 필드가 생기기 전과 같습니다.

> 버전을 올리지 않은 이유: 레지스트리는 `"MovingAverageCross@3.0.0"`(또는 노드 `plugin_version`)처럼
> 버전을 고정한 이름을 정확히 그 버전으로만 찾습니다. 버전을 올리면 3.0.0 으로 고정된 그래프가
> 플러그인을 찾지 못하게 되므로, 기본 동작이 바뀌지 않는 이 추가는 3.0.0 안에서 합니다.

## 파라미터

| 필드 | 타입 | 기본값 | 설명 |
|------|------|--------|------|
| `short_period` | int | 5 | 단기 이동평균선 기간 |
| `long_period` | int | 20 | 장기 이동평균선 기간 |
| `ma_type` | string | "sma" | 이동평균 종류 (sma/ema/wma) — 단기·장기 선에 같은 종류를 씀 |
| `cross_type` | string | "golden" | 크로스 유형 (golden/dead) |
| `trigger` | string | "state" | state: 조건이 유지되는 동안 매 봉 신호 / edge: 교차가 생긴 봉에서만 신호 |

## 이동평균 종류 (`ma_type`)

| 값 | 이름 | 계산 |
|----|------|------|
| `sma` | 단순 이동평균 (기본값) | 최근 N개 종가의 평균 |
| `ema` | 지수 이동평균 | 첫 값 = 처음 N개 종가의 단순 평균, 이후 `EMA = (종가 − 이전 EMA) × k + 이전 EMA`, `k = 2/(N+1)` |
| `wma` | 가중 이동평균 | 최근 종가에 가중치 N, 그 전 N−1, …, 가장 오래된 종가 1 을 곱해 더한 뒤 `N(N+1)/2` 로 나눔 |

- 세 종류 모두 첫 이동평균 값은 N번째 봉(인덱스 N−1)에 놓입니다. 그래서 `time_series` 의 시작 봉(단기가 더 짧으면 `long_period − 1`), 단기·장기 선 맞춤, 데이터 부족 판정이 종류와 상관없이 같습니다.
- 데이터 부족: 종가가 `long_period + 1` 개보다 적으면 그 종목은 `failed_symbols` 로 가고 `symbol_results` 에 `"error": "insufficient_data"` 가 남습니다 (종류와 무관).
- EMA 시작값을 첫 종가가 아니라 처음 N개 단순 평균으로 잡는 것은 엔진 MACD 플러그인과 같은 규칙입니다. 시작값 영향은 봉이 쌓일수록 빠르게 줄어듭니다.
- 알 수 없는 `ma_type`(예: `"hma"`)은 다른 평균으로 바꿔 계산하지 않고, 모든 종목을 `failed_symbols` 로 보내며 `"error": "invalid_ma_type"` 을 남깁니다. 대소문자와 앞뒤 공백은 무시합니다(`"EMA"` = `"ema"`).
- EMA 예열: EMA 는 시작값의 영향이 봉이 쌓이며 줄어드는 방식이라, 봉이 적으면 다른 도구의 EMA 와 값·판정이 다를 수 있습니다. **긴 기간(`long_period`)의 약 4배 이상 봉**을 넣는 것을 권장합니다 (예: 12/26 이면 100봉 이상).
- `ema`·`wma` 에서는 종가에 유한수가 아닌 값(NaN·무한대)이 하나라도 있으면 그 종목을 `failed_symbols` 로 보내고 `"error": "non_finite_close"` 를 남깁니다 (EMA 는 NaN 하나가 이후 값을 모두 NaN 으로 만들기 때문). 기본 `sma` 경로는 예전 동작 그대로입니다.
- 단기·장기에 서로 다른 종류를 쓰는 기능은 넣지 않았습니다. 오픈소스 도구들의 교차 전략도 두 선에 같은 종류를 쓰는 것이 일반적입니다.

## 사용 예시

### DSL에서 사용

```json
{
  "id": "goldenCross",
  "type": "ConditionNode",
  "category": "condition",
  "plugin": "MovingAverageCross",
  "fields": {
    "short_period": 12,
    "long_period": 26,
    "ma_type": "ema",
    "cross_type": "golden",
    "trigger": "edge"
  }
}
```

### 출력

```json
{
  "passed_symbols": [{"exchange": "NASDAQ", "symbol": "AAPL"}],
  "failed_symbols": [{"exchange": "NASDAQ", "symbol": "MSFT"}],
  "symbol_results": [
    {"symbol": "AAPL", "exchange": "NASDAQ", "short_ma": 185.5, "long_ma": 180.25, "status": "bullish"},
    {"symbol": "MSFT", "exchange": "NASDAQ", "short_ma": 410.1, "long_ma": 415.3, "status": "bearish"}
  ],
  "values": [
    {"symbol": "AAPL", "exchange": "NASDAQ", "time_series": [
      {"date": "20250315", "close": 182.5, "short_ma": 181.2, "long_ma": 180.9, "signal": "buy", "side": "long"}
    ]}
  ],
  "result": true,
  "analysis": {"indicator": "MovingAverageCross", "short_period": 12, "long_period": 26, "cross_type": "golden", "ma_type": "ema"}
}
```

`analysis.ma_type` 은 `sma` 가 아닐 때만 붙습니다 (기본값 출력이 `ma_type` 추가 전과 같도록).

## 동작 방식

1. **실시간 모드**: 현재 단기MA > 장기MA 여부로 조건 평가 (`trigger="edge"` 면 직전 봉에서는 아니었고 이번 봉에서 그렇게 된 종목만)
2. **백테스트 모드**: `values[].time_series` 에 봉마다 두 이동평균과 교차 시점의 `signal`(buy/sell)을 남김

`time_series` 규칙:
- 봉 `i` 의 `short_ma`·`long_ma` 는 둘 다 **그 봉에서 끝나는** 종가로 계산한 값입니다 (`ma_type` 과 무관).
- 두 선이 모두 있는 첫 봉(`max(short_period, long_period) − 1` 번째 종가)부터 줄이 생깁니다. 값이 없는 봉을 0 으로 채우지 않고, 뒤쪽 봉의 값을 읽지 않습니다.
- `signal` 은 직전 봉과 비교한 실제 교차입니다: 직전 `short ≤ long` 이고 이번 `short > long` 이면 `"buy"`, 직전 `short ≥ long` 이고 이번 `short < long` 이면 `"sell"`.
- 종가가 비어 있는(없음·0) 줄은 계산에서 빠지고 `time_series` 에도 나오지 않습니다 (그 뒤 봉의 맞춤이 밀리지 않음).
- 마지막 줄의 두 값은 `symbol_results` 의 `short_ma`·`long_ma` 와 같습니다.

> 2026-12-08 고침: v3.0.0 부터 `time_series` 의 `short_ma` 가 봉 `i` 에서 단기 이동평균 목록의
> `i - (long_period - short_period)` 번째 값을 읽어, 5/20 이면 단기선이 11봉 늦었고, 12/20 처럼
> `long_period < 2×short_period − 1` 이면 미래 봉을 읽고 끝을 0 으로 채워 가짜 `sell` 이 생겼습니다.
> 백테스트가 이 `signal` 을 읽으므로 이평 교차 백테스트 결과가 바뀝니다 (이제 실제 교차 봉에서 사고팝니다).
> `passed_symbols`·`failed_symbols`·`symbol_results`·`result` (실시간 판정)는 최신 봉 값을 바로 쓰므로 바뀌지 않습니다.
