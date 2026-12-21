# ETF Lens

보유 ETF의 구성종목과 비중을 한 화면에서 보는 개인 학습용 페이지입니다. 지금은 **1단계(보유종목과 비중)** 까지 동작합니다.

지원 ETF: XLK, QQQM, TIGER 미국S&P500(`360750`). 티커를 추가하려면 `app/holdings.py`의 `ETF_REGISTRY`에 항목을 넣고, 새 운용사라면 로더 함수를 추가합니다.

## 실행

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8765
```

브라우저에서 `http://127.0.0.1:8765`를 엽니다.

## 1단계 확인

1. ETF를 XLK, QQQM, TIGER 미국S&P500으로 차례로 바꿉니다.
2. 표에 종목명, 티커, 비중, 섹터가 비중 내림차순으로 나오는지 봅니다.
3. 상단의 비중 합계가 100% 근처(±2%)인지 봅니다.
4. 같은 ETF를 다시 고르면 오늘 받아 둔 캐시를 씁니다. 캐시는 `data/cache/holdings/`에 있습니다.

섹터는 운용사가 파일에 넣어 준 경우에만 표시합니다. XLK 일일 파일의 섹터 칸이 `-`이면 화면에도 `-`로 나옵니다. QQQM 일일 보유종목 응답과 TIGER 구성종목에는 섹터가 없습니다.

이 작업 환경에서는 미래에셋 TIGER 사이트가 HTTP 403을 반환했습니다. 그래서 TIGER 표는 `data/holdings/360750.xlsx` 수동 파일로 확인했습니다. 한국에서 운용사 페이지가 열리면 로더가 구성종목을 먼저 받습니다.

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

오류는 `{"error": "메시지"}` 형식입니다.

## 아직 없는 기능

기간별 수익률, 기여도, 두 ETF 비교, LLM 원인 요약은 다음 단계에서 추가합니다.
