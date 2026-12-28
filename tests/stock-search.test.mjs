import test from "node:test";
import assert from "node:assert/strict";
import {createIndex, searchStocks, parseWatchCodes} from "../src/quantpact/static/stock-search.mjs";

const index = createIndex({
  "600519.SH":"贵州茅台", "000001.SZ":"平安银行", "601318.SH":"中国平安",
  "000002.SZ":"万科A", "600001.SH":"测试", "600111.SH":"测试股份"
}, {
  "600519.SH":"GZMT", "000001.SZ":"PAYH", "601318.SH":"ZGPA", "000002.SZ":"WKA"
});
const find = query => searchStocks(index, query).map(item => item.code);

test("short name, initials, fragments and ordered abbreviation", () => {
  for (const input of ["贵州茅台","茅台","贵茅","gzmt","GzM","z m","ＧＺＭＴ","519","600519.SH","sh600519"]) {
    assert.deepEqual(find(input), ["600519.SH"], input);
  }
  assert.deepEqual(find("万科a"), ["000002.SZ"]);
  assert.deepEqual(find("000001.SH"), []);
  assert.deepEqual(find("SZ000001.SH"), []);
  assert.deepEqual(find("000001"), ["000001.SZ"]);
});
test("rank exact and prefix matches first without losing other results", () => {
  assert.deepEqual(find("平安"), ["000001.SZ","601318.SH"]);
  assert.deepEqual(find("pa"), ["000001.SZ","601318.SH"]);
  assert.deepEqual(find("测试"), ["600001.SH","600111.SH"]);
  assert.deepEqual(find("600"), ["600001.SH","600111.SH","600519.SH"]);
  for (const input of ["", "   ", "[]", "987654"]) assert.deepEqual(find(input), []);
});

test("validate batch before changing selection, deduplicate across markets and formats", () => {
  const old = ["600519.SH"];
  assert.deepEqual(parseWatchCodes("SH600519，000001.SZ；sz.300750 689001", old),
    [...old, "000001.SZ", "300750.SZ", "689001.SH"]);
  for (const bad of ["600519.SZ", "000001.SH", "900000", "SH600519.SH", "12345", "abc"]) {
    assert.throws(() => parseWatchCodes("300750 " + bad, old));
  }
  assert.deepEqual(old, ["600519.SH"]);
  const full = Array.from({length:100}, (_, i) => (600000+i) + ".SH");
  assert.deepEqual(parseWatchCodes("600001", full), full);
  assert.throws(() => parseWatchCodes("000001", full), /100/);
});
