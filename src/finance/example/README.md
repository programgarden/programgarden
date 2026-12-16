# LS OpenAPI 요청별 예제

`programgarden-finance==4.0.0`과 `python-dotenv`를 설치한 뒤 원하는 파일을 선택하세요. `run_`은 주로 TR 요청, `real_`은 실시간 구독 예제입니다. 아래 표에서 TR 코드로 검색할 수 있습니다.

- 각 파일의 로그인 설정과 모의투자 지원 여부를 먼저 확인하세요. 키와 비밀키는 로컬 환경변수 또는 공개하지 않는 `.env`에만 넣으세요. 로그에 계좌 정보가 포함될 수 있으니 공유 전 확인하세요.
- 파일을 실행하면 실제 증권사 API에 연결될 수 있습니다. 종목, 날짜, 가격, 수량은 과거 예시이며 현재 시세와 다를 수 있습니다.
- **주문 주의** 표시가 있는 파일은 실제 주문·정정·취소가 가능하므로 직접 실행을 기본 차단합니다. 계좌와 요청 내용을 확인하고 의도한 경우에만 해당 프로세스에 `ALLOW_EXAMPLE_ORDERS=1`을 설정하세요. 함수를 직접 불러서 호출할 때는 이 실행 차단이 적용되지 않습니다.
- 네트워크를 사용하지 않는 [NXT 주문 형식 미리보기](korea_stock/run_CSPAT00601_nxt.py)로 시작할 수 있습니다.

## 국내주식 (93)

