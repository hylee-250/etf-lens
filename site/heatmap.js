/* 비중을 면적, 기간 수익률을 색으로 그리는 트리맵. PC 화면과 휴대폰 화면이 함께 쓴다. */
const Heatmap = (() => {
  // 손가락으로 누를 수 있는 크기(약 44px 정사각형)보다 작은 종목은 한 칸으로 묶는다.
  const MIN_AREA = 2000;
  const NEUTRAL = [91, 100, 112];
  const UP = [22, 128, 57];
  const DOWN = [185, 41, 32];
  const state = new WeakMap();

  const percent = (value, unit = "%") =>
    value === null || value === undefined ? "-" : `${value > 0 ? "+" : ""}${value.toFixed(2)}${unit}`;

  function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  /* 긴 변을 따라 줄을 채우며 칸이 정사각형에 가깝게 배치한다(squarified treemap). */
  function layout(items, width, height) {
    const total = items.reduce((sum, item) => sum + item.weight, 0);
    const rest = items.map((item) => ({ item, area: (item.weight / total) * width * height }));
    const boxes = [];
    let x = 0;
    let y = 0;
    const worst = (row, side) => {
      const sum = row.reduce((s, r) => s + r.area, 0);
      return Math.max(
        ...row.map((r) => Math.max((side * side * r.area) / (sum * sum), (sum * sum) / (side * side * r.area))),
      );
    };
    while (rest.length) {
      const side = Math.min(width, height);
      const row = [rest.shift()];
      while (rest.length && worst([...row, rest[0]], side) <= worst(row, side)) row.push(rest.shift());
      const thickness = row.reduce((s, r) => s + r.area, 0) / side;
      let offset = 0;
      for (const { item, area } of row) {
        const length = area / thickness;
        boxes.push(
          width >= height
            ? { item, x, y: y + offset, w: thickness, h: length }
            : { item, x: x + offset, y, w: length, h: thickness },
        );
        offset += length;
      }
      if (width >= height) {
        x += thickness;
        width -= thickness;
      } else {
        y += thickness;
        height -= thickness;
      }
    }
    return boxes;
  }

  function group(rows, area) {
    const sorted = rows.filter((r) => r.weight > 0).sort((a, b) => b.weight - a.weight);
    const total = sorted.reduce((sum, r) => sum + r.weight, 0);
    const big = sorted.filter((r) => (r.weight / total) * area >= MIN_AREA);
    const small = sorted.slice(big.length);
    if (small.length < 2) return sorted;
    const priced = small.filter((r) => r.return_pct !== null);
    const pricedWeight = priced.reduce((sum, r) => sum + r.weight, 0);
    big.push({
      ticker: `그 외 ${small.length}`,
      name: `그 외 ${small.length}종목`,
      weight: small.reduce((sum, r) => sum + r.weight, 0),
      return_pct: pricedWeight ? priced.reduce((s, r) => s + r.weight * r.return_pct, 0) / pricedWeight : null,
      contribution_pp: priced.length ? priced.reduce((s, r) => s + r.contribution_pp, 0) : null,
    });
    return big.sort((a, b) => b.weight - a.weight);
  }

  function color(value, cap) {
    if (value === null || value === undefined) return `rgb(${NEUTRAL})`;
    const share = Math.min(Math.abs(value) / cap, 1);
    const target = value > 0 ? UP : DOWN;
    return `rgb(${NEUTRAL.map((from, i) => Math.round(from + (target[i] - from) * share))})`;
  }

  function draw(container) {
    const { rows, map, detail, legend } = state.get(container);
    const width = map.clientWidth;
    const height = map.clientHeight;
    if (!width || !height) return;

    const items = group(rows, width * height);
    const moves = rows.map((r) => Math.abs(r.return_pct)).filter((v) => v > 0).sort((a, b) => a - b);
    const cap = Math.max(1, Math.round(moves[Math.floor(moves.length * 0.8)] || 1));
    legend.textContent =
      `칸 크기는 현재 비중, 색은 수익률입니다(초록 상승, 빨강 하락, ±${cap}% 이상은 가장 진하게). 칸을 누르면 자세히 보입니다.`;

    map.replaceChildren(
      ...layout(items, width, height).map(({ item, x, y, w, h }) => {
        const tile = el("button", undefined, "tile");
        tile.type = "button";
        const summary =
          `${item.name} · 비중 ${(item.weight * 100).toFixed(2)}% · 수익률 ${percent(item.return_pct)}` +
          ` · 기여도 ${percent(item.contribution_pp, "%p")}`;
        tile.title = summary;
        tile.setAttribute("aria-label", summary);
        Object.assign(tile.style, {
          left: `${x}px`,
          top: `${y}px`,
          width: `${w}px`,
          height: `${h}px`,
          background: color(item.return_pct, cap),
        });
        // 글자가 잘릴 칸에는 쓰지 않는다. 16px 기준 글자 폭은 약 11px이다.
        if (w >= item.ticker.length * 11 + 8 && h >= 24) {
          tile.append(el("strong", item.ticker));
          if (w >= 70 && h >= 46) tile.append(el("span", percent(item.return_pct)));
        }
        tile.addEventListener("click", () => {
          detail.textContent = summary;
          for (const other of map.children) other.classList.toggle("selected", other === tile);
        });
        return tile;
      }),
    );
  }

  function render(container, rows) {
    let current = state.get(container);
    if (!current) {
      current = {
        map: el("div", undefined, "heatmap"),
        detail: el("p", undefined, "heatmap-detail"),
        legend: el("p", undefined, "heatmap-legend"),
        width: 0,
      };
      current.detail.setAttribute("aria-live", "polite");
      container.replaceChildren(current.map, current.detail, current.legend);
      state.set(container, current);
      new ResizeObserver(() => {
        if (current.map.clientWidth !== current.width) {
          current.width = current.map.clientWidth;
          draw(container);
        }
      }).observe(current.map);
    }
    current.rows = rows;
    current.detail.textContent = "";
    draw(container);
  }

  return { render };
})();
