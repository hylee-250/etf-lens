const $ = (id) => document.getElementById(id);
const FIRST_COUNT = 20;

let meta = null;
let period = "1M";
let rows = [];
let expanded = false;
let requestSeq = 0;
let mapView = false;
let comparing = false;

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

const isMissing = (value) => value === null || value === undefined;
const tone = (value) => (isMissing(value) || value === 0 ? "" : value > 0 ? "up" : "down");

function signed(value, unit) {
  if (isMissing(value)) return "-";
  const text = value.toFixed(2);
  if (Number(text) === 0) return `0.00${unit}`;
  return `${value > 0 ? "+" : ""}${text}${unit}`;
}

const pct = (value) => signed(value, "%");
const pp = (value) => signed(value, "%p");

// 매일 다시 만들어지는 파일이라 브라우저 캐시를 그대로 쓰지 않는다.
async function fetchJson(path) {
  const response = await fetch(path, { cache: "no-cache" });
  if (!response.ok) throw new Error(`${path} ${response.status}`);
  return response.json();
}

function setCard(id, value, format) {
  $(id).textContent = format(value);
  $(id).className = tone(value);
}

function renderBars(summary) {
  const items = [...summary.top, ...[...summary.bottom].reverse()];
  const max = Math.max(...items.map((r) => Math.abs(r.contribution_pp)), 0.001);
  const nodes = items.map((row) => {
    const line = el("div", undefined, "bar-row");
    const track = el("div", undefined, "track");
    const bar = el("span", undefined, `bar ${tone(row.contribution_pp)}`);
    bar.style.width = `${(Math.abs(row.contribution_pp) / max) * 50}%`;
    track.append(bar);
    line.append(
      el("span", row.ticker),
      track,
      el("span", pp(row.contribution_pp), `num ${tone(row.contribution_pp)}`),
    );
    return line;
  });
  $("bars").replaceChildren(...(nodes.length ? nodes : [el("p", "표시할 기여도가 없습니다.", "muted")]));
}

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

function toneNodes(entry) {
  const nodes = [];
  for (const [key, label] of [["good", "호재"], ["bad", "악재"]]) {
    const note = entry[key];
    if (!note) continue;
    const line = el("p");
    line.append(el("span", label, `tag ${key}`), note.note);
    nodes.push(line, sourceLine(note));
  }
  return nodes.length ? nodes : [el("p", "확인된 뉴스 없음", "muted")];
}

function renderSummary(data) {
  if (!data) {
    $("summary").replaceChildren(el("p", "요약 없음", "muted"));
    return;
  }
  const blocks = [{ title: `분야 · ${data.sector.name}`, entry: data.sector }].concat(
    data.items.map((item) => ({ title: item.ticker, entry: item })),
  );
  $("summary").replaceChildren(
    el("p", data.overview),
    el("p", `${data.news_from} ~ ${data.news_to} 뉴스입니다. 선택한 기간의 등락 원인을 설명하는 것은 아닙니다.`, "muted"),
    ...blocks.map(({ title, entry }) => {
      const block = el("div", undefined, "news");
      block.append(el("h3", title), ...toneNodes(entry));
      return block;
    }),
  );
  if (data.news_failed.length) {
    $("summary").append(el("p", `일부 뉴스 출처를 가져오지 못한 항목: ${data.news_failed.join(", ")}`, "muted"));
  }
}

/* 기간에 내렸으면 많이 끌어내린 종목부터, 올랐으면 많이 끌어올린 종목부터 보여 준다. */
function byImpact(items) {
  const dir = items.reduce((sum, r) => sum + (r.contribution_pp || 0), 0) < 0 ? 1 : -1;
  return [...items].sort((a, b) => {
    const x = a.contribution_pp;
    const y = b.contribution_pp;
    if (isMissing(x) || isMissing(y)) return isMissing(x) - isMissing(y);
    return (x - y) * dir;
  });
}

