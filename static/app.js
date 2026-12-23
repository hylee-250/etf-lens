const $ = (id) => document.getElementById(id);
const select = $("etf-select");
const selectB = $("etf-b-select");
const periodSelect = $("period-select");
const compareToggle = $("compare-toggle");

let requestSeq = 0;
let mapView = false;
let rows = [];
let sort = { key: "contribution", dir: -1 };

const ASSUMPTION =
  "기간 시작 비중은 현재 보유종목 비중과 기간 수익률로 거꾸로 추정한 값입니다. 리밸런싱과 종목 교체는 반영하지 않습니다. 수익률은 수정종가 기준입니다.";
const FX_NOTE =
  " 원화 ETF는 종목 수익률을 달러로, ETF 수익률을 원화로 계산하므로 차이에 환율(과 한·미 거래 시차)이 포함됩니다.";

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

const isMissing = (value) => value === null || value === undefined;
const tone = (value) => (isMissing(value) || value === 0 ? "" : value > 0 ? "up" : "down");

function signed(value, unit, digits = 2) {
  if (isMissing(value)) return "-";
  const text = value.toFixed(digits);
  if (Number(text) === 0) return `${(0).toFixed(digits)}${unit}`;
  return `${value > 0 ? "+" : ""}${text}${unit}`;
}

const pct = (value) => signed(value, "%");
const pp = (value) => signed(value, "%p");
const weightText = (value) => (isMissing(value) ? "-" : `${(value * 100).toFixed(2)}%`);

function setValue(id, value, format) {
  const node = $(id);
  node.textContent = format(value);
  node.className = tone(value);
}

function td(text, numeric, value) {
  return el("td", text, [numeric ? "num" : "", tone(value)].join(" ").trim());
}

function renderTable() {
  const { key, dir } = sort;
  const sorted = [...rows].sort((a, b) => {
    const x = a[key];
    const y = b[key];
    // 값이 없는 행은 정렬 방향과 관계없이 아래에 둔다.
    if (isMissing(x) || isMissing(y)) return isMissing(x) - isMissing(y);
    const order = typeof x === "string" ? x.localeCompare(y) : x - y;
    return order * dir;
  });
  const body = $("holdings-body");
  body.replaceChildren(
    ...sorted.map((row) => {
      const tr = el("tr");
      tr.append(
        td(row.name),
        td(row.ticker),
        td(weightText(row.weight), true),
        td(weightText(row.start_weight), true),
        td(pct(row.return_pct), true, row.return_pct),
        td(pp(row.contribution_pp), true, row.contribution_pp),
        td(row.sector || "-"),
      );
      return tr;
    }),
  );
  for (const th of $("head-row").children) {
    const active = th.dataset.key === key;
    th.setAttribute("aria-sort", active ? (dir > 0 ? "ascending" : "descending") : "none");
  }
}

function barRow(row, max) {
  const line = el("div", undefined, "bar-row");
  const track = el("div", undefined, "track");
  const bar = el("span", undefined, `bar ${tone(row.contribution_pp)}`);
  bar.style.width = `${(Math.abs(row.contribution_pp) / max) * 50}%`;
  track.append(bar);
  line.title = `${row.name} · 수익률 ${pct(row.return_pct)} · 비중 ${weightText(row.weight)}`;
  line.append(
    el("span", row.ticker, "bar-label"),
    track,
    el("span", pp(row.contribution_pp), `bar-value ${tone(row.contribution_pp)}`),
  );
  return line;
}

function renderBars(summary) {
  const items = [...summary.top, ...[...summary.bottom].reverse()];
  const max = Math.max(...items.map((r) => Math.abs(r.contribution_pp)), 0.001);
  $("bars").replaceChildren(
    ...(items.length ? items.map((row) => barRow(row, max)) : [el("p", "표시할 기여도가 없습니다.", "note")]),
  );
}

function showWarning(messages) {
  $("warning").hidden = !messages.length;
  $("warning").textContent = messages.join(" ");
}

function showView() {
  $("view-list").setAttribute("aria-pressed", String(!mapView));
  $("view-map").setAttribute("aria-pressed", String(mapView));
  $("table-wrap").hidden = mapView;
  $("meta").hidden = mapView;
  $("heatmap").hidden = !mapView;
  if (mapView) Heatmap.render($("heatmap"), rows);
}

