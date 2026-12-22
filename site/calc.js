/* 입력한 금액과 수량은 이 파일 안에서만 계산한다. 네트워크 요청, URL, 로그에 넣지 않는다. */
const ETFS = [
  { id: "360750", label: "TIGER 미국S&P500", currency: "KRW" },
  { id: "XLK", label: "XLK", currency: "USD" },
  { id: "QQQM", label: "QQQM", currency: "USD" },
];
// 한 회사의 여러 주식 종류는 하나로 합친다.
const SHARE_CLASSES = {
  GOOG: ["GOOGL", "ALPHABET"],
  GOOGL: ["GOOGL", "ALPHABET"],
  FOX: ["FOXA", "FOX CORP"],
  FOXA: ["FOXA", "FOX CORP"],
  NWS: ["NWSA", "NEWS CORP"],
  NWSA: ["NWSA", "NEWS CORP"],
};
const STORE_KEY = "etf-calc-v1";
const TOP_COUNT = 15;

const $ = (id) => document.getElementById(id);
const holdings = {};
const failed = [];
let autoFx = null;
let prices = {};
let mode = "amount";
let showAll = false;

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function parseAmount(text) {
  const value = Number(String(text).replace(/[,\s원$]/g, ""));
  return Number.isFinite(value) && value > 0 ? value : 0;
}

// 소수점 매수를 하면 수량이 소수 여섯째 자리까지 나온다.
const formatAmount = (value) => value.toLocaleString("ko-KR", { maximumFractionDigits: 6 });
const won = (value) => `${Math.round(value).toLocaleString("ko-KR")}원`;
const percent = (share) => `${(share * 100).toFixed(2)}%`;

const inputs = () => [...ETFS.flatMap((etf) => [`v-${etf.id}`, `q-${etf.id}`]), "fx"];
const shortName = (etf) => (etf.id === "360750" ? "TIGER" : etf.id);

function save() {
  try {
    const values = Object.fromEntries(inputs().map((id) => [id, $(id).value]));
    if (!$("fx").dataset.manual) delete values.fx;
    values.mode = mode;
    localStorage.setItem(STORE_KEY, JSON.stringify(values));
  } catch {
    // 저장할 수 없는 환경에서는 저장 없이 동작한다.
  }
}

function restore() {
  try {
    const values = JSON.parse(localStorage.getItem(STORE_KEY) || "{}");
    for (const id of inputs()) if (typeof values[id] === "string") $(id).value = values[id];
    if (values.fx) $("fx").dataset.manual = "1";
    if (values.mode === "quantity") mode = "quantity";
  } catch {
    // 저장된 값이 없거나 읽을 수 없으면 빈칸으로 시작한다.
  }
}

function showFxNote() {
  const manual = Boolean($("fx").dataset.manual);
  if (!manual && autoFx) $("fx").value = formatAmount(autoFx.usd_krw);
  $("fx-reset").hidden = !manual || !autoFx;
  const source = manual
    ? "직접 입력한 환율을 쓰고 있습니다."
    : autoFx
      ? `${autoFx.date} 최근 종가(Yahoo Finance)입니다.`
      : "환율을 불러오지 못했습니다. 직접 입력해 주세요.";
  $("fx-note").textContent = `${source} 참고용이며 실제 환전 환율과 다를 수 있습니다.`;
}

const typed = (etf) => parseAmount($(`${mode === "quantity" ? "q" : "v"}-${etf.id}`).value);

/* ETF 통화 기준 평가금액. 수량 입력이면 수량 × 최근 종가, 종가가 없으면 null. */
function valueOf(etf) {
  if (mode === "amount") return typed(etf);
  if (!typed(etf)) return 0;
  return prices[etf.id] ? typed(etf) * prices[etf.id].price : null;
}

function toKrw() {
  const fx = parseAmount($("fx").value);
  return Object.fromEntries(
    ETFS.map((etf) => [etf.id, (valueOf(etf) || 0) * (etf.currency === "USD" ? fx : 1)]),
  );
}

function showMode() {
  for (const label of document.querySelectorAll("[data-mode]")) label.hidden = label.dataset.mode !== mode;
  for (const name of ["amount", "quantity"]) $(`mode-${name}`).setAttribute("aria-pressed", String(name === mode));
}