function renderList() {
  const sorted = byImpact(rows);
  const visible = expanded ? sorted : sorted.slice(0, FIRST_COUNT);
  $("list").replaceChildren(
    ...visible.map((row) => {
      const item = el("li");
      const name = el("div", row.name);
      name.append(el("div", row.ticker, "muted"));
      const numbers = el("div", undefined, "num");
      numbers.append(
        el("span", `주가 ${pct(row.return_pct)}`, tone(row.return_pct)),
        el("strong", `영향 ${pp(row.contribution_pp)}`, tone(row.contribution_pp)),
      );
      item.append(name, numbers);
      return item;
    }),
  );
  $("more").hidden = rows.length <= FIRST_COUNT;
  $("more").textContent = expanded ? "상위 20개만 보기" : `전체 종목 보기 (${rows.length}개)`;
}

function showView() {
  $("view-list").setAttribute("aria-pressed", String(!mapView));
  $("view-map").setAttribute("aria-pressed", String(mapView));
  $("list-view").hidden = mapView;
  $("heatmap").hidden = !mapView;
  if (mapView) Heatmap.render($("heatmap"), rows);
}

function render(data) {
  const summary = data.summary;
  setCard("card-etf", summary.etf_return_pct, pct);
  setCard("card-sum", summary.contribution_sum_pp, pp);
  setCard("card-gap", summary.unexplained_pp, pp);
  $("card-date").textContent = data.price_as_of || "-";
  const generated = meta.generated_at_kst.slice(0, 16).replace("T", " ");
  $("generated").textContent = `생성 ${generated} KST · 보유종목 기준일 ${data.as_of || "-"}`;
  const proxyNote = $("proxy");
  proxyNote.hidden = data.source !== "proxy";
  proxyNote.textContent = `이 ETF의 종목 비중은 같은 S&P500 지수를 따르는 ${data.proxy_ticker} 보유종목으로 대신한 값입니다. 수익률은 ${data.name}의 가격입니다.`;
  $("assumption").textContent =
    "기간 시작 비중은 현재 보유종목 비중과 수익률로 추정한 값이며, 리밸런싱은 반영하지 않습니다." +
    (data.currency === "KRW" ? " 원화 ETF의 차이에는 환율과 한·미 거래 시차가 포함됩니다." : "");
  renderBars(summary);
  rows = data.holdings;
  renderList();

  const notes = meta.failures.filter((f) => !f.stage).map((f) => `${f.ticker}${f.period ? ` ${f.period}` : ""}: ${f.error}`);
  if (data.price_error) notes.push("이 ETF의 가격을 불러오지 못했습니다.");
  $("notice").textContent = notes.join(" ");
  $("notice").hidden = !notes.length;
}

function setGenerated(id, suffix) {
  const generated = meta.generated_at_kst.slice(0, 16).replace("T", " ");
  $(id).textContent = `생성 ${generated} KST · ${suffix}`;
}

const holding = (value) => (isMissing(value) ? "미보유" : `비중 ${(value * 100).toFixed(2)}%`);

function renderGaps(data) {
  const { a, b } = data;
  $("gaps").replaceChildren(
    ...data.gaps.map((gap) => {
      const item = el("li");
      const head = el("div", undefined, "gap-head");
      const name = el("strong", gap.ticker);
      if (isMissing(gap.weight_a)) name.append(el("em", `${b.ticker}에만`, "badge"));
      if (isMissing(gap.weight_b)) name.append(el("em", `${a.ticker}에만`, "badge"));
      head.append(name, el("strong", `차이 ${pp(gap.gap_pp)}`, `num ${tone(gap.gap_pp)}`));
      item.append(head, el("div", `수익률 ${pct(gap.return_pct)}`, "muted"));
      for (const [side, share, value] of [
        [a, gap.weight_a, gap.contribution_a_pp],
        [b, gap.weight_b, gap.contribution_b_pp],
      ]) {
        const line = el("div", undefined, "gap-head");
        line.append(el("span", `${side.ticker} ${holding(share)}`), el("span", pp(value), `num ${tone(value)}`));
        item.append(line);
      }
      return item;
    }),
  );
}

function sidePanel(side, other) {
  const panel = el("section", undefined, "panel");
  panel.append(el("h2", `${side.ticker} 상위 · 하위`));
  for (const [title, items] of [["기여도 상위", side.top], ["기여도 하위", side.bottom]]) {
    panel.append(el("h3", title));
    for (const row of items) {
      const line = el("div", undefined, "gap-head");
      const name = el("span", row.ticker);
      if (row.only_here) name.append(el("em", `${other.ticker}에 없음`, "badge"));
      line.append(name, el("span", pp(row.contribution_pp), `num ${tone(row.contribution_pp)}`));
      panel.append(line);
    }
    if (!items.length) panel.append(el("p", "해당 종목 없음", "muted"));
  }
  return panel;
}

