# ProgramGarden Community

커뮤니티 전략 플러그인 모음입니다. ConditionNode에 연결하여 다양한 기술적 분석 및 포지션 관리 전략을 적용할 수 있습니다.

## 설치

```bash
pip install programgarden-community

# Poetry 사용 시 (개발 환경)
poetry add programgarden-community
```

요구 사항: Python 3.12+

## 포함 플러그인 (88개)

### Technical (기술적 분석) - 69개

| 플러그인 | 설명 |
|----------|------|
| RSI | RSI 과매수/과매도 조건 |
| MACD | MACD 크로스오버 조건 |
| BollingerBands | 볼린저밴드 이탈/복귀 조건 |
| VolumeSpike | 거래량 급증 감지 |
| MovingAverageCross | 이동평균 골든/데드 크로스 |
| DualMomentum | 듀얼 모멘텀 (절대 + 상대) |
| Stochastic | 스토캐스틱 오실레이터 (%K, %D) |
| ATR | ATR 변동성 측정 |
| PriceChannel | 가격 채널 / 돈치안 채널 |
| ADX | ADX 추세 강도 측정 |
| OBV | OBV 거래량 기반 모멘텀 |
| IchimokuCloud | 일목균형표 (전환선, 기준선, 구름대) |
| VWAP | 거래량 가중 평균 가격 |
| Supertrend | ATR 기반 추세 추종 |
| WilliamsR | 윌리엄스 %R 오실레이터 |
| CCI | 상품채널지수 |
| CMF | 차이킨 자금흐름 |
| TRIX | 3중 지수이동평균 오실레이터 |
| ParabolicSAR | 파라볼릭 SAR 추세/반전 |
| PivotPoint | 피봇포인트 지지/저항 |
| KeltnerChannel | 켈트너 채널 (EMA + ATR) |
| SqueezeMomentum | BB/KC 스퀴즈 모멘텀 |
| ZScore | 통계적 Z-Score 편차 |
| MomentumRank | 모멘텀 순위 상위/하위 선별 |
| RelativeStrength | 벤치마크 대비 상대강도 |
| MeanReversion | 평균회귀 매매 |
| CorrelationAnalysis | 상관관계 분석 |
| RegimeDetection | 시장 레짐 감지 (강세/약세/횡보) |
| MarketInternals | 시장 내부 지표 (등락비, 신고가/신저가) |
| MultiTimeframeConfirmation | 다중 타임프레임 확인 |
| GoldenRatio | 피보나치 되돌림 |
| BreakoutRetest | 돌파 후 리테스트 감지 |
| Doji | 도지 캔들 패턴 |
| Engulfing | 장악형 캔들 패턴 |
| HammerShootingStar | 망치형/유성형 캔들 |
| MorningEveningStar | 샛별/석별 3봉 패턴 |
| ThreeLineStrike | 쓰리라인스트라이크 패턴 |
| ContangoBackwardation | 선물 콘탱고/백워데이션 감지 |
| CalendarSpread | 선물 월물 스프레드 |
| PairTrading | 페어트레이딩 (Z-Score 기반) |
| TimeSeriesMomentum | 시계열 모멘텀 |
| ConnorsRSI | 복합 RSI (클래식+연속+백분위) |
| MFI | 자금흐름지수 (거래량 가중 RSI) |
| CoppockCurve | 코폭 커브 (장기 바닥 감지) |
| ElderRay | 엘더레이 (불/베어 파워) |
| TurtleBreakout | 터틀 돌파 (돈치안 채널 + ATR 손절) |
| VolatilityBreakout | 변동성 돌파 (래리 윌리엄스) |
| SeasonalFilter | 계절성 필터 (할로윈 효과) |
| TacticalAssetAllocation | 전술적 자산배분 (SMA 필터) |
| MagicFormula | 마법공식 (ROC+EY 순위) |
| SupportResistanceLevels | 지지/저항 레벨 감지 (스윙 기반 클러스터링) |
| LevelTouch | 레벨 터치/돌파/역할전환 감지 |
| RSIDivergence | 가격-RSI 괴리 감지 (강세/약세 다이버전스) |
| UltimateOscillator | Larry Williams 3기간(7,14,28) 가중 오실레이터 |
| KDJ | K/D/J 라인 (스토캐스틱 확장, 한중일 인기) |
| Aroon | 아룬 Up/Down 추세 방향+강도 |
| HeikinAshi | 하이킨아시 캔들 노이즈 제거+추세 신호 |
| VortexIndicator | +VI/-VI 크로스 추세 방향 판단 |
| HurstExponent | 허스트 지수 (추세/평균회귀/랜덤워크 분류) |
| FisherTransform | 피셔 변환 (0선 교차로 전환점 감지) |
| CMO | 챈드 모멘텀 오실레이터 (-100~100 과매수/과매도) |
| SchaffTrendCycle | 샤프 트렌드 사이클 (STC, MACD 기반 0~100 전환 신호) |
| QQE | 평활 RSI와 추적 밴드로 추세 전환 감지 |
| PiotroskiFScore | 피오트로스키 F-스코어 (재무 건전성 점수, 7개 항목) |
| GrahamNumber | 그레이엄 넘버 (EPS·BPS 기준 적정가 이하 선별) |
| DCFFairValue | 현금흐름 할인(DCF) 적정가 대비 저평가 선별 (잉여현금흐름 데이터 별도 필요) |
| EVEBITDAScreen | EV/EBITDA 배수 기준 저평가 선별 |
| PriceChange | 기준가(전일 종가/오늘 시가/N봉 전 종가) 대비 ±N% 등락 판정 |
| PriceLevel | 현재가가 정한 가격 이상/이하인지 판정 |

