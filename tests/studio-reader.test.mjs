import test from "node:test";
import assert from "node:assert/strict";
import { citationKeys, explain, refsHint, resolveText } from "../src/quantpact/static/studio-reader.mjs";

const doc = {
  title: "样本 {{count}}",
  theme: "clean",
  blocks: [
    { kind: "paragraph", text: "{{count}} 与 {{other}}" },
    { kind: "table", chart: "a", hide: [1], caption: "{{count}}" },
  ],
};
const source = {
  refs: { count: { display: "三只" } },
  charts: { a: { title: "样本", rows: [["甲", 2], ["乙", 1]] } },
};

test("the editor counts repeated references and retains unresolved positions", () => {
  assert.deepEqual(citationKeys(doc), ["count", "count", "other", "count"]);
  assert.equal(resolveText(doc.blocks[0].text, source), "三只 与 〔需重新引用〕");
  assert.match(refsHint({ dates: ["今天"], denominator: 0 }), /分母 0/);
});

test("each comparison side uses its own references and hides excluded table rows", () => {
  const lines = explain(doc, source);
  assert.equal(lines[1], "样本 三只");
  assert.equal(lines[2], "正文 · 三只 与 需重新引用");
  assert.equal(lines[3], "表格 · 主题色 · 样本 · 三只 · 甲 2");
  assert.equal(explain(doc, { ...source, refs: {} })[1], "样本 需重新引用");
});

test("citation details preserve a zero numerator and the actual denominator", () => {
  const hint = refsHint({ dates: ["前日", "当日"], numerator: 0, denominator: 12 });
  assert.match(hint, /前日 至 当日 · 分子 0 · 分母 12/);
  assert.doesNotMatch(refsHint({ dates: ["当日"], denominator: 8 }), /分子/);
});