| 파일 | 구분 |
|---|---|
| [real_DVI.py](korea_stock/real_DVI.py) | 실시간 |
| [real_H1_.py](korea_stock/real_H1_.py) | 실시간 |
| [real_HA_.py](korea_stock/real_HA_.py) | 실시간 |
| [real_IJ_.py](korea_stock/real_IJ_.py) | 실시간 |
| [real_K3_.py](korea_stock/real_K3_.py) | 실시간 |
| [real_NH1.py](korea_stock/real_NH1.py) | 실시간 |
| [real_NS3.py](korea_stock/real_NS3.py) | 실시간 |
| [real_NVI.py](korea_stock/real_NVI.py) | 실시간 |
| [real_S3_.py](korea_stock/real_S3_.py) | 실시간 |
| [real_SC0.py](korea_stock/real_SC0.py) | 실시간 |
| [real_SC1.py](korea_stock/real_SC1.py) | 실시간 |
| [real_SC2.py](korea_stock/real_SC2.py) | 실시간 |
| [real_SC3.py](korea_stock/real_SC3.py) | 실시간 |
| [real_SC4.py](korea_stock/real_SC4.py) | 실시간 |
| [real_SC_all.py](korea_stock/real_SC_all.py) | 실시간 · **주문 주의** |
| [run_account_tracker.py](korea_stock/run_account_tracker.py) | 요청 및 활용 |
| [run_account_tracker_test.py](korea_stock/run_account_tracker_test.py) | 요청 및 활용 |
| [run_CDPCQ04700.py](korea_stock/run_CDPCQ04700.py) | 요청 및 활용 |
| [run_CSPAQ00600.py](korea_stock/run_CSPAQ00600.py) | 요청 및 활용 |
| [run_CSPAQ12200.py](korea_stock/run_CSPAQ12200.py) | 요청 및 활용 |
| [run_CSPAQ12300.py](korea_stock/run_CSPAQ12300.py) | 요청 및 활용 |
| [run_CSPAQ13700.py](korea_stock/run_CSPAQ13700.py) | 요청 및 활용 |
| [run_CSPAQ22200.py](korea_stock/run_CSPAQ22200.py) | 요청 및 활용 |
| [run_CSPAT00601.py](korea_stock/run_CSPAT00601.py) | 요청 및 활용 · **주문 주의** |
| [run_CSPAT00601_nxt.py](korea_stock/run_CSPAT00601_nxt.py) | 요청 및 활용 |
| [run_CSPAT00601_with_SC1.py](korea_stock/run_CSPAT00601_with_SC1.py) | 요청 및 활용 · **주문 주의** |
| [run_CSPAT00701.py](korea_stock/run_CSPAT00701.py) | 요청 및 활용 · **주문 주의** |
| [run_CSPAT00801.py](korea_stock/run_CSPAT00801.py) | 요청 및 활용 · **주문 주의** |
| [run_CSPBQ00200.py](korea_stock/run_CSPBQ00200.py) | 요청 및 활용 |
| [run_FOCCQ33600.py](korea_stock/run_FOCCQ33600.py) | 요청 및 활용 |
| [run_order_tracker_test.py](korea_stock/run_order_tracker_test.py) | 요청 및 활용 · **주문 주의** |
| [run_sc1_test.py](korea_stock/run_sc1_test.py) | 요청 및 활용 · **주문 주의** |
| [run_t0424.py](korea_stock/run_t0424.py) | 요청 및 활용 |
| [run_t0425.py](korea_stock/run_t0425.py) | 요청 및 활용 |
| [run_t1101.py](korea_stock/run_t1101.py) | 요청 및 활용 |
| [run_t1102.py](korea_stock/run_t1102.py) | 요청 및 활용 |
| [run_t1104.py](korea_stock/run_t1104.py) | 요청 및 활용 |
| [run_t1105.py](korea_stock/run_t1105.py) | 요청 및 활용 |
| [run_t1109.py](korea_stock/run_t1109.py) | 요청 및 활용 |
| [run_t1301.py](korea_stock/run_t1301.py) | 요청 및 활용 |
| [run_t1302.py](korea_stock/run_t1302.py) | 요청 및 활용 |
| [run_t1305.py](korea_stock/run_t1305.py) | 요청 및 활용 |
| [run_t1308.py](korea_stock/run_t1308.py) | 요청 및 활용 |
| [run_t1310.py](korea_stock/run_t1310.py) | 요청 및 활용 |
| [run_t1403.py](korea_stock/run_t1403.py) | 요청 및 활용 |
| [run_t1404.py](korea_stock/run_t1404.py) | 요청 및 활용 |
| [run_t1405.py](korea_stock/run_t1405.py) | 요청 및 활용 |
| [run_t1410.py](korea_stock/run_t1410.py) | 요청 및 활용 |
| [run_t1422.py](korea_stock/run_t1422.py) | 요청 및 활용 |
| [run_t1427.py](korea_stock/run_t1427.py) | 요청 및 활용 |
| [run_t1441.py](korea_stock/run_t1441.py) | 요청 및 활용 |
| [run_t1442.py](korea_stock/run_t1442.py) | 요청 및 활용 |
| [run_t1444.py](korea_stock/run_t1444.py) | 요청 및 활용 |
| [run_t1449.py](korea_stock/run_t1449.py) | 요청 및 활용 |
| [run_t1452.py](korea_stock/run_t1452.py) | 요청 및 활용 |
| [run_t1463.py](korea_stock/run_t1463.py) | 요청 및 활용 |
| [run_t1466.py](korea_stock/run_t1466.py) | 요청 및 활용 |
| [run_t1471.py](korea_stock/run_t1471.py) | 요청 및 활용 |
| [run_t1475.py](korea_stock/run_t1475.py) | 요청 및 활용 |
| [run_t1481.py](korea_stock/run_t1481.py) | 요청 및 활용 |
| [run_t1482.py](korea_stock/run_t1482.py) | 요청 및 활용 |
| [run_t1486.py](korea_stock/run_t1486.py) | 요청 및 활용 |
| [run_t1488.py](korea_stock/run_t1488.py) | 요청 및 활용 |
| [run_t1531.py](korea_stock/run_t1531.py) | 요청 및 활용 |
| [run_t1532.py](korea_stock/run_t1532.py) | 요청 및 활용 |
| [run_t1537.py](korea_stock/run_t1537.py) | 요청 및 활용 |
| [run_t1601.py](korea_stock/run_t1601.py) | 요청 및 활용 |
| [run_t1602.py](korea_stock/run_t1602.py) | 요청 및 활용 |
| [run_t1603.py](korea_stock/run_t1603.py) | 요청 및 활용 |
| [run_t1617.py](korea_stock/run_t1617.py) | 요청 및 활용 |
| [run_t1621.py](korea_stock/run_t1621.py) | 요청 및 활용 |
| [run_t1631.py](korea_stock/run_t1631.py) | 요청 및 활용 |
| [run_t1632.py](korea_stock/run_t1632.py) | 요청 및 활용 |
| [run_t1633.py](korea_stock/run_t1633.py) | 요청 및 활용 |
| [run_t1636.py](korea_stock/run_t1636.py) | 요청 및 활용 |
| [run_t1637.py](korea_stock/run_t1637.py) | 요청 및 활용 |
| [run_t1638.py](korea_stock/run_t1638.py) | 요청 및 활용 |
| [run_t1662.py](korea_stock/run_t1662.py) | 요청 및 활용 |
| [run_t1664.py](korea_stock/run_t1664.py) | 요청 및 활용 |
| [run_t1665.py](korea_stock/run_t1665.py) | 요청 및 활용 |
| [run_t1702.py](korea_stock/run_t1702.py) | 요청 및 활용 |
| [run_t1901.py](korea_stock/run_t1901.py) | 요청 및 활용 |
| [run_t1903.py](korea_stock/run_t1903.py) | 요청 및 활용 |
| [run_t1904.py](korea_stock/run_t1904.py) | 요청 및 활용 |
| [run_t1927.py](korea_stock/run_t1927.py) | 요청 및 활용 |
| [run_t1941.py](korea_stock/run_t1941.py) | 요청 및 활용 |
| [run_t8407.py](korea_stock/run_t8407.py) | 요청 및 활용 |
| [run_t8450.py](korea_stock/run_t8450.py) | 요청 및 활용 |
| [run_t8451.py](korea_stock/run_t8451.py) | 요청 및 활용 |
| [run_t8452.py](korea_stock/run_t8452.py) | 요청 및 활용 |
| [run_t8453.py](korea_stock/run_t8453.py) | 요청 및 활용 |
| [run_t8454.py](korea_stock/run_t8454.py) | 요청 및 활용 |
| [run_t9945.py](korea_stock/run_t9945.py) | 요청 및 활용 |