function showPrices() {
  const fx = parseAmount($("fx").value);
  for (const etf of ETFS) {
    const info = prices[etf.id];
    let text = "최근 종가를 불러오지 못했습니다.";
    if (info) {
      const money = (value) =>
        etf.currency === "KRW" ? won(value) : `$${value.toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
      text = `${info.date} 종가 ${money(info.price)}`;
      const value = valueOf(etf);
      if (mode === "quantity" && value) {
        text += ` · 평가 ${money(value)}`;
        if (etf.currency === "USD" && fx) text += ` (${won(value * fx)})`;
      }
    }
    $(`price-${etf.id}`).textContent = text;
  }
}

/* 종목 합산 노출 x_s = Σ_e (ETF 비율 a_e × ETF e 안의 종목 비중). */
function exposures(amounts) {
  const total = Object.values(amounts).reduce((a, b) => a + b, 0);
  const stocks = new Map();
  for (const etf of ETFS) {
    const ratio = amounts[etf.id] / total;
    if (!ratio) continue;
    for (const row of holdings[etf.id].holdings) {
      const [ticker, name] = SHARE_CLASSES[row.ticker] || [row.ticker, row.name];
      let stock = stocks.get(ticker);
      if (!stock) {
        stock = { ticker, name, sector: row.sector || "기타", total: 0, from: {} };
        stocks.set(ticker, stock);
      }
      const part = ratio * row.weight;
      stock.total += part;
      stock.from[etf.id] = (stock.from[etf.id] || 0) + part;
    }
  }
  const list = [...stocks.values()].sort((a, b) => b.total - a.total);
  const sectors = new Map();
  for (const stock of list) sectors.set(stock.sector, (sectors.get(stock.sector) || 0) + stock.total);
  return {
    total,
    ratios: Object.fromEntries(ETFS.map((etf) => [etf.id, amounts[etf.id] / total])),
    stocks: list,
    sectors: [...sectors].sort((a, b) => b[1] - a[1]),
  };
}

function segments(parts, max) {
  const bar = el("div", undefined, "stack");
  for (const etf of ETFS) {
    if (!parts[etf.id]) continue;
    const piece = el("i", undefined, `c-${etf.id}`);
    piece.style.width = `${(parts[etf.id] / max) * 100}%`;
    piece.title = `${etf.label} ${percent(parts[etf.id])}`;
    bar.append(piece);
  }
  return bar;
}

function exposureRow(title, share, bar) {
  const item = el("li");
  const row = el("div", undefined, "row");
  row.append(el("span", title), el("span", percent(share)));
  item.append(row, bar);
  return item;
}

function stockRows(stocks, max) {
  return stocks.map((stock) => {
    const title = stock.ticker === "OTHER" ? "기타(현금·선물 등)" : `${stock.ticker} · ${stock.name}`;
    const item = exposureRow(title, stock.total, segments(stock.from, max));
    const from = ETFS.filter((etf) => stock.from[etf.id])
      .map((etf) => `${shortName(etf)} ${percent(stock.from[etf.id])}`)
      .join(" · ");
    item.append(el("div", from, "muted"));
    return item;
  });
}

function render() {
  showPrices();
  const amounts = toKrw();
  const typedUsd = ETFS.some((etf) => etf.currency === "USD" && typed(etf));
  const unpriced = ETFS.filter((etf) => valueOf(etf) === null).map(shortName);
  const problems = [];
  if (failed.length) problems.push(`${failed.join(", ")} 보유종목을 불러오지 못했습니다.`);
  if (unpriced.length) problems.push(`${unpriced.join(", ")} 종가가 없습니다. 평가금액으로 입력해 주세요.`);
  const needsFx = typedUsd && !parseAmount($("fx").value);
  if (needsFx) problems.push("원/달러 환율을 입력해 주세요.");
  const blocked = needsFx || unpriced.length > 0 || ETFS.some((etf) => amounts[etf.id] && !holdings[etf.id]);
  const empty = !Object.values(amounts).some(Boolean);
  if (empty && !problems.length) problems.push(`${mode === "quantity" ? "보유 수량" : "평가금액"}을 입력하면 결과가 나옵니다.`);
  $("status").textContent = problems.join(" ");
  $("status").hidden = !problems.length;
  $("result").hidden = blocked || empty;
  if (blocked || empty) return;

  const data = exposures(amounts);
  $("etf-bar").replaceChildren(...segments(data.ratios, 1).children);
  $("etf-bar").setAttribute("aria-label", ETFS.map((e) => `${e.label} ${percent(data.ratios[e.id])}`).join(", "));
  $("etf-legend").replaceChildren(
    ...ETFS.map((etf) => {
      const item = el("li");
      item.append(el("i", undefined, `c-${etf.id}`), el("span", etf.label), el("span", percent(data.ratios[etf.id])));
      return item;
    }),
  );
  const named = data.stocks.filter((stock) => stock.ticker !== "OTHER");
  $("sum-top5").textContent = percent(named.slice(0, 5).reduce((sum, s) => sum + s.total, 0));
  $("sum-tech").textContent = percent(new Map(data.sectors).get("정보기술") || 0);
  $("sum-total").textContent = won(data.total);

  const max = data.stocks[0].total;
  $("top").replaceChildren(...stockRows(named.slice(0, TOP_COUNT), max));
  $("sectors").replaceChildren(
    ...data.sectors.map(([name, share]) => {
      const bar = el("div", undefined, "stack");
      const piece = el("i", undefined, "one");
      piece.style.width = `${(share / data.sectors[0][1]) * 100}%`;
      bar.append(piece);
      return exposureRow(name, share, bar);
    }),
  );
  const sum = data.stocks.reduce((acc, s) => acc + s.total, 0);
  $("more").textContent = showAll ? "전체 종목 접기" : `전체 종목 보기 (${data.stocks.length}개)`;
  $("all").hidden = !showAll;
  // 수백 행은 펼쳤을 때만 만든다.
  $("all").replaceChildren(...(showAll ? stockRows(data.stocks, max) : []));
  const dates = ETFS.filter((etf) => holdings[etf.id])
    .map((etf) => {
      const h = holdings[etf.id];
      const proxy = h.proxy_ticker ? `(${h.proxy_ticker} 비중으로 대신)` : "";
      return `${shortName(etf)}${proxy} ${h.as_of || "-"}`;
    })
    .join(", ");
  $("basis").textContent =
    `보유종목 기준일: ${dates}. 종목 비중 합계 ${percent(sum)}. 섹터는 GICS 기준이라 알파벳·메타는 커뮤니케이션, 아마존은 경기소비재입니다.`;
}

async function fetchJson(path) {
  const response = await fetch(path, { cache: "no-cache" });
  if (!response.ok) throw new Error(path);
  return response.json();
}

async function start() {
  restore();
  showMode();
  for (const name of ["amount", "quantity"]) {
    $(`mode-${name}`).addEventListener("click", () => {
      mode = name;
      showMode();
      save();
      render();
    });
  }
  for (const id of inputs()) {
    $(id).addEventListener("input", () => {
      if (id === "fx") {
        $("fx").dataset.manual = parseAmount($("fx").value) ? "1" : "";
        $("fx-reset").hidden = !$("fx").dataset.manual || !autoFx;
      }
      save();
      render();
    });
    $(id).addEventListener("change", () => {
      const value = parseAmount($(id).value);
      $(id).value = value ? formatAmount(value) : "";
      if (id === "fx") showFxNote();
      save();
      render();
    });
  }
  $("fx-reset").addEventListener("click", () => {
    $("fx").dataset.manual = "";
    showFxNote();
    save();
    render();
  });
  $("more").addEventListener("click", () => {
    showAll = !showAll;
    render();
  });

  await Promise.all([
    fetchJson("data/prices.json").then((data) => (prices = data)).catch(() => {}),
    fetchJson("data/fx.json").then((fx) => (autoFx = fx)).catch(() => {}),
    ...ETFS.map((etf) =>
      fetchJson(`data/holdings_${etf.id}.json`)
        .then((data) => (holdings[etf.id] = data))
        .catch(() => failed.push(etf.label)),
    ),
  ]);
  showFxNote();
  render();
}

start();
