import {canEdit, canNavigate} from "./watch-state.mjs?v=19";
import {createIndex, searchStocks, parseWatchCodes} from "./stock-search.mjs?v=27";
import {showHealth} from "./health.mjs?v=27";
const healthPanel=document.getElementById("watch-health");
if(healthPanel) healthPanel.parentNode.ontoggle=()=>{if(healthPanel.parentNode.open)showHealth(healthPanel,true);};
(() => {
  const byId = id => document.getElementById(id);
  const bar = document.querySelector(".watchbar"), dialog = byId("watch-dialog");
  const chips = byId("watch-codes"), input = byId("watch-input"), form = byId("watch-form");
  const status = byId("watch-status"), error = byId("watch-error");
  const refresh = byId("refresh-quotes");
  let codes = [], saving = false, refreshing = false, epoch = 0;
  const names = JSON.parse(chips.dataset.names || "{}");
  const search = byId("watch-search"), results = byId("stock-results"), hint = byId("search-hint");
  const clear = byId("clear-search"), batch = byId("watch-batch"), toggle = byId("batch-toggle");
  let index = null, loading = false, limited = false;
  let matches = [], active = -1;

  async function loadDirectory() {
    if (loading || (index && !limited)) return;
    loading = true;
    try {
      const response = await fetch("/api/stock-directory", {cache:"no-store"});
      if (!response.ok) throw Error();
      const directory = await response.json();
      Object.assign(names, directory.names);
      index = createIndex(directory.names, directory.initials);
      limited = index.length <= 20 || index.some(stock => !stock.initials);
    } catch {
      index = createIndex(names, {});
      limited = true;
    } finally {
      loading = false;
      if (dialog.open) render();
    }
  }

  function appendMatches() {
    const start = results.childElementCount;
    for (let i = start; i < Math.min(start + 40, matches.length); i++) {
      const stock = matches[i], selected = codes.includes(stock.code);
      const option = document.createElement("div");
      option.id = "stock-option-" + i;
      option.setAttribute("role", "option");
      option.setAttribute("aria-selected", "false");
      option.setAttribute("aria-disabled", String(selected));
      const label = document.createElement("strong"), info = document.createElement("span");
      const action = document.createElement("b");
      label.textContent = stock.name;
      info.textContent = stock.code + (stock.initials ? " · " + stock.initials : "");
      action.textContent = selected ? "已选" : "＋ 加入";
      option.append(label, info, action);
      option.onmousedown = e => e.preventDefault();
      option.onclick = () => choose(stock);
      results.append(option);
    }
  }

  function showMatches() {
    const query = search.value.trim();
    active = -1;
    search.removeAttribute("aria-activedescendant");
    clear.hidden = !search.value;
    matches = query && index ? searchStocks(index, query) : [];
    results.replaceChildren();
    if (index && !matches.length && query) {
      // A partial offline directory should still allow the same codes as batch entry.
      try {
        const codesFromQuery = parseWatchCodes(query, []);
        if (codesFromQuery.length === 1 && !/[\s,;，；、]/.test(query)) {
          matches = [{code:codesFromQuery[0], name:"按代码添加 · 名称待补"}];
        }
      } catch {
        // Keep ordinary name and pinyin searches in the no-match state.
      }
    }
    results.hidden = !matches.length;
    search.setAttribute("aria-expanded", String(!results.hidden));
    if (matches.length) {
      appendMatches();
      results.scrollTop = 0;
    }
    const note = limited ? "本地目录不完整，可输入六位代码添加。" : "";
    if (!query) hint.textContent = note || "例如 茅台、GZMT、600519";
    else if (!index) hint.textContent = "正在加载本地股票目录…";
    else if (!matches.length) hint.textContent = "未找到匹配股票，请换个关键词。" + note;
    else hint.textContent = "匹配 " + matches.length + " 只 · ↑ ↓ 选择，回车加入";
  }

  function resetSearch() {
    search.value = "";
    showMatches();
    search.focus({preventScroll:true});
  }
  function choose(stock) {
    if (!stock || saving) return;
    if (codes.includes(stock.code)) {
      hint.textContent = stock.code + " 已在名单中。";
      return;
    }
    if (codes.length >= 100) {
      hint.textContent = "最多可添加 100 只，请先移除其他股票。";
      return;
    }
    codes.push(stock.code);
    error.textContent = search.value = "";
    render();
    chips.scrollTop = chips.scrollHeight;
    hint.textContent = "已加入 " + (names[stock.code] || stock.code) + " · 保存后生效";
    search.focus({preventScroll:true});
  }
  results.onscroll = () => {
    if (results.scrollTop + results.clientHeight >= results.scrollHeight - 50) appendMatches();
  };
  clear.onclick = resetSearch;
  search.oninput = showMatches;
  search.onkeydown = event => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === "Escape" && search.value) {
      event.preventDefault();
      resetSearch();
    } else if (event.key === "Enter") {
      event.preventDefault();
      choose(matches[Math.max(active, 0)]);
    } else if (matches.length && ["ArrowDown", "ArrowUp"].includes(event.key)) {
      event.preventDefault();
      if (active >= 0) results.children[active].setAttribute("aria-selected", "false");
      active = Math.max(0, Math.min(matches.length - 1, active + (event.key === "ArrowDown" ? 1 : -1)));
      if (active >= results.childElementCount) appendMatches();
      const option = results.children[active];
      option.setAttribute("aria-selected", "true");
      search.setAttribute("aria-activedescendant", option.id);
      option.scrollIntoView({block:"nearest"});
    }
  };
  function showBatch(open) {
    batch.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    toggle.textContent = open ? "收起批量添加" : "批量添加";
  }
  toggle.onclick = () => {
    if (batch.hidden) {
      resetSearch();
      showBatch(true);
      input.focus();
    } else {
      showBatch(false);
      search.focus();
    }
  };
  function render() {
    showMatches();
    byId("watch-size").textContent = codes.length;
    chips.replaceChildren();
    for (const code of codes) {
      const item = document.createElement("button");
      item.type = "button";
      const name = names[code] || "名称待补";
      const label = document.createElement("strong"), ticker = document.createElement("span");
      label.textContent = name;
      ticker.textContent = code;
      item.append(label, ticker, "×");
      item.setAttribute("aria-label", "移除 " + name + " " + code);
      item.onclick = () => { codes = codes.filter(x => x !== code); render(); };
      chips.append(item);
    }
    if (!codes.length) chips.textContent = "还没有自选股，请在上方添加。";
  }
  function add() {
    const before = codes.length;
    try {
      codes = parseWatchCodes(input.value, codes);
    } catch (err) {
      showBatch(true);
      byId("batch-error").textContent = err.message;
      input.setAttribute("aria-invalid", "true");
      input.focus();
      return false;
    }
    const pasted = input.value.trim();
    error.textContent = input.value = "";
    render();
    if (pasted) {
      chips.scrollTop = chips.scrollHeight;
      hint.textContent = codes.length > before ?
        "新增 " + (codes.length - before) + " 只 · 保存后生效" : "这些股票已在名单中。";
    }
    return true;
  }
  function clearBatchError() {
    byId("batch-error").textContent = "";
    input.removeAttribute("aria-invalid");
  }
  input.oninput = clearBatchError;
  byId("edit-watch").onclick = () => {
    if (!canEdit({saving})) return;
    epoch++;
    form.reset();
    clearBatchError();
    showBatch(false);
    codes = JSON.parse(chips.dataset.codes);
    error.textContent = "";
    render();
    dialog.showModal();
    chips.scrollTop = 0;
    loadDirectory();
  };
  byId("watch-close").onclick = byId("watch-cancel").onclick = () => dialog.close();
  byId("watch-add").onclick = add;
  byId("watch-clear").onclick = () => { codes = []; render(); };

  async function post(path, body) {
    const res = await fetch("/api/watchlist" + path, {method:"POST", redirect:"error",
      headers: {"Content-Type":"application/json", "X-QuantPact":document.querySelector('meta[name="watch-token"]').content},
      body: JSON.stringify(body)}).catch(() => { throw Error("未能连接工作台，请检查本机服务。"); });
    const data = await res.json();
    if (!res.ok) throw Error(typeof data.detail === "string" ? data.detail : "操作失败，请刷新后重试。");
    return data;
  }
  const mayLeave = (revision, ticket) => canNavigate({
    requestedRevision:revision, currentRevision:bar.dataset.revision,
    dialogOpen:dialog.open, dirty:ticket !== epoch, saving
  });
  async function update(revision, afterSave=false) {
    if (refreshing) return;
    const ticket = ++epoch;
    refreshing = true;
    status.textContent = "正在获取自选日线，仍可管理名单。";
    refresh.disabled = true;
    try {
      await post("/refresh", {revision});
      if (mayLeave(revision,ticket)) location.assign("/?pool=watch");
    } catch (e) {
      if (mayLeave(revision,ticket))
        status.textContent = (afterSave ? "名单已保存，行情待更新。" : "") + e.message;
    } finally {
      refreshing = false;
      refresh.disabled = false;
    }
  }
  refresh.onclick = () => update(bar.dataset.revision);
  dialog.addEventListener("cancel",e=>{ if (saving) e.preventDefault(); });
  form.onsubmit = async e => {
    e.preventDefault();
    if (saving) return;
    if (!add()) return;
    if (codes.length === 0 && Number(bar.dataset.size) && !confirm("确定移除全部自选股吗？")) return;
    saving = true;
    epoch++;
    const automatic = byId("watch-auto").checked;
    form.inert = true;
    try {
      error.textContent = "正在保存名单…";
      const result = await post("", {revision:bar.dataset.revision,codes:codes.join(" "),automatic});
      bar.dataset.revision = result.revision;
      bar.dataset.size = result.size;
      chips.dataset.codes = JSON.stringify(codes);
      byId("watch-auto").defaultChecked = automatic;
      dialog.close();
      if (result.needs_refresh && !refreshing) {
        const onSample = new URL(location.href).searchParams.get("pool") === "sample";
        // The saved list is already authoritative, even if the refresh fails.
        bar.querySelector(".switch b").textContent = result.size;
        byId("edit-watch").textContent = "管理自选股";
        if (!onSample) {
          refresh.hidden = false;
          document.querySelectorAll("[data-panel],.trial-info,.empty,.toolbar,header nav").forEach(el=>el.hidden=true);
        }
        void update(result.revision,true);
      } else location.assign("/?pool=watch");
    } catch (e) {
      error.textContent = e.message + " 输入已保留，请核对名单后再操作。";
    } finally {
      form.inert = false;
      saving = false;
    }
  };
  async function check() {
    if (saving || refreshing || dialog.open || document.hidden) return;
    const ticket = ++epoch, revision = bar.dataset.revision;
    try {
      const res = await fetch("/api/watchlist/version",{cache:"no-store"});
      if (res.ok && (await res.json()).version !== bar.dataset.version && mayLeave(revision,ticket)) {
        if (new URL(location.href).searchParams.get("pool")==="sample") location.reload();
        else location.replace("/?pool=watch" + location.hash);
      }
    } catch {
      if (mayLeave(revision,ticket)) status.textContent = "本地服务暂时无法连接，请检查工作台进程。";
    }
  }
  setInterval(check, 15000);
  document.addEventListener("visibilitychange",check);
})();
