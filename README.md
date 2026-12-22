# ETF Lens

보유 ETF의 구성종목, 기간별 수익률, 기여도를 한 화면에서 보는 개인 학습용 페이지입니다. 지금은 **4단계(최근 호재·악재)** 까지 구현했습니다.

지원 ETF: XLK, QQQM, TIGER 미국S&P500(`360750`). 티커를 추가하려면 `app/holdings.py`의 `ETF_REGISTRY`에 항목(`sector_name`, `sector_query` 포함)을 넣고, 새 운용사라면 로더 함수를 추가합니다.

## 실행

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # ANTHROPIC_API_KEY, MODEL_ID 입력 (최근 호재·악재에만 필요)
uvicorn app.main:app --reload --host 127.0.0.1 --port 8765
```

브라우저에서 `http://127.0.0.1:8765`를 엽니다.

## 4단계 확인

1. `.env`에 `ANTHROPIC_API_KEY`와 `MODEL_ID`(`claude-haiku-5-5`)를 넣고 서버를 켭니다.
2. ETF와 기간을 고르고 **호재·악재 보기**를 누릅니다. 10초 안에 한 줄 요약, 분야의 호재·악재, 기여도 상위·하위 3개 종목의 호재·악재가 근거 헤드라인·출처·날짜와 함께 나와야 합니다.
3. 같은 날 다시 누르면 `data/cache/summaries/`의 저장된 결과를 씁니다.

원래 작업 문서의 4단계는 "선택한 기간의 등락 원인 요약"이었습니다. 요구가 바뀌어 지금은 **선택한 기간과 관계없이 최근 5일(오늘 포함, 서울 날짜 기준)의 호재·악재**를 보여 줍니다. 기간은 어떤 종목을 고를지(기여도 상위·하위)에만 씁니다. 뉴스가 그 기간의 등락 원인이라는 뜻은 아닙니다.

Claude에는 종목 이름과 Yahoo Finance·Google 뉴스 RSS에서 실제로 받은 헤드라인만 보냅니다. 분야 검색어는 `ETF_REGISTRY`의 `sector_query`, 화면 이름은 `sector_name`입니다. 예측·추천으로 보이는 제목과, 종목 뉴스 중 제목에 그 종목이 없는 것은 미리 뺍니다. Claude는 헤드라인 번호를 답하며, 없는 번호를 단 항목과 고른 제목에 없는 영문 이름이 섞인 항목은 버립니다. 한 제목이 호재와 악재에 함께 쓰이면 악재만 남깁니다. 남은 항목이 없으면 "확인된 뉴스 없음"입니다. 응답 형식이 깨지면 한 번 더 요청합니다. 호재·악재 판단과 한국어 문장은 모델이 만들므로 틀릴 수 있어 원문 헤드라인을 함께 확인해야 합니다. 짧은 시간에 많이 요청하면 Google이 잠시 막습니다(HTTP 429). Google 뉴스 RSS는 공식 API가 아니라 형식이 바뀌거나 막힐 수 있습니다.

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

## TIGER 비중 대체

미래에셋 구성종목을 받지 못하고 수동 파일도 없으면, 같은 S&P 500 지수를 따르는 **SPY의 보유종목**(State Street 일일 파일)을 비중으로 씁니다. ETF 수익률은 TIGER의 원화 가격 그대로입니다. 화면에 대체했다고 표시합니다. 작업 문서(운용사 파일 사용)와 다른 점입니다. 2026-12-21 TIGER 파일과 비교했을 때 503종목 중 502개가 같았고 비중 차이의 합은 1.57%p였습니다.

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
| POST | `/api/summary` `{"ticker": "XLK", "period": "1M"}` | 최근 호재·악재 |

오류는 `{"error": "메시지"}` 형식입니다. 가격 요청이 실패해도 보유종목 표는 반환하고, 수익률은 비워 둡니다.

## 휴대폰에서 보기 (M1: 데이터 파일 만들기)

```bash
python3 scripts/build_static.py
```

`site/data/`에 다음 파일을 만듭니다(git에는 넣지 않습니다).

| 파일 | 내용 |
| --- | --- |
| `meta.json` | 생성 시각(KST), 데이터 기준일, ETF 목록, 기간 목록, 비교 쌍, 실패 목록 |
| `{티커}_{기간}.json` | `/api/performance` 응답과 같은 내용 |
| `compare_{A}_{B}_{기간}.json` | `/api/compare` 응답과 같은 내용 (XLK–QQQM) |

가격과 보유종목은 실패하면 최대 3번 시도합니다. 일부 ETF만 실패하면 `meta.json`의 `failures`에 적고 나머지를 만듭니다. 가격을 한 ETF도 받지 못하면 기존 파일을 그대로 두고 종료 코드 1로 끝납니다.

**확인:** 로컬 서버를 켠 상태에서 `site/data/XLK_1M.json`의 `summary` 값이 `http://127.0.0.1:8765/api/performance/XLK?period=1M`과 같은지 봅니다.

TIGER 수동 파일(`data/holdings/360750.xlsx`)은 git에 없으므로, 다른 컴퓨터에서 미래에셋 다운로드가 막히면 TIGER는 실패 목록에 들어갑니다.

## 휴대폰에서 보기 (M2: 정적 페이지)

