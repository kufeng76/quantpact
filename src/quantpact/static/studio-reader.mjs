// Read-only projections of one article. Comparison sides may have different source batches.
export const node = (tag, text = "", cls = "") => {
  const n = document.createElement(tag);
  n.className = cls;
  n.textContent = text;
  return n;
};
export const tags = /\{\{([^{}]+)\}\}/g;
export const labels = {
  context: "市场背景",
  next: "下次观察",
  intro: "导语",
  answer: "主要发现",
  support: "研究依据",
  check: "对照",
  limit: "范围说明",
  notes: "作者观察",
  ending: "结语",
  heading: "小标题",
  paragraph: "正文",
  quote: "引文",
  chart: "图表",
  table: "表格",
};
export const media = (b) => ["chart", "table"].includes(b.kind);

export const refsHint = (f) =>
  f
    ? [
        f.scope,
        f.formula,
        f.dates.join(" 至 "),
        f.numerator != null ? "分子 " + f.numerator : "",
        f.denominator != null ? "分母 " + f.denominator : "",
        f.source,
      ]
        .filter(Boolean)
        .join(" · ")
    : "请重新引用";

export function citationKeys(doc) {
  return Array.from(JSON.stringify(doc).matchAll(tags), (m) => m[1]);
}

export function resolveText(text, seed, missing = "〔需重新引用〕") {
  return (text || "").replace(tags, (_, key) => seed.refs[key]?.display ?? missing);
}

export function readerPage(doc, seed, day) {
  const expand = (text) => resolveText(text, seed);
  const paper = node("article", "", "st-article " + doc.theme);
  paper.append(
    node("h2", expand(doc.title) || "未命名文章"),
    node("small", day + "   /   每日市场观察 · 私人审校"),
  );
  for (const b of doc.blocks) {
    if (media(b)) {
      const c = seed.charts[b.chart];
      if (!c) continue;
      const fig = node("figure");
      fig.append(node("b", expand(b.text) || c.title));
      if (c.values && b.kind === "chart") {
        const max = Math.max(0.00001, ...c.values.flat().map(Math.abs));
        c.rows.forEach((row, j) => {
          if (b.hide?.includes(j)) return;
          const line = node("div", "", "st-bar-row");
          line.append(node("small", row[0]));
          c.values[j].forEach((v, k) => {
            if (v == null) {
              line.append(node("span", "—"));
              return;
            }
            const track = node("div", "", "st-track"),
              bar = node("i");
            const w = (50 * Math.abs(v)) / max;
            bar.style.width = w + "%";
            bar.style.left = (v < 0 ? 50 - w : 50) + "%";
            bar.style.background =
              { red: "#bd544d", green: "#177b70", blue: "#345fa5" }[b.color] || "var(--tone)";
            bar.style.opacity = k === 0 && c.values[j].length > 1 ? ".48" : "1";
            track.append(bar);
            line.append(track, node("span", c.headers[k + 1] + " " + row[k + 1]));
          });
          fig.append(line);
        });
      }
      const table = node("table");
      for (const [j, row] of [c.headers, ...c.rows].entries()) {
        if (j && b.hide?.includes(j - 1)) continue;
        const tr = node("tr");
        tr.append(...row.map((x) => node(j ? "td" : "th", x)));
        table.append(tr);
      }
      const wrap = node("div", "", "st-table");
      wrap.append(table);
      if (c.values && b.kind === "chart") {
        const d = node("details");
        d.append(node("summary", "查看数据表"), wrap);
        fig.append(d);
      } else fig.append(wrap);
      fig.append(node("small", expand(b.caption) || c.caption));
      paper.append(fig);
    } else if (b.text)
      paper.append(node({ heading: "h3", quote: "blockquote" }[b.kind] || "p", expand(b.text)));
  }
  paper.append(node("small", "Tushare Pro daily · 沪深 A 股实际日线样本。图表以审校预览为准。"));
  return paper;
}

export function explain(d, sourceSeed) {
  const resolve = (text) => resolveText(text, sourceSeed, "需重新引用");
  const theme = { clean: "简洁财经", ink: "深度研究", light: "轻量阅读" };
  const colors = { auto: "主题色", red: "枣红", green: "青绿", blue: "深蓝" };
  return [
    theme[d.theme],
    resolve(d.title),
    ...d.blocks.map((b) => {
      if (!media(b)) return labels[b.kind] + " · " + resolve(b.text);
      const graph = sourceSeed.charts[b.chart];
      const rows = graph?.rows.filter((_, j) => !b.hide?.includes(j)) || [];
      return [
        labels[b.kind],
        colors[b.color || "auto"],
        resolve(b.text) || graph?.title,
        resolve(b.caption) || graph?.caption,
        rows.map((row) => row.join(" ")).join("\n"),
      ].join(" · ");
    }),
    "私人取舍 · " + (d.memo || "未填写"),
  ];
}
