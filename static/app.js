const select = document.getElementById("etf-select");
const statusEl = document.getElementById("status");
const errorEl = document.getElementById("error");
const summaryEl = document.getElementById("summary");
const tableWrap = document.getElementById("table-wrap");
const body = document.getElementById("holdings-body");

function showError(message) {
  errorEl.hidden = false;
  errorEl.textContent = message;
  summaryEl.hidden = true;
  tableWrap.hidden = true;
}

function clearError() {
  errorEl.hidden = true;
  errorEl.textContent = "";
}

function sourceLabel(source, fromCache) {
  const base = source === "manual" ? "수동 파일" : "운용사 공시";
  return fromCache ? `${base} · 오늘 캐시` : base;
}

function renderHoldings(data) {
  document.getElementById("summary-name").textContent = `${data.name} (${data.ticker})`;
  document.getElementById("summary-asof").textContent = data.as_of || "-";
  document.getElementById("summary-count").textContent = String(data.count);
  document.getElementById("summary-weight").textContent = `${data.weight_sum_pct.toFixed(2)}%`;
  document.getElementById("summary-source").textContent = sourceLabel(data.source, data.from_cache);
  summaryEl.hidden = false;

  body.innerHTML = "";
  for (const row of data.holdings) {
    const tr = document.createElement("tr");
    const cells = [
      row.name,
      row.ticker,
      `${(row.weight * 100).toFixed(2)}%`,
      row.sector || "-",
    ];
    cells.forEach((value, index) => {
      const td = document.createElement("td");
      td.textContent = value;
      if (index === 2) td.className = "num";
      tr.appendChild(td);
    });
    body.appendChild(tr);
  }
  tableWrap.hidden = false;
  statusEl.textContent = "비중 내림차순입니다. 현금·선물처럼 가격이 없는 항목은 기타로 묶었습니다.";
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

async function loadHoldings(ticker) {
  clearError();
  statusEl.textContent = "보유종목을 불러오는 중입니다.";
  tableWrap.hidden = true;
  summaryEl.hidden = true;
  const response = await fetch(`/api/holdings/${encodeURIComponent(ticker)}`);
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "보유종목을 불러오지 못했습니다.");
  }
  renderHoldings(data);
}

select.addEventListener("change", () => {
  loadHoldings(select.value).catch((error) => {
    statusEl.textContent = "";
    showError(error.message);
  });
});

loadEtfs()
  .then(() => loadHoldings(select.value))
  .catch((error) => {
    statusEl.textContent = "";
    showError(error.message);
  });
