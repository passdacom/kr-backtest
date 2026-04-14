# KR Backtest — 개발 일지

> 이 파일은 개발 세션마다 자동으로 업데이트됩니다.
> GitHub: [passdacom/kr-backtest](https://github.com/passdacom/kr-backtest)

---

## 현재 시스템 구조

```
kr-backtest/                          포트: 19471
├── __main__.py                       엔트리포인트: DB초기화 → 수익률 업데이터(1h) → HTTP서버
├── backend/
│   ├── server.py                     ThreadingHTTPServer, REST API 핸들러
│   ├── db.py                         SQLite(WAL), 스키마/쿼리/분석함수
│   ├── performance.py                수익률 역산 (3/5/10/20/60일 forward return + MDD)
│   ├── signals.py                    신호 계산 로직 (korea-stock-trading에서 이식)
│   ├── collector.py                  (미사용 — 데이터는 hook으로만 수신)
│   ├── scanner.py                    (미사용 — 스캔은 korea-stock-trading이 담당)
│   └── backtest.db                   SQLite DB (gitignore)
├── index.html                        단일 페이지 앱 (5개 탭 + 가이드)
└── src/
    ├── app.js                        프론트엔드 전체 로직
    └── styles.css                    다크/라이트 테마 CSS

korea-stock-trading/                  포트: 19472
└── backend/
    └── backtest_hook.py              ← 스캔 시 kr-backtest DB에 데이터 저장
```

### 데이터 흐름
```
[사용자] KR Stock Scanner에서 '투자 종목 검색' 클릭
    ↓
[korea-stock-trading] 스캔 실행 (KIS API 호출)
    ↓
[backtest_hook.py] 결과를 kr-backtest/backend/backtest.db에 저장
    ├── price_history: 스캔된 모든 종목의 OHLCV
    ├── signal_events: 신호 발생 종목만 기록
    └── scan_runs: 스캔 실행 메타데이터
    ↓
[kr-backtest] 매 1시간 수익률 역산 (update_all_returns)
    └── signal_returns: 3/5/10/20/60일 수익률, MDD 계산
```

---

## DB 스키마

### signal_events
| 컬럼 | 타입 | 설명 |
|------|------|------|
| id | INTEGER PK | |
| scan_date | TEXT | YYYY-MM-DD |
| symbol | TEXT | 종목코드 |
| name | TEXT | 종목명 |
| market | TEXT | KOSPI / KOSDAQ |
| signals_json | TEXT | JSON 배열 (신호명 목록) |
| price_close | REAL | 스캔일 종가 |
| volume | INTEGER | 거래량 |
| trade_value_eok | REAL | 거래대금(억원) |
| rsi14 | REAL | RSI(14) |
| trend_score | REAL | 추세점수 |
| momentum_score | REAL | 단기모멘텀 점수 |
| quality_score | REAL | 퀄리티점수 |

### signal_returns
| 컬럼 | 타입 | 설명 |
|------|------|------|
| signal_event_id | INTEGER FK | |
| return_3d | REAL | 3거래일 후 수익률(%) |
| return_5d | REAL | 5거래일 후 수익률(%) |
| return_10d | REAL | 10거래일 후 수익률(%) |
| return_20d | REAL | 20거래일 후 수익률(%) |
| return_60d | REAL | 60거래일 후 수익률(%) |
| max_gain_3d | REAL | 3일 내 최대 상승폭 |
| max_loss_3d | REAL | 3일 내 최대 하락폭 (MDD) |
| max_gain_5d / max_loss_5d | REAL | 5일 |
| max_gain_20d / max_loss_20d | REAL | 20일 |
| max_gain_60d / max_loss_60d | REAL | 60일 |

### price_history
| 컬럼 | 설명 |
|------|------|
| symbol, date (PK) | 종목×날짜 고유 |
| open/high/low/close | OHLC |
| volume | 거래량 |

### scan_runs
| 컬럼 | 설명 |
|------|------|
| scan_date | 스캔 날짜 |
| market | KOSPI/KOSDAQ |
| total_scanned | 스캔 종목 수 |
| signals_found | 신호 발생 수 |
| duration_seconds | 소요 시간 |
| status | completed / error |

---

## API 엔드포인트 (port 19471)

| Method | Path | 설명 |
|--------|------|------|
| GET | `/api/scan/status` | 마지막 스캔 요약, 전체 통계 |
| GET | `/api/scan-runs` | 스캔 이력 목록 |
| GET | `/api/signal-events` | 이벤트 목록 (date_from/to, signals, symbol, limit) |
| GET | `/api/signal-returns` | 수익률 데이터 (signal, period) |
| GET | `/api/analysis/signal-stats` | 신호별 통계 (period: all/3m/6m) |
| GET | `/api/analysis/signal-scorecard` | 신호 상세 스코어카드 (signal, period) |
| GET | `/api/analysis/price-path` | 신호 발생 전후 평균 가격 경로 (signal, period) |
| GET | `/api/analysis/similar-now` | 유사 패턴 검색 (date) |
| GET | `/api/stock-history` | 종목별 신호 이력 (symbol) |
| GET | `/api/price-history` | 종목 OHLCV 이력 (symbol, date_from, date_to) |

---

## 탭 구성

| 탭 | 설명 |
|----|------|
| 스캔현황 | 마지막 스캔 시각, 추적 종목 수, 총 이벤트 수, 스캔 이력 테이블 |
| 신호분석 | 신호별 3/5/10/20/60일 수익률·승률 / 신호 클릭 → 스코어카드 + 가격흐름차트 |
| 이벤트목록 | 날짜·신호·종목 필터, 종목명 클릭 → 종목 이력 모달 |
| 현재패턴 | 날짜 선택 → 해당일 신호 종목 카드, 유사패턴 보기, 종목 이력 보기 |
| 활용가이드 | 지표 해설, 손익비 개념, 데이터 수집 루틴, 좋은 신호 기준 |

---

## 개발 이력

### 2026-04-12

**프로젝트 설계 및 초기 구축**

- `korea-stock-trading` 앱 분석 (Python 순수 stdlib, SQLite 캐시, KIS Open API)
- 설계 결정: kr-backtest는 KIS API 직접 호출 없이 hook 방식으로 데이터 수신
- `kr-backtest` 프로젝트 신규 생성 (port 19471)
- `backtest_hook.py` 작성 — korea-stock-trading 스캔 결과를 DB에 저장하는 hook
  - `save_to_backtest(enriched, daily_series)`: OHLCV + 신호이벤트 저장
  - `save_scan_run(market, total_scanned, signals_found, duration_ms)`: 스캔 실행 로그
  - tradeValue 단위 변환: 백만원 → 억원 (÷100)
- `korea-stock-trading/backend/server.py` 수정:
  - `_analyze_scan_item()` 내부에 `save_to_backtest()` 호출 삽입
  - `scan_stocks()` 완료 후 `save_scan_run()` 호출 삽입
- systemd 서비스 등록:
  - `/etc/systemd/system/korea-stock-trading.service` (port 19472)
  - `/etc/systemd/system/kr-backtest.service` (port 19471)

**버그 수정**

- **포트 충돌**: 이전 세션 수동 실행 프로세스가 포트 점유 → `lsof -ti:19471 | xargs kill -9` 후 재시작
- **포트 변경**: 19473 → 19471 (기존 프로세스와 충돌 방지)
  - `ExecStartPre=/bin/bash -c 'fuser -k 19471/tcp || true'` 추가
  - `ThreadingHTTPServer.allow_reuse_address = True` 설정

---

### 2026-04-13

**설정 탭 제거 + API 구조 단순화**

- 배경: kr-backtest는 KIS API 직접 호출 없이 hook으로만 데이터 수신 → 설정 탭 불필요
- `index.html`: 설정 탭 제거, 5탭 → 4탭 (스캔현황·신호분석·이벤트목록·현재패턴)
- `backend/server.py`: `/api/settings`, `/api/scan/trigger` 제거
- `src/app.js`: `API_BASE` `'http://localhost:19473'` → `''` (상대 URL로 변경)
  - **원인**: 브라우저가 `localhost`를 서버가 아닌 클라이언트 PC로 해석
- `__main__.py`: 불필요한 스케줄러 import 제거

**이벤트 목록 필드명 불일치 수정**

- `renderEventsTable` 함수의 API 응답 필드명 일치:
  - `ev.event_date` → `ev.scan_date`
  - `ev.stock_name` → `ev.name`
  - `ev.stock_code` → `ev.symbol`
  - `ev.close` → `ev.price_close`
  - `ev.rsi` → `ev.rsi14`
  - `ev.momentum` → `ev.momentum_score`
  - `ev.ret_5d/20d/60d` → `ev.return_5d/20d/60d`
- `renderPatternCards` 함수 동일 필드명 수정

---

### 2026-04-14 (세션 1)

**GitHub 저장소 연결**
- `passdacom/kr-backtest` 저장소 생성 및 초기 커밋 push
- `.gitignore`: `backtest.db`, `__pycache__/`, `log/`, `.claude/` 제외

**Feature 1 — 신호 신뢰도 스코어카드**

- `db.py`: `get_signal_scorecard(signal_name, period)` 함수 추가
  - 5/20/60일 평균수익·승률·MDD·손익비 계산
  - 20일 수익률 분포 버킷(히스토그램용) 계산
  - 최근 발생 이력 10건 반환
- `server.py`: `/api/analysis/signal-scorecard` 엔드포인트 추가
- `src/app.js`:
  - 신호분석 테이블 행 클릭 → `loadScorecard()` 호출
  - `renderScorecard()`: 5박스 레이아웃(3·5·10·20·60일)
  - 데이터 30건 미만 경고 표시
  - 손익비(Risk/Reward) 자동 계산 및 색상 표시
- `src/styles.css`: `.scorecard-panel`, `.sc-stat-box`, `.sc-metrics` 스타일 추가

**Feature 2 — 종목별 신호 이력**

- `db.py`: `get_stock_signal_history(symbol)` 함수 추가
  - 해당 종목의 전체 신호 이력 + 수익률 반환
  - 종목별 20일 평균수익·승률 요약
- `server.py`: `/api/stock-history` 엔드포인트 추가
- `src/app.js`: 이벤트 목록·현재패턴 탭에서 종목명 클릭 → `loadStockHistory()` 모달

**Feature 3 — 활용 가이드 탭**

- `index.html`: '활용가이드' 탭 추가 (5번째 탭)
- 내용: 각 탭 기능 설명, 지표 해설, 손익비 개념, 데이터 수집 루틴, 좋은 신호 기준

**DB 개선**

- `signal_returns`에 `max_gain_5d/60d`, `max_loss_5d/60d` 컬럼 추가
- `_migrate()` 함수: 기존 DB 자동 마이그레이션 (init_db 시 실행)
- `performance.py`: 5일/60일 MDD 계산 추가

**`get_signal_stats` 개선**

- `period` 파라미터 지원 (all/3m/6m)
- `win_rate_5d/20d/60d` 서버에서 계산 후 반환
- `evaluated_count` 기반 10건 미만 ⚠ 표시

---

### 2026-04-14 (세션 2)

**3일·10일 수익률 컬럼 추가**

- `db.py`: `_migrate()` — `return_3d`, `max_gain_3d`, `max_loss_3d` 컬럼 추가
- `performance.py`: 3거래일 forward return + MDD 계산 추가
- `get_signal_stats()`: `avg_return_3d/10d`, `win_rate_3d/10d` 포함
- `index.html`: 신호분석 테이블 헤더에 '3일 수익률', '3일 승률', '10일 수익률', '10일 승률' 추가
- `src/app.js`: `renderSignalStatsTable` 3일/10일 컬럼 렌더링
- 스코어카드: 3일/10일 박스 추가 → 총 5개 기간(3·5·10·20·60일)

**신호 발생 전후 가격 흐름 차트 (Price Path)**

- `db.py`: `get_signal_price_path(signal_name, period)` 함수 추가
  - 체크포인트: -20, -10, -5, -3, 0, +3, +5, +10, +20, +60 거래일
  - 각 발생 사례를 신호일 기준 0%로 정규화 후 평균·중앙값·25%/75% 분위 계산
  - 최대 200개 사례 처리
- `server.py`: `/api/analysis/price-path` 엔드포인트 추가
- `src/app.js`: `renderPricePath()` — Chart.js 라인차트
  - 파란 실선: 평균 수익률
  - 반투명 밴드: 25%~75% 분위 (신뢰 구간)
  - 신호 발생일(0일)을 황색 점으로 강조
  - 0% 기준선(점선) 자동 표시
  - 스코어카드 하단에 자동 표시

**종목 이력 모달 — 개별 이벤트 가격 차트**

- `server.py`: `/api/price-history` 엔드포인트 추가 (symbol, date_from, date_to)
- 종목 이력 테이블 각 행에 📈 버튼 추가
- `renderModalPriceChart()`: 신호 발생 전 20일 ~ 후 60일 가격 흐름
  - 신호 발생일 이전: 회색
  - 이후: 주가 방향에 따라 초록/빨강
  - 신호 발생일: 황색 점 강조

**이벤트 목록 3일/10일 컬럼 추가**

- 이벤트 목록 테이블에도 `return_3d`, `return_10d` 컬럼 추가

---

## 알려진 한계 및 향후 과제

### 데이터 관련
- **수익률 null**: 신호 발생 후 해당 거래일수가 지나야 계산됨 (3일→3거래일, 60일→약 3개월)
- **통계 신뢰도**: 신호별 30건 이상 누적 필요 (현재 스캔 초기 단계)
- **생존자 편향**: 신호 발생 종목만 저장 → 미발생 종목과 비교 불가

### 미구현 기능 (우선순위 순)
1. **시장 상황 필터**: 코스피 지수 기반 상승장/하락장/횡보장 분류 후 신호 성과 비교
2. **포트폴리오 시뮬레이션**: 신호 발생 시마다 가상 투자 시뮬레이션 (총 수익률 추적)
3. **종목 티어 분류**: 대형주/중형주/소형주별 신호 유효성 차이 분석
4. **알림**: 특정 신호 조합 발생 시 이메일/슬랙 알림

### 운영 주의사항
- 포트 `19471` (kr-backtest), `19472` (korea-stock-trading) 고정
- `ExecStartPre`로 서비스 시작 전 포트 강제 해제 설정됨
- 수익률 역산은 백그라운드 스레드가 1시간마다 자동 실행
- 데이터 수집: 장 마감(15:30) 이후 KR Stock Scanner 스캔 → 자동 저장