## 해외주식 (25)

| 파일 | 구분 |
|---|---|
| [real_AS0.py](overseas_stock/real_AS0.py) | 실시간 |
| [real_AS1.py](overseas_stock/real_AS1.py) | 실시간 |
| [real_AS2.py](overseas_stock/real_AS2.py) | 실시간 |
| [real_AS3.py](overseas_stock/real_AS3.py) | 실시간 |
| [real_AS4.py](overseas_stock/real_AS4.py) | 실시간 |
| [real_GSC.py](overseas_stock/real_GSC.py) | 실시간 |
| [real_GSH.py](overseas_stock/real_GSH.py) | 실시간 |
| [run_account_tracker.py](overseas_stock/run_account_tracker.py) | 요청 및 활용 |
| [run_cosaq00102.py](overseas_stock/run_cosaq00102.py) | 요청 및 활용 |
| [run_COSAT00301.py](overseas_stock/run_COSAT00301.py) | 요청 및 활용 · **주문 주의** |
| [run_COSAT00301_cancel.py](overseas_stock/run_COSAT00301_cancel.py) | 요청 및 활용 · **주문 주의** |
| [run_COSAT00311.py](overseas_stock/run_COSAT00311.py) | 요청 및 활용 · **주문 주의** |
| [run_cosoq00201.py](overseas_stock/run_cosoq00201.py) | 요청 및 활용 |
| [run_cosoq01400.py](overseas_stock/run_cosoq01400.py) | 요청 및 활용 |
| [run_cosoq02701.py](overseas_stock/run_cosoq02701.py) | 요청 및 활용 |
| [run_g3101.py](overseas_stock/run_g3101.py) | 요청 및 활용 |
| [run_g3102.py](overseas_stock/run_g3102.py) | 요청 및 활용 |
| [run_g3103.py](overseas_stock/run_g3103.py) | 요청 및 활용 |
| [run_g3104.py](overseas_stock/run_g3104.py) | 요청 및 활용 |
| [run_g3106.py](overseas_stock/run_g3106.py) | 요청 및 활용 |
| [run_g3112.py](overseas_stock/run_g3112.py) | 요청 및 활용 |
| [run_g3190.py](overseas_stock/run_g3190.py) | 요청 및 활용 |
| [run_g3202.py](overseas_stock/run_g3202.py) | 요청 및 활용 |
| [run_g3203.py](overseas_stock/run_g3203.py) | 요청 및 활용 |
| [run_g3204.py](overseas_stock/run_g3204.py) | 요청 및 활용 |

## 해외선물옵션 (39)