function renderPerformance(data) {
  const summary = data.summary;
  setValue("card-etf", summary.etf_return_pct, pct);
  setValue("card-sum", summary.contribution_sum_pp, pp);
  setValue("card-gap", summary.unexplained_pp, pp);
  $("card-date").textContent = data.price_as_of || "-";
  $("card-date-sub").textContent = `보유종목 ${data.as_of || "-"}`;
  $("assumption").textContent = ASSUMPTION + (data.currency === "KRW" ? FX_NOTE : "");
  renderBars(summary);
  resetSummary();

  const source =
    data.source === "proxy"
      ? `비중은 같은 지수를 따르는 ${data.proxy_ticker} 보유종목으로 대신한 값`
      : data.source === "manual" ? "수동 파일" : "운용사 공시";
  $("meta").textContent =
    `${data.name} · ${data.count}종목 · 비중 합계 ${data.weight_sum_pct.toFixed(2)}% · ${source} · 열 제목을 누르면 정렬합니다.`;

  rows = data.holdings;
  // 기간에 내렸으면 많이 끌어내린 종목이 위에 오게 한다.
  sort = { key: "contribution", dir: summary.contribution_sum_pp < 0 ? 1 : -1 };
  renderTable();

  const warnings = [];
  if (data.price_error) {
    warnings.push(`가격을 불러오지 못했습니다. 수익률과 기여도는 -로 표시합니다. ${data.price_error}`);
  } else {
    if (data.missing_prices.length) {
      warnings.push(
        `가격이 없는 종목 ${data.missing_prices.length}개는 -로 표시했고 기여도 합계에서 뺐습니다(기타 포함 비중 ${data.missing_weight_pct.toFixed(2)}%).`,
      );
    }
    if (isMissing(summary.etf_return_pct)) warnings.push("ETF 가격을 못 가져와 실제 수익률을 표시하지 못했습니다.");
  }
  showWarning(warnings);
  $("single-view").hidden = false;
  // 히트맵은 화면에 보인 뒤에야 크기를 잴 수 있다.
  showView();
}

function compareColumn(side, otherTicker) {
  const panel = el("section", undefined, "panel");
  panel.append(el("h2", `${side.name} (${side.ticker})`));

  const stats = el("dl", undefined, "stats");
  for (const [label, value, format] of [
    ["ETF 실제 수익률", side.etf_return_pct, pct],
    ["기여도 합계", side.contribution_sum_pp, pp],
    ["설명 안 되는 차이", side.unexplained_pp, pp],
  ]) {
    stats.append(el("dt", label), el("dd", format(value), tone(value)));
  }
  stats.append(el("dt", "데이터 기준일"), el("dd", side.price_as_of || "-"));
  panel.append(stats);

  for (const [title, items] of [["기여도 상위", side.top], ["기여도 하위", side.bottom]]) {
    panel.append(el("h3", title));
    const list = el("ol", undefined, "rank");
    for (const row of items) {
      const item = el("li");
      const label = el("span", row.ticker, "rank-ticker");
      if (row.only_here) label.append(el("em", `${side.ticker}에만`, "badge"));
      item.append(
        label,
        el("span", pct(row.return_pct), tone(row.return_pct)),
        el("strong", pp(row.contribution_pp), tone(row.contribution_pp)),
      );
      list.append(item);
    }
    if (!items.length) list.append(el("li", "해당 종목 없음"));
    panel.append(list);
  }
  return panel;
}

function renderComparison(data) {
  const { a, b } = data;
  $("compare-headline").textContent = isMissing(data.return_gap_pp)
    ? "ETF 수익률을 비교할 수 없습니다."
    : `${data.period} 수익률: ${a.ticker} ${pct(a.etf_return_pct)} · ${b.ticker} ${pct(b.etf_return_pct)} · 차이 ${pp(data.return_gap_pp)}`;

  const head = el("tr");
  head.append(
    el("th", "티커"),
    el("th", "수익률", "num"),
    el("th", `${a.ticker} 시작 비중`, "num"),
    el("th", `${b.ticker} 시작 비중`, "num"),
    el("th", `${a.ticker} 기여도`, "num"),
    el("th", `${b.ticker} 기여도`, "num"),
    el("th", "차이", "num"),
  );
  $("gaps-head").replaceChildren(head);
  $("gaps-body").replaceChildren(
    ...data.gaps.map((gap) => {
      const tr = el("tr");
      const name = td(gap.ticker);
      name.title = gap.name;
      if (isMissing(gap.weight_a)) name.append(el("em", `${b.ticker}에만`, "badge"));
      if (isMissing(gap.weight_b)) name.append(el("em", `${a.ticker}에만`, "badge"));
      tr.append(
        name,
        td(pct(gap.return_pct), true, gap.return_pct),
        td(weightText(gap.weight_a), true),
        td(weightText(gap.weight_b), true),
        td(pp(gap.contribution_a_pp), true, gap.contribution_a_pp),
        td(pp(gap.contribution_b_pp), true, gap.contribution_b_pp),
        td(pp(gap.gap_pp), true, gap.gap_pp),
      );
      return tr;
    }),
  );
  $("compare-columns").replaceChildren(compareColumn(a, b.ticker), compareColumn(b, a.ticker));
  const hasKrw = a.currency === "KRW" || b.currency === "KRW";
  $("compare-assumption").textContent = ASSUMPTION + (hasKrw ? FX_NOTE : "");
  showWarning(
    [a, b].filter((s) => s.price_error).map((s) => `${s.ticker} 가격을 불러오지 못했습니다. ${s.price_error}`),
  );
  $("compare-view").hidden = false;
}

async function fetchJson(url, fallback, options) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || fallback);
  return data;
}