### Position (포지션 관리) - 19개

| 플러그인 | 설명 |
|----------|------|
| StopLoss | 손절 (손실 한도 도달 시 매도; 비율 `stop_percent` 또는 진입가 기준 틱 거리 `stop_ticks`) |
| ProfitTarget | 익절 (수익 목표 도달 시 매도; 비율 `target_percent` 또는 진입가 기준 틱 거리 `target_ticks`) |
| TrailingStop | 트레일링 스탑 (HWM 기반 drawdown 관리) |
| TimeBasedExit | 보유 기간 초과 시 청산 |
| PartialTakeProfit | 다단계 분할 익절 |
| DrawdownProtection | 드로우다운 보호 (최고점 대비 하락 제한) |
| MaxPositionLimit | 포지션 수/비중 제한 |
| VolatilityPositionSizing | 변동성 기반 포지션 사이징 |
| KellyCriterion | 켈리 기준 최적 포지션 크기 |
| RiskParity | 리스크 패리티 (동일 위험 배분) |
| VarCvarMonitor | VaR/CVaR 위험 모니터링 |
| CorrelationGuard | 상관관계 레짐 감시 |
| BetaHedge | 베타 헤지 (시장 중립) |
| DynamicStopLoss | ATR 기반 동적 손절 |
| RollManagement | 선물 롤오버 관리 |
| SharpeRatioMonitor | 연율화 샤프비율 실시간 모니터링 |
| SortinoRatio | 소르티노 비율 (하방 위험 조정 수익률) |
| CalmarRatio | 칼마 비율 (CAGR / 최대낙폭) |
| PortfolioOptimizer | 평균-분산 최적화로 비중 배분 (샤프 최대/변동성 최소) |

### 커뮤니티 노드 (2개)

| 노드 | 카테고리 | 설명 |
|------|----------|------|
| TelegramNode | messaging | Telegram Bot API 메시지 전송 |
| PerformanceReportNode | analysis | 성과/리스크 리포트 (Sharpe, Sortino, drawdown, CAGR, beta) |

## 사용법

```python
from programgarden_community.plugins import register_all_plugins, get_plugin, list_plugins

# 모든 플러그인 등록
register_all_plugins()

# 특정 플러그인 스키마 조회
schema = get_plugin("RSI")

# 카테고리별 플러그인 목록
plugins = list_plugins(category="technical")
```

## 기여하기

새로운 전략 플러그인 PR을 환영합니다. `plugins/` 디렉토리에 새 폴더를 만들고 `*_SCHEMA`와 `*_condition` 함수를 구현하면 됩니다.

## 변경 로그

자세한 변경 사항은 `CHANGELOG.md`를 참고하세요.


## External credentials and validation

TelegramNode requires a `telegram_bot` credential containing `bot_token` and
receiving `chat_id`; the historical native `telegram` alias remains accepted.
Register secrets outside workflow JSON. Node metadata declares the types and
setup instructions for clients and assistants. Keys can be connected after saving
an unlinked draft. Credential selection does not prove provider access or delivery.

Telegram validation never sends a real message. Live delivery requires the
user's valid bot token, receiving chat ID and permissions.

The FMP provider node and credential template have been removed. Use
OverseasStockFundamentalNode for LS security-detail PER/EPS after connecting the
existing broker credential. It does not replace financial-statement history.
See `../../docs/fmp-retirement.md` for the explicit migration boundary.