| 파일 | 구분 |
|---|---|
| [check_futures.py](overseas_futureoption/check_futures.py) | 요청 및 활용 |
| [check_symbols.py](overseas_futureoption/check_symbols.py) | 요청 및 활용 |
| [real_OVC.py](overseas_futureoption/real_OVC.py) | 실시간 |
| [real_OVH.py](overseas_futureoption/real_OVH.py) | 실시간 |
| [real_TC1.py](overseas_futureoption/real_TC1.py) | 실시간 |
| [real_TC2.py](overseas_futureoption/real_TC2.py) | 실시간 |
| [real_TC3.py](overseas_futureoption/real_TC3.py) | 실시간 |
| [run_account_tracker.py](overseas_futureoption/run_account_tracker.py) | 요청 및 활용 |
| [run_CIDBQ00800.py](overseas_futureoption/run_CIDBQ00800.py) | 요청 및 활용 |
| [run_CIDBQ01400.py](overseas_futureoption/run_CIDBQ01400.py) | 요청 및 활용 |
| [run_CIDBQ01500.py](overseas_futureoption/run_CIDBQ01500.py) | 요청 및 활용 |
| [run_CIDBQ01800.py](overseas_futureoption/run_CIDBQ01800.py) | 요청 및 활용 |
| [run_CIDBQ02400.py](overseas_futureoption/run_CIDBQ02400.py) | 요청 및 활용 |
| [run_CIDBQ03000.py](overseas_futureoption/run_CIDBQ03000.py) | 요청 및 활용 |
| [run_CIDBQ05300.py](overseas_futureoption/run_CIDBQ05300.py) | 요청 및 활용 |
| [run_CIDBT00100.py](overseas_futureoption/run_CIDBT00100.py) | 요청 및 활용 · **주문 주의** |
| [run_CIDBT00900.py](overseas_futureoption/run_CIDBT00900.py) | 요청 및 활용 · **주문 주의** |
| [run_CIDBT01000.py](overseas_futureoption/run_CIDBT01000.py) | 요청 및 활용 · **주문 주의** |
| [run_o3101.py](overseas_futureoption/run_o3101.py) | 요청 및 활용 |
| [run_o3103.py](overseas_futureoption/run_o3103.py) | 요청 및 활용 |
| [run_o3104.py](overseas_futureoption/run_o3104.py) | 요청 및 활용 |
| [run_o3105.py](overseas_futureoption/run_o3105.py) | 요청 및 활용 |
| [run_o3106.py](overseas_futureoption/run_o3106.py) | 요청 및 활용 |
| [run_o3107.py](overseas_futureoption/run_o3107.py) | 요청 및 활용 |
| [run_o3108.py](overseas_futureoption/run_o3108.py) | 요청 및 활용 |
| [run_o3116.py](overseas_futureoption/run_o3116.py) | 요청 및 활용 |
| [run_o3117.py](overseas_futureoption/run_o3117.py) | 요청 및 활용 |
| [run_o3121.py](overseas_futureoption/run_o3121.py) | 요청 및 활용 |
| [run_o3123.py](overseas_futureoption/run_o3123.py) | 요청 및 활용 |
| [run_o3125.py](overseas_futureoption/run_o3125.py) | 요청 및 활용 |
| [run_o3126.py](overseas_futureoption/run_o3126.py) | 요청 및 활용 |
| [run_o3127.py](overseas_futureoption/run_o3127.py) | 요청 및 활용 |
| [run_o3128.py](overseas_futureoption/run_o3128.py) | 요청 및 활용 |
| [run_o3136.py](overseas_futureoption/run_o3136.py) | 요청 및 활용 |
| [run_o3137.py](overseas_futureoption/run_o3137.py) | 요청 및 활용 |
| [run_o3139.py](overseas_futureoption/run_o3139.py) | 요청 및 활용 |
| [test_hkex_master.py](overseas_futureoption/test_hkex_master.py) | 요청 및 활용 |
| [test_order.py](overseas_futureoption/test_order.py) | 요청 및 활용 · **주문 주의** |
| [test_ovc_hkex.py](overseas_futureoption/test_ovc_hkex.py) | 요청 및 활용 |

## 업종 (5)

| 파일 | 구분 |
|---|---|
| [run_t1511.py](indtp/run_t1511.py) | 요청 및 활용 |
| [run_t1514.py](indtp/run_t1514.py) | 요청 및 활용 |
| [run_t1516.py](indtp/run_t1516.py) | 요청 및 활용 |
| [run_t8408.py](indtp/run_t8408.py) | 요청 및 활용 |
| [run_t8409.py](indtp/run_t8409.py) | 요청 및 활용 |

## 공통 (1)

| 파일 | 구분 |
|---|---|
| [real_JIF.py](common/real_JIF.py) | 실시간 |

## 인증 (1)

| 파일 | 구분 |
|---|---|
| [run_token.py](token/run_token.py) | 요청 및 활용 |
