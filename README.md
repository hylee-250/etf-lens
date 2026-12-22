# ETF Lens

보유 ETF의 구성종목, 기간별 수익률, 기여도를 한 화면에서 보는 개인 학습용 페이지입니다. 지금은 **4단계(원인 요약)** 까지 구현했습니다.

지원 ETF: XLK, QQQM, TIGER 미국S&P500(`360750`). 티커를 추가하려면 `app/holdings.py`의 `ETF_REGISTRY`에 항목을 넣고, 새 운용사라면 로더 함수를 추가합니다.

## 실행

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # ANTHROPIC_API_KEY, MODEL_ID 입력 (원인 요약에만 필요)
uvicorn app.main:app --reload --host 127.0.0.1 --port 8765
```

브라우저에서 `http://127.0.0.1:8765`를 엽니다.

## 4단계 확인

1. `.env`에 `ANTHROPIC_API_KEY`와 `MODEL_ID`(`claude-haiku-5-5`)를 넣고 서버를 켭니다.
2. ETF와 기간을 고르고 **원인 요약**을 누릅니다. 10초 안에 한 줄 요약, 상위·하위 3개 종목의 원인, 근거 헤드라인이 나와야 합니다.
3. 다시 누르면 `data/cache/summaries/`의 저장된 결과를 씁니다.

Claude에는 수익률·기여도 숫자와 Yahoo Finance와 Google 뉴스 RSS에서 실제로 받은 헤드라인만 보냅니다. 목록에 없는 헤드라인을 근거로 든 응답은 "확인된 뉴스 없음"으로 바꿉니다. Yahoo는 최근 뉴스만 주고, Google 뉴스는 기간을 지정해 종목당 최대 8건을 씁니다. 45일이 넘는 기간은 3~4구간으로 나눠 검색합니다. 짧은 시간에 많이 요청하면 Google이 잠시 막습니다(HTTP 429). Google 뉴스 RSS는 공식 API가 아니라 형식이 바뀌거나 막힐 수 있으며, 그때는 Yahoo 뉴스만으로 요약합니다.

## 3단계 확인

1. ETF와 기간을 고르면 요약 카드(ETF 실제 수익률, 기여도 합계, 설명 안 되는 차이, 데이터 기준일)가 나옵니다.
2. 기여도 상위·하위 5개 막대와, 기여도 순으로 정렬된 표를 확인합니다. 열 제목을 누르면 정렬이 바뀝니다.
3. **비교 모드**를 켜고 XLK와 QQQM을 고릅니다. "수익률 차이를 만든 종목" 표와 양쪽의 상위·하위 종목, `XLK에만`/`QQQM에만` 표시를 확인합니다.

## 계산 방식

- 종목 수익률: 수정종가 기준 `기간 말 종가 / 기간 시작 종가 - 1`. 1D는 직전 거래일 대비입니다.
- 종목 기여도(%p): `기간 시작 비중 × 종목 수익률`. 시작 비중은 `현재 비중 / (1 + 종목 수익률)`을 구한 뒤, 가격이 있는 종목의 현재 비중 합계에 맞춰 조정한 **추정값**입니다. 리밸런싱과 종목 교체는 반영하지 않습니다.
- 설명 안 되는 차이: `ETF 실제 수익률 - 기여도 합계`. 보수, 현금, 리밸런싱, 비중 근사, 환율 등이 섞여 있습니다.
- TIGER 미국S&P500은 원화 ETF입니다. ETF 수익률은 종목 가격 기준일까지의 원화 가격으로 계산하므로 차이에 환율과 한·미 거래 시차가 포함됩니다.

## 1단계에서 확인한 내용

보유종목은 하루 한 번만 받아 `data/cache/holdings/`에 둡니다. 비중 합계는 100% 근처입니다. 섹터는 운용사가 파일에 넣어 준 경우에만 표시합니다.

이 작업 환경에서는 미래에셋 TIGER 사이트가 HTTP 403을 반환했습니다. 그래서 TIGER 보유종목은 `data/holdings/360750.xlsx` 수동 파일로 확인했습니다. 한국에서 운용사 페이지가 열리면 로더가 구성종목을 먼저 받습니다. 종목 가격은 Yahoo Finance에서 받습니다.

## 수동 파일

자동 다운로드가 막히면 아래 경로에 엑셀을 넣습니다.

```text
data/holdings/XLK.xlsx
data/holdings/QQQM.xlsx
data/holdings/360750.xlsx
```

첫 행은 열 이름이어야 합니다. 필요한 열은 `ticker`, `name`, `weight`이고, `sector`와 `as_of`는 선택입니다. `weight`는 7.7처럼 퍼센트이거나 0.077처럼 비율이어도 됩니다.

## API

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| GET | `/api/etfs` | 지원 ETF 목록 |
| GET | `/api/holdings/{ticker}` | 보유종목과 비중 |
| GET | `/api/performance/{ticker}?period=1M` | 종목별 수익률·기여도, 요약 카드 값 |
| GET | `/api/compare?a=XLK&b=QQQM&period=1M` | 두 ETF 비교 |
| POST | `/api/summary` `{"ticker": "XLK", "period": "1M"}` | 원인 요약 |

오류는 `{"error": "메시지"}` 형식입니다. 가격 요청이 실패해도 보유종목 표는 반환하고, 수익률은 비워 둡니다.