function renderCompare(data) {
  const { a, b } = data;
  const line = (side) => {
    const node = el("div", undefined, "gap-head");
    node.append(el("span", `${side.ticker} 수익률`), el("strong", pct(side.etf_return_pct), `num ${tone(side.etf_return_pct)}`));
    return node;
  };
  const gap = el("div", undefined, "gap-head");
  gap.append(el("span", "차이"), el("strong", pp(data.return_gap_pp), `num ${tone(data.return_gap_pp)}`));
  $("compare-headline").replaceChildren(line(a), line(b), gap);
  setGenerated("compare-generated", `데이터 기준일 ${a.price_as_of || "-"}`);
  $("compare-note").textContent =
    `기여도 차이(${a.ticker} − ${b.ticker})가 큰 순서입니다. 한쪽에 없는 종목은 0으로 계산합니다.`;
  renderGaps(data);
  $("sides").replaceChildren(sidePanel(a, b), sidePanel(b, a));
}

function showMode() {
  $("mode-single").setAttribute("aria-pressed", String(!comparing));
  $("mode-compare").setAttribute("aria-pressed", String(comparing));
  $("etf").hidden = comparing;
  $("pair").hidden = !comparing || meta.compare_pairs.length < 2;
}

async function load() {
  const seq = ++requestSeq;
  for (const button of $("periods").children) {
    button.setAttribute("aria-pressed", String(button.textContent === period));
  }
  showMode();
  $("content").hidden = true;
  $("compare").hidden = true;
  $("notice").hidden = true;
  $("status").hidden = false;
  $("status").textContent = "불러오는 중입니다.";
  try {
    if (comparing) {
      const [a, b] = $("pair").value.split("_").map(encodeURIComponent);
      const data = await fetchJson(`data/compare_${a}_${b}_${period}.json`);
      if (seq !== requestSeq) return;
      renderCompare(data);
      $("status").hidden = true;
      $("compare").hidden = false;
      return;
    }
    const key = `${encodeURIComponent($("etf").value)}_${period}`;
    // 요약 파일이 없거나 깨져도 나머지 화면은 보여 준다.
    const [data, summary] = await Promise.all([
      fetchJson(`data/${key}.json`),
      fetchJson(`data/summary_${key}.json`).catch(() => null),
    ]);
    if (seq !== requestSeq) return;
    expanded = false;
    render(data);
    renderSummary(summary);
    $("status").hidden = true;
    $("content").hidden = false;
    // 히트맵은 화면에 보인 뒤에야 크기를 잴 수 있다.
    showView();
  } catch {
    if (seq !== requestSeq) return;
    $("status").textContent = "이 ETF·기간의 데이터가 없습니다. 다른 것을 골라 주세요.";
  }
}

async function start() {
  try {
    meta = await fetchJson("data/meta.json");
  } catch {
    $("status").textContent = "데이터를 불러오지 못했습니다. 잠시 뒤 새로고침해 주세요.";
    return;
  }
  $("etf").replaceChildren(...meta.etfs.map((etf) => new Option(`${etf.name} (${etf.ticker})`, etf.ticker)));
  if (!meta.periods.includes(period)) period = meta.periods[0];
  $("periods").replaceChildren(
    ...meta.periods.map((key) => {
      const button = el("button", key);
      button.type = "button";
      button.addEventListener("click", () => {
        period = key;
        load();
      });
      return button;
    }),
  );
  $("etf").addEventListener("change", load);
  $("pair").replaceChildren(...meta.compare_pairs.map(([a, b]) => new Option(`${a} vs ${b}`, `${a}_${b}`)));
  $("pair").addEventListener("change", load);
  $("modes").hidden = !meta.compare_pairs.length;
  for (const [id, value] of [["mode-single", false], ["mode-compare", true]]) {
    $(id).addEventListener("click", () => {
      comparing = value;
      load();
    });
  }
  $("more").addEventListener("click", () => {
    expanded = !expanded;
    renderList();
  });
  for (const [id, value] of [["view-list", false], ["view-map", true]]) {
    $(id).addEventListener("click", () => {
      mapView = value;
      showView();
    });
  }
  await load();
}

start();
