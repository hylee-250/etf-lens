# ETF Lens

보유 ETF의 구성종목과 기간별 수익률을 한 화면에서 보는 개인 학습용 페이지입니다. 지금은 **2단계(종목별 등락률)** 까지 동작합니다.

지원 ETF: XLK, QQQM, TIGER 미국S&P500(`360750`). 티커를 추가하려면 `app/holdings.py`의 `ETF_REGISTRY`에 항목을 넣고, 새 운용사라면 로더 함수를 추가합니다.

## 실행

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8765
```

브라우저에서 `http://127.0.0.1:8765`를 엽니다.

## 2단계 확인

1. ETF를 고르고 기간을 1D, 1W, 1M, 3M, YTD, 1Y로 바꿉니다.
2. 표의 수익률이 기간에 따라 다시 계산되는지 봅니다.
3. 상승은 초록, 하락은 빨강인지 봅니다.
4. 가격을 못 가져온 종목은 수익률이 `-`이고, 표는 그대로 보이는지 확인합니다.
5. 같은 ETF를 다시 열면 가격은 `data/cache/prices/`의 오늘 캐시를 씁니다.

수익률은 수정종가 기준입니다. 1D는 최근 거래일 종가와 그 직전 거래일 종가로 계산합니다. 나머지 기간은 기간 시작일 이전의 마지막 종가와 최근 종가로 계산합니다.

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
| GET | `/api/performance/{ticker}?period=1M` | 보유종목과 기간 수익률 |

오류는 `{"error": "메시지"}` 형식입니다. 가격 요청이 실패해도 보유종목 표는 반환하고, 수익률은 비워 둡니다.

## 아직 없는 기능

기여도, 요약 카드, 두 ETF 비교, LLM 원인 요약은 다음 단계에서 추가합니다.