```bash
python3 scripts/build_static.py
cd site && python3 -m http.server 8799 --bind 127.0.0.1
```

`http://127.0.0.1:8799`를 열고 브라우저 개발자 도구에서 폭 390px로 봅니다. 서버 API 없이 `site/data/`의 JSON만 읽습니다. 종목은 상위 20개를 먼저 보여 주고 **전체 종목 보기**로 펼칩니다. 다크 모드는 시스템 설정을 따릅니다. 아직 휴대폰에서 접속할 주소는 없으며 M4(GitHub Pages)에서 생깁니다.

## 기사 링크

호재·악재 아래의 헤드라인을 누르면 원문 기사가 새 탭에서 열립니다. Google 뉴스 항목은 Google 뉴스를 거쳐 원문으로 이동합니다.

## 두 ETF 비교 (배포 페이지)

위쪽의 **두 ETF 비교**를 누르면 `compare_XLK_QQQM_{기간}.json`을 읽어 수익률 차이, 차이를 만든 종목, 각 ETF의 상위·하위 종목을 보여 줍니다. 모바일 작업 문서의 화면 구성에는 없던 추가 기능입니다.

## 적립 계산기 (C1: 현재 상태)

PC 화면과 휴대폰 화면의 **적립 계산기** 링크(`calc.html`)에서 TIGER(원), XLK·QQQM(달러) 평가금액을 넣으면 내 돈이 종목·섹터에 몇 %씩 들어가 있는지 보여 줍니다.

- 달러는 원/달러 환율(`KRW=X` 최근 종가, 직접 수정 가능)로 바꿔 합칩니다.
- 종목 합산 노출 = Σ(ETF 비율 × ETF 안의 종목 비중). GOOGL·GOOG처럼 주식 종류가 다른 것은 합칩니다.
- 섹터는 State Street 업종별 ETF 11개의 구성종목(GICS)으로 채우고, S&P 500 밖의 종목은 Yahoo Finance 분류를 씁니다.
- 입력값은 브라우저 `localStorage`에만 저장합니다. 네트워크 요청, URL, 로그에 넣지 않습니다.
- `build_static.py`가 `holdings_{티커}.json`과 `fx.json`을 만듭니다.

이번 달 적립 시뮬레이션(C2), 시나리오 비교(C3)는 아직 없습니다.

## 히트맵

PC 화면과 휴대폰 화면 모두 종목 목록 위의 **히트맵** 버튼으로 바꿔 볼 수 있습니다. 칸 크기는 현재 비중, 색은 선택한 기간의 수익률입니다. 누를 수 없을 만큼 작은 종목은 "그 외 N종목" 한 칸으로 묶고, 그 칸의 수익률은 비중 가중 평균입니다. 코드는 `site/heatmap.js`, `site/heatmap.css` 하나를 두 화면이 함께 씁니다. 작업 문서에 없던 추가 기능입니다.

## 휴대폰에서 보기 (M3: 요약 미리 만들기)

`build_static.py`가 `summary_{티커}_{기간}.json`(최근 5일의 호재·악재)도 만듭니다. `.env`나 환경 변수에 `ANTHROPIC_API_KEY`, `MODEL_ID`가 있어야 합니다. 휴대폰 화면에는 버튼 없이 바로 보이고, 파일이 없으면 "요약 없음"만 표시합니다.

요약할 기간과 ETF는 `build_config.json`에서 바꿉니다. 기본은 ETF 3개 × 1D·1W·1M이라 한 번 실행에 Claude를 9번 호출합니다.

**확인:** 빌드 뒤 `site/data/summary_XLK_1M.json`이 생기고, 휴대폰 화면의 각 호재·악재 아래에 근거 헤드라인이 보이는지 봅니다.

빌드 중 뉴스 요청이 실패하면 5초 뒤 한 번 더 받습니다. 그래도 실패한 항목은 화면의 요약 아래에 표시합니다.

## 휴대폰에서 보기 (M4: 매일 자동 갱신)

`.github/workflows/daily-build.yml`이 매일 한국 시간 07:30에 데이터를 만들고 GitHub Pages에 올립니다.

처음 한 번만 설정합니다.

1. 저장소 **Settings → Pages**에서 Source를 **GitHub Actions**로 고릅니다.
2. **Settings → Secrets and variables → Actions → New repository secret**에서 `ANTHROPIC_API_KEY`와 `MODEL_ID`(`claude-haiku-5-5`)를 등록합니다.
3. **Actions → daily-build → Run workflow**를 누릅니다.
4. 끝나면 `https://hylee-250.github.io/etf-lens/`를 휴대폰에서 열고, "데이터 기준일"과 "생성" 시각을 확인합니다.

알아둘 점:

- 공개 저장소의 Pages는 주소를 아는 누구나 볼 수 있습니다. 보유 수량이나 금액은 넣지 않습니다.
- 예약 실행은 몇 분에서 수십 분 늦을 수 있습니다.
- 공개 저장소에 60일 동안 활동이 없으면 GitHub가 예약 실행을 끕니다. 그때는 **Actions → daily-build → Enable workflow**로 다시 켭니다.
- 가격을 전혀 받지 못한 날은 배포하지 않아 이전 페이지가 그대로 남습니다.