function resetSummary() {
  $("summary-area").replaceChildren();
  $("summary-button").disabled = false;
}

const TONES = [["good", "호재"], ["bad", "악재"]];

function sourceLine(news) {
  const line = el("p", undefined, "source");
  const text = `${news.headline} (${news.source}, ${news.date})`;
  if (!/^https?:\/\//.test(news.url || "")) {
    line.textContent = text;
    return line;
  }
  const link = el("a", `${text} ↗`);
  link.href = news.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  line.append(link);
  return line;
}

function toneList(entry) {
  const found = TONES.filter(([key]) => entry[key]);
  if (!found.length) return [el("p", "확인된 뉴스 없음", "no-news")];
  return found.map(([key, label]) => {
    const news = entry[key];
    const block = el("div", undefined, "news");
    const line = el("p");
    line.append(el("span", label, `tag ${key}`), news.note);
    block.append(line, sourceLine(news));
    return block;
  });
}

function renderSummary(data) {
  const sector = el("div", undefined, "sector");
  sector.append(el("h3", `분야 · ${data.sector.name}`), ...toneList(data.sector));
  const list = el("ul", undefined, "causes");
  for (const item of data.items) {
    const line = el("li");
    const head = el("div", undefined, "cause-head");
    head.append(el("strong", item.ticker), el("span", `기간 기여도 ${pp(item.contribution_pp)}`, "contribution"));
    line.append(head, ...toneList(item));
    list.append(line);
  }
  const nodes = [
    el("p", data.overview, "headline"),
    el("p", `${data.news_from} ~ ${data.news_to} 뉴스`, "note"),
    sector,
    list,
  ];
  if (data.news_failed.length) {
    nodes.push(el("p", `일부 뉴스 출처를 가져오지 못한 항목: ${data.news_failed.join(", ")}`, "note"));
  }
  $("summary-area").replaceChildren(...nodes);
}

async function loadSummary() {
  const seq = requestSeq;
  const button = $("summary-button");
  button.disabled = true;
  $("summary-area").replaceChildren(el("p", "최근 뉴스를 모아 정리하는 중입니다.", "note"));
  try {
    const data = await fetchJson("/api/summary", "뉴스를 정리하지 못했습니다.", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: select.value, period: periodSelect.value }),
    });
    if (seq !== requestSeq) return;
    renderSummary(data);
  } catch (error) {
    if (seq !== requestSeq) return;
    $("summary-area").replaceChildren(el("p", error.message, "error"));
  }
  button.disabled = false;
}

async function reload() {
  const seq = ++requestSeq;
  const comparing = compareToggle.checked;
  $("compare-field").hidden = !comparing;
  $("etf-label").textContent = comparing ? "ETF (왼쪽)" : "ETF";
  $("error").hidden = true;
  $("warning").hidden = true;
  $("single-view").hidden = true;
  $("compare-view").hidden = true;

  if (comparing && select.value === selectB.value) {
    $("status").textContent = "서로 다른 ETF 두 개를 골라 주세요.";
    return;
  }
  $("status").textContent = "불러오는 중입니다. 처음에는 시간이 걸릴 수 있습니다.";
  const period = encodeURIComponent(periodSelect.value);
  const first = encodeURIComponent(select.value);
  const url = comparing
    ? `/api/compare?a=${first}&b=${encodeURIComponent(selectB.value)}&period=${period}`
    : `/api/performance/${first}?period=${period}`;
  try {
    const data = await fetchJson(url, "데이터를 불러오지 못했습니다.");
    if (seq !== requestSeq) return;
    $("status").textContent = "";
    (comparing ? renderComparison : renderPerformance)(data);
  } catch (error) {
    if (seq !== requestSeq) return;
    $("status").textContent = "";
    $("error").textContent = error.message;
    $("error").hidden = false;
  }
}

$("head-row").addEventListener("click", (event) => {
  const th = event.target.closest("th");
  if (!th) return;
  const key = th.dataset.key;
  const textColumn = ["name", "ticker", "sector"].includes(key);
  sort = sort.key === key ? { key, dir: -sort.dir } : { key, dir: textColumn ? 1 : -1 };
  renderTable();
});

for (const [id, value] of [["view-list", false], ["view-map", true]]) {
  $(id).addEventListener("click", () => {
    mapView = value;
    showView();
  });
}

$("summary-button").addEventListener("click", loadSummary);

for (const control of [select, selectB, periodSelect, compareToggle]) {
  control.addEventListener("change", reload);
}

fetchJson("/api/etfs", "ETF 목록을 불러오지 못했습니다.")
  .then(({ etfs }) => {
    for (const target of [select, selectB]) {
      target.replaceChildren(...etfs.map((etf) => new Option(`${etf.name} (${etf.ticker})`, etf.ticker)));
    }
    if (etfs.length > 1) selectB.value = etfs[1].ticker;
    return reload();
  })
  .catch((error) => {
    $("error").textContent = error.message;
    $("error").hidden = false;
  });
