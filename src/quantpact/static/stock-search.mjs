const normalize = text => text.normalize("NFKC").replace(/\s+/g, "").toUpperCase();

export function createIndex(names, initials) {
  return Object.keys(names).sort().map(code => ({
    code, name: names[code], initials: initials[code] || "",
    number: code.slice(0, 6), label: normalize(names[code]),
  }));
}

function orderedMatch(value, query) {
  let start = 0;
  for (const ch of query) {
    const pos = value.indexOf(ch, start);
    if (pos < 0) return false;
    start = pos + 1;
  }
  return true;
}

export function searchStocks(index, text) {
  const query = normalize(text);
  if (!query) return [];
  const ticker = /^(?:(SH|SZ)\.?)?(\d{1,6})(?:\.?(SH|SZ))?$/.exec(query);
  if (ticker && ticker[1] && ticker[3]) return [];
  const market = ticker && (ticker[1] || ticker[3]);
  const term = ticker ? ticker[2] : query;
  const groups = [[], [], [], []];
  for (const stock of index) {
    if (market && !stock.code.endsWith(market)) continue;
    const values = ticker ? [stock.number] : [stock.label, stock.initials];
    if (values.includes(term)) groups[0].push(stock);
    else if (values.some(value => value.startsWith(term))) groups[1].push(stock);
    else if (values.some(value => value.includes(term))) groups[2].push(stock);
    else if (!ticker && term.length > 1 && values.some(value => orderedMatch(value, term))) {
      groups[3].push(stock);
    }
  }
  return groups.flat();
}

// Match watchlist.parse and market_rules.exchange before changing the draft list.
// Saving still validates the complete list on the server.
export function parseWatchCodes(text, current) {
  const codes = new Set(current);
  for (const item of text.trim().toUpperCase().split(/[\s,;，；、]+/).filter(Boolean)) {
    const match = /^(?:(SH|SZ)\.?)?(\d{6})(?:\.?(SH|SZ))?$/.exec(item);
    if (!match || (match[1] && match[3])) {
      throw Error("请输入六位沪深 A 股代码，例如 600519 或 000001.SZ。");
    }
    const [, prefix, number, suffix] = match;
    const market = /^(600|601|603|605|688|689)/.test(number) ? "SH" :
      /^(000|001|002|003|300|301)/.test(number) ? "SZ" : null;
    if (!market) throw Error(number + " 不在支持的沪深 A 股代码范围内。");
    if ((prefix || suffix || market) !== market) {
      throw Error(item + " 的市场有误，请核对是否为 " + number + "." + market + "。");
    }
    codes.add(number + "." + market);
    if (codes.size > 100) throw Error("最多可添加 100 只。");
  }
  return [...codes];
}
