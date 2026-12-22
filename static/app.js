const select = document.getElementById("etf-select");
const periodSelect = document.getElementById("period-select");
const statusEl = document.getElementById("status");
const errorEl = document.getElementById("error");
const warningEl = document.getElementById("warning");
const summaryEl = document.getElementById("summary");
const tableWrap = document.getElementById("table-wrap");
const body = document.getElementById("holdings-body");
let requestSeq = 0;

function showError(message) {
  errorEl.hidden = false;
  errorEl.textContent = message;
  warningEl.hidden = true;
  summaryEl.hidden = true;
  tableWrap.hidden = true;
}

function clearMessages() {
  errorEl.hidden = true;
  errorEl.textContent = "";
  warningEl.hidden = true;
  warningEl.textContent = "";
}

function sourceLabel(source, fromCache) {
  const base = source === "manual" ? "수동 파일" : "운용사 공시";
  return fromCache ? `${base} · 오늘 캐시` : base;
}

function formatReturn(row) {
  if (row.return_pct === null || row.return_pct === undefined) return "-";
  const sign = row.return_pct > 0 ? "+" : "";
  return `${sign}${row.return_pct.toFixed(2)}%`;
}

function renderPerformance(data) {
  document.getElementById("summary-name").textContent = `${data.name} (${data.ticker})`;
  document.getElementById("summary-asof").textContent = data.as_of || "-";
  document.getElementById("summary-price-asof").textContent = data.price_as_of || "-";
  document.getElementById("summary-count").textContent = String(data.count);
  document.getElementById("summary-weight").textContent = `${data.weight_sum_pct.toFixed(2)}%`;
  document.getElementById("summary-source").textContent = sourceLabel(data.source, data.from_cache);
  summaryEl.hidden = false;

  body.innerHTML = "";
  for (const row of data.holdings) {
    const tr = document.createElement("tr");
    const values = [
      row.name,
      row.ticker,
      `${(row.weight * 100).toFixed(2)}%`,
      row.sector || "-",
      formatReturn(row),
    ];
    values.forEach((value, index) => {
      const td = document.createElement("td");
      td.textContent = value;
      if (index === 2 || index === 4) td.className = "num";
      if (index === 4 && row.return_pct !== null && row.return_pct !== undefined) {
        if (row.return_pct > 0) td.classList.add("up");
        else if (row.return_pct < 0) td.classList.add("down");
      }
      tr.appendChild(td);
    });
    body.appendChild(tr);
  }
  tableWrap.hidden = false;

  const missing = data.missing_prices || [];
  if (data.price_error) {
    warningEl.hidden = false;
    warningEl.textContent = `가격을 불러오지 못했습니다. 수익률은 -로 표시합니다. ${data.price_error}`;
  } else if (missing.length) {
    warningEl.hidden = false;
    warningEl.textContent = `가격을 못 가져온 종목 ${missing.length}개는 수익률을 -로 표시했습니다.`;
  }

  const cacheNote = data.from_price_cache ? " 가격은 오늘 캐시를 사용했습니다." : "";
  statusEl.textContent = `${data.period} 수익률입니다. 수정종가 기준이며, 비중 내림차순입니다.${cacheNote}`;
}

async function loadEtfs() {
  const response = await fetch("/api/etfs");
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "ETF 목록을 불러오지 못했습니다.");
  }
  select.innerHTML = "";
  for (const etf of data.etfs) {
    const option = document.createElement("option");
    option.value = etf.ticker;
    option.textContent = `${etf.name} (${etf.ticker})`;
    select.appendChild(option);
  }
}

async function loadPerformance() {
  const seq = ++requestSeq;
  clearMessages();
  statusEl.textContent = "보유종목과 가격을 불러오는 중입니다. 처음에는 시간이 걸릴 수 있습니다.";
  tableWrap.hidden = true;
  summaryEl.hidden = true;
  const ticker = encodeURIComponent(select.value);
  const period = encodeURIComponent(periodSelect.value);
  const response = await fetch(`/api/performance/${ticker}?period=${period}`);
  const data = await response.json();
  if (seq !== requestSeq) return;
  if (!response.ok) {
    throw new Error(data.error || "수익률을 불러오지 못했습니다.");
  }
  renderPerformance(data);
}

function reload() {
  loadPerformance().catch((error) => {
    statusEl.textContent = "";
    showError(error.message);
  });
}

select.addEventListener("change", reload);
periodSelect.addEventListener("change", reload);

loadEtfs()
  .then(loadPerformance)
  .catch((error) => {
    statusEl.textContent = "";
    showError(error.message);
  });
