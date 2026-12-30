import { meetingDesk } from "./studio-meeting.mjs?v=32f";
import { memoryDesk } from "./studio-memory.mjs?v=32e";
import { managePreferences, reviewDesk } from "./studio-review.mjs?v=31e";
import { singleWriter } from "./review.mjs?v=20";
import {
  citationKeys, explain, labels, media, node, readerPage, refsHint, resolveText, tags,
} from "./studio-reader.mjs?v=31d";

// Authoring state belongs to one saved document. The server owns quotes, charts and export.
const el = (key) => document.getElementById("st-" + key);
const button = (name, fn, cls = "") => {
  const b = node("button", name, cls);
  b.type = "button";
  b.onclick = fn;
  return b;
};
const copy = (x) => structuredClone(x);
const fields = ["mode", "cut", "group", "band", "angle"];
const topics = { volume: "成交结构", board: "板块贡献", history: "此前上涨次数", breadth: "上涨持续性" };

function dropdown(options, selected, onchange, name) {
  const s = node("select");
  s.setAttribute("aria-label", name);
  for (const [k, v] of Object.entries(options)) s.add(new Option(v, k, false, selected === k));
  s.onchange = () => onchange(s.value);
  return s;
}

export function mountStudio({ post, day, digest, legacyDirty, observe }) {
  const root = document.getElementById("studio"),
    old = document.getElementById("legacy-editor");
  const grid = root.querySelector(".st-grid"),
    dialog = el("dialog"),
    panel = el("panel");
  const api = (name, p = {}) => post("studio/" + name, p);
  const topic = () => el("topic").value;
  const narrow = () => matchMedia("(max-width: 820px)").matches;
  const status = (msg, error = false) => {
    el("status").classList.toggle("error", error);
    el("status").textContent = msg;
  };
  const report = (e) => {
    status(e.message, true);
    if (dialog.open) panel.prepend(node("p", e.message, "st-alert"));
  };
  const run =
    (fn) =>
    async (...args) => {
      try {
        return await fn(...args);
      } catch (e) {
        report(e);
      }
    };
  const on = (key, fn) => (el(key).onclick = run(fn));
  function modal(title) {
    panel.replaceChildren();
    el("dialog-title").textContent = title;
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
  }
  on("close", () => dialog.close());
  on("meeting", meetingDesk({api, modal, panel, button, run}));
  on("memory", memoryDesk({api, modal, panel, button, run}));
  let seed,
    doc,
    undo = [],
    redo = [],
    recent = [],
    tab = "refs",
    active = 0,
    caret,
    edited = false,
    busy = false;
  let alarm,
    revision = 0,
    grouping,
    review = null,
    frame,
    broken = false;
  const activeStudio = () => (!old.hidden ? false : !!root);
  const source = () => ({ id: seed.id, topic: seed.topic, version: seed.version });
  const expand = (text) => resolveText(text, seed);
  const textAt = (i) => (i < 0 ? doc.title : doc.blocks[i]?.text || "");
  const setText = (i, v) => {
    if (i < 0) doc.title = v;
    else doc.blocks[i].text = v;
  };
  const invalidate = () => {
    review = null;
    revision++;
    edited = true;
    status("待保存");
    clearTimeout(alarm);
    alarm = setTimeout(run(flush), 600);
  };
  function change(fn, key = null, redraw = true) {
    if (busy || !doc) return;
    if (!key || key !== grouping) {
      undo.push(copy(doc));
      if (undo.length > 70) undo.shift();
    }
    grouping = key;
    redo = [];
    fn();
    invalidate();
    if (redraw) paint();
    else refresh();
  }
  function rollback(a, b) {
    if (!a.length || busy) return;
    b.push(doc);
    doc = a.pop();
    grouping = null;
    invalidate();
    paint();
  }
  root.addEventListener("keydown", (e) => {
    if (
      dialog.open ||
      e.isComposing ||
      !e.target.closest(".st-text") ||
      !(e.metaKey || e.ctrlKey) ||
      e.key.toLowerCase() !== "z"
    )
      return;
    e.preventDefault();
    el(e.shiftKey ? "redo" : "undo").click();
    focus(active);
  });
  on("undo", () => rollback(undo, redo));
  on("redo", () => rollback(redo, undo));
  async function drain() {
    if (broken) throw Error("保存未确认，请保留文字，重试或另存副本");
    while (edited) {
      clearTimeout(alarm);
      const rev = revision,
        payload = { ...source(), doc: copy(doc) };
      const start = performance.now();
      try {
        let row;
        for (let n = 0; ; n++) {
          try {
            row = await api("save", payload);
            break;
          } catch (e) {
            if (e.copy) {
              seed.id = e.copy;
              seed.version = e.version;
              if (revision === rev) {
                edited = false;
                el("retry").hidden = true;
                status("已另存为冲突副本 · 请从我的文章对比原稿");
              }
              break;
            }
            if (n >= 3 || !e.message.includes("正忙")) throw e;
            await new Promise((resolve) => setTimeout(resolve, 150 * (n + 1)));
          }
        }
        if (!row) continue;
        observe("browser_save", "confirmed", start);
        seed.version = row.version;
        if (rev === revision) {
          edited = false;
          grouping = null;
          el("retry").hidden = true;
          status("已保存 · v" + row.version);
        }
      } catch (e) {
        broken = true;
        el("retry").hidden = false;
        throw e;
      }
    }
  }
  const flush = singleWriter(drain);
  on("retry", async () => {
    broken = false;
    await flush();
  });
  window.addEventListener("beforeunload", (e) => {
    if (edited) {
      e.preventDefault();
      e.returnValue = true;
    }
  });
  function openSeed(data) {
    seed = data;
    doc = copy(data.current);
    active = 0;
    undo = [];
    redo = [];
    recent = [];
    caret = null;
    review = null;
    revision++;
    edited = false;
    grouping = null;
    broken = false;
    el("retry").hidden = true;
    el("topic").value = seed.topic;
    el("shell").hidden = false;
    el("import").hidden = !data.legacy;
    el("context").textContent = [seed.summary, seed.warning].filter(Boolean).join(" ");
    showPreferences(seed.preferences);
    for (const k of fields) el(k).value = doc[k] || "";
    el("volume").hidden = el("group-wrap").hidden = seed.topic !== "volume";
    el("history").hidden = seed.topic !== "history";
    el("search").value = "";
    el("scope").value = "topic";
    tab = "refs";
    status(seed.version ? "已恢复 · v" + seed.version : "新稿 · 编辑后自动保存");
    if (doc.basis !== seed.doc.basis) status("依据已变 · 请对比新初稿");
    paint();
  }
  function syncActions() {
    for (const key of ["keep", "versions", "focus", "review", "plan"]) el(key).disabled = busy || !seed;
    for (const key of ["library", "legacy", "reopen", "preferences"]) el(key).disabled = busy;
    el("shell").setAttribute("aria-busy", String(busy));
  }
  syncActions();
  async function locked(fn) {
    if (busy) throw Error("上次操作仍在进行，请稍候");
    busy = true;
    syncActions();
    el("shell").inert = true;
    try {
      return await fn();
    } finally {
      busy = false;
      syncActions();
      el("shell").inert = false;
    }
  }
  async function select(key, options = {}, uid = "") {
    if (!key) return;
    try {
      await locked(async () => {
        await flush();
        el("reopen").hidden = true;
        status("正在核对选题…");
        if (!uid && !options.legacy && !options.new) {
          const list = await api("library");
          const latest = list.articles.find(
            (x) => x.digest === digest && x.day === day && x.topic === key && x.reason !== "conflict",
          );
          if (latest) uid = latest.id;
        }
        const result = await api("open", { topic: key, id: uid, ...options });
        openSeed(result);
        if (options.legacy) {
          invalidate();
          await flush();
        }
        if (
          uid &&
          Object.keys(options).some(
            (k) => fields.includes(k) && options[k] !== undefined && options[k] !== doc[k],
          )
        ) {
          for (const k of fields) if (options[k]) el(k).value = options[k];
          status("已打开原稿 · 请对比新口径");
          await compareNew();
        }
      });
    } catch (e) {
      if (seed) el("topic").value = seed.topic;
      else {
        el("reopen").hidden = false;
        on("reopen", () => select(key, options, uid));
      }
      report(e);
    }
  }
  el("topic").onchange = () => select(topic());
  const reload = () => {
    if (location.hash !== "#write" || !activeStudio()) {
      closeDrawer(false);
      document.body.classList.remove("st-focus");
      el("focus").textContent = "专注写作";
      return;
    }
    if (!seed && !busy) {
      const params = new URLSearchParams(location.search),
        key = params.get("topic");
      select(Object.hasOwn(topics, key) ? key : topic(), {}, params.get("article") || "");
    }
  };
  window.addEventListener("hashchange", reload);
  on("legacy", async () => {
    await flush();
    if (legacyDirty()) throw Error("请等旧版保存完成");
    if (document.body.classList.contains("st-focus")) el("focus").click();
    old.hidden = !old.hidden;
    el("legacy").textContent = old.hidden ? "旧版编辑器" : "返回分段编辑";
    el("shell").hidden = !old.hidden || !seed;
    root.classList.toggle("st-legacy", !old.hidden);
    if (old.hidden) {
      reload();
      if (seed) el("import").hidden = !(await post("restore", { topic: seed.topic })).current;
    }
  });
  on("import", async () => {
    if (!legacyDirty()) await select(topic(), { legacy: true });
  });
  function showPreferences(items) {
    const area = el("preferences-note");
    area.replaceChildren();
    if (items.length) area.append(node("small","新稿偏好 · 不改动已保存的文章"));
    for (const pref of items) area.append(node("p", pref.effect + "　" + pref.text));
  }
  on("preferences", async () => {
    const data = await locked(() => api("preferences"));
    modal("偏好与问题");
    managePreferences(panel, data, async (revision, payload) => {
      const next = await locked(() => api("preference", {revision, payload}));
      showPreferences(next.items.filter(i => next.active.includes(i.seq))
        .map(i => ({effect:next.actions[i.effect], text:i.text})));
      return next;
    }, run);
  });
  on("plan", async () => {
    if (!seed || busy) return;
    const settings = await locked(() => api("preferences"));
    modal("选题策划");
    const current = seed;
    const list = node("div");
    const notice = node("p", "按同一批行情比较选题。新建时保留已有文章。");
    panel.append(notice);
    const active = settings.items.filter(i => settings.active.includes(i.seq));
    if (active.length) {
      panel.append(node("h3","新稿沿用的偏好"));
      for (const i of active) panel.append(node("p",settings.actions[i.effect]+"　"+i.text));
    }
    const questions = settings.items.filter(i => i.kind === "question" && i.status === "open");
    if (questions.length) {
      const more = node("details");
      more.append(node("summary", "待研究问题 · " + questions.length));
      for (const q of questions) more.append(node("p", q.text));
      panel.append(more);
    }
    function renderPlans(selected) {
      list.replaceChildren();
      for (const [index, plan] of current.plans.entries()) {
        const card = node("section", "", "st-plan-card");
        const label = [
          topics[plan.topic], index === 0 ? "工作台首选" : "", plan.topic === selected ? "本机模型推荐" : "",
        ].filter(Boolean).join(" · ");
        card.append(node("small", label), node("h3", plan.question), node("p", plan.claim));
        for (const [name, text] of [["选题理由", plan.reason], ["反向核对", plan.counter], ["阅读收获", plan.takeaway]]) {
          const row = node("p");
          row.append(node("strong", name + "　"), document.createTextNode(text));
          card.append(row);
        }
        card.append(button("按此题新建", run(async () => {
          dialog.close();
          await locked(async () => {
            await flush();
            const next = await api("open", {topic: plan.topic, new: true});
            openSeed(next);
            invalidate();
            await flush();
          });
        }), "st-primary"));
        list.append(card);
      }
    }
    renderPlans();
    if (root.dataset.local === "1" && seed.plans.length > 1) {
      const ask = button("请本机模型选题", async () => {
        ask.disabled = true;
        notice.textContent = "本机模型正在比较选题…";
        try {
          const result = await api("choose", {model_id: root.dataset.model});
          if (current !== seed || !panel.contains(ask)) return;
          renderPlans(result.topic);
          notice.textContent = "本机模型推荐「" + topics[result.topic] + "」，请核对依据后选择。";
        } catch (e) {
          notice.textContent = e.message;
        } finally {
          ask.disabled = false;
        }
      });
      panel.append(ask, node("small", "仅点击后向本机 " + root.dataset.model + " 提交候选问题与统计摘要，请先确认使用许可。"));
    }
    panel.append(list);
  });
  on("titles", () => {
    modal("选择备选标题");
    for (const [i,t] of seed.titles.entries()) {
      if (seed.planned) panel.append(node("small", ["数据发现", "读者疑问", "观察视角"][i]));
      panel.append(
        button(
          expand(t),
          () => {
            dialog.close();
            change(() => (doc.title = t));
          },
          "st-item",
        ),
      );
    }
  });
  on("focus", () => {
    const f = document.body.classList.toggle("st-focus");
    el("focus").textContent = f ? "退出专注" : "专注写作";
  });
  const drawer = () => matchMedia("(max-width: 1150px)").matches;
  let openDrawer = null, opener;
  const backdrop = el("backdrop");
  function closeDrawer(restore = true) {
    if (!openDrawer) return;
    grid.classList.remove("show-materials", "show-reader");
    backdrop.hidden = true;
    for (const sibling of document.querySelectorAll("[data-st-inert]")) {
      sibling.inert = false;
      delete sibling.dataset.stInert;
    }
    openDrawer = null;
    if (restore) opener?.focus({preventScroll:true});
  }
  function showDrawer(kind) {
    if (openDrawer === kind) return;
    closeDrawer(false);
    openDrawer = kind;
    opener = document.activeElement;
    grid.classList.add("show-" + kind);
    backdrop.hidden = false;
    const side = el(kind === "materials" ? "assets" : "preview");
    // Keep pointer and keyboard input in the sheet until it is dismissed.
    for (let child = side; child !== document.body; child = child.parentElement) {
      for (const sibling of child.parentElement.children) {
        if (sibling === child || sibling === backdrop || sibling === dialog || sibling.inert) continue;
        sibling.dataset.stInert = "";
        sibling.inert = true;
      }
    }
    el(kind === "materials" ? "dismiss" : "close-preview").focus({preventScroll:true});
  }
  backdrop.onclick = () => closeDrawer();
  window.addEventListener("keydown", (e) => {
    if (openDrawer && e.key === "Escape" && !dialog.open && !e.isComposing) closeDrawer();
  });
  window.addEventListener("resize", () => {
    if ((openDrawer === "materials" && !drawer()) || (openDrawer === "reader" && !narrow())) closeDrawer();
  });
  function assets(force) {
    grid.classList.remove("wide");
    el("size").textContent = "桌面";
    if (document.body.classList.contains("st-focus")) el("focus").click();
    if (drawer()) showDrawer("materials");
    else if (force) grid.classList.remove("no-materials");
    else grid.classList.toggle("no-materials");
  }
  on("dismiss", () => closeDrawer());
  on("left", () => assets());
  on("right", () => {
    if (document.body.classList.contains("st-focus")) el("focus").click();
    if (narrow()) showDrawer("reader");
    else grid.classList.toggle("no-reader");
  });
  on("close-preview", () => {
    if (narrow()) closeDrawer();
    else grid.classList.add("no-reader");
  });
  on("size", () => {
    grid.classList.toggle("wide");
    el("size").textContent = grid.classList.contains("wide") ? "手机" : "桌面";
  });
  el("theme").onchange = () => change(() => (doc.theme = el("theme").value));
  el("memo").oninput = () => change(() => (doc.memo = el("memo").value), "memo", false);
  function showTab(name) {
    tab = name;
    assets(true);
    materials();
  }
  on("cite", () => {
    showTab("refs");
    el("search").focus();
  });
  for (const b of el("tabs").children) b.onclick = () => showTab(b.dataset.tab);
  el("search").oninput = () => materials();
  el("scope").onchange = () => materials();
  function materials() {
    if (!seed) return;
    const area = el("materials");
    area.replaceChildren();
    for (const b of el("tabs").children) b.setAttribute("aria-pressed", String(b.dataset.tab === tab));
    el("search-box").hidden = tab !== "refs";
    if (tab === "outline") {
      doc.blocks.forEach((b, i) =>
        area.append(
          button(
            i +
              1 +
              "  " +
              (expand(b.text) || seed.charts[b.chart]?.title || labels[b.role] || labels[b.kind]),
            () => {
              closeDrawer(false);
              focus(i);
            },
            "st-item",
          ),
        ),
      );
    } else if (tab === "evidence") {
      for (const proof of seed.evidence) {
        area.append(node("small", proof.title || labels[proof.role] || "对照"), node("p", proof.text));
        if (proof.keys.length)
          area.append(
            button("查看相关指标", () => {
              const ids = new Set(proof.keys);
              tab = "refs";
              el("search").value = "";
              el("scope").value = "all";
              materials();
              for (const b of area.children) b.hidden = !ids.has(b.dataset.key);
            }),
          );
      }
      area.append(node("h3", "前期留题"), node("p", seed.previous.join("\n") || "暂无可复核的留题"));
    } else if (tab === "charts") {
      for (const [id, c] of Object.entries(seed.charts)) {
        area.append(button(c.title, () => add({ kind: "chart", chart: id }), "st-item"));
      }
      area.append(button("插入研究表格", () => add({ kind: "table", chart: "table" }), "st-item"));
    } else {
      const q = el("search").value.trim().toLowerCase(),
        scope = el("scope").value;
      const related = seed.evidence.find((e) => e.role === doc.blocks[active]?.role)?.keys || [];
      const keys =
        scope === "recent"
          ? recent
          : scope === "used"
            ? citationKeys(doc)
            : scope === "topic" && !q
              ? [...related, ...seed.relevant]
              : Object.keys(seed.refs);
      const shown = new Set();
      for (const k of keys) {
        const f = seed.refs[k];
        if (!f || shown.has(k) || (!q && scope !== "used" && k.startsWith("outline."))) continue;
        if (q && !(refsHint(f) + f.display).toLowerCase().includes(q)) continue;
        shown.add(k);
        const b = button("", () => insert(k), "st-ref");
        b.append(node("small", f.scope), node("span", f.formula), node("b", f.display));
        b.dataset.key = k;
        b.title = refsHint(f);
        if (f.denominator != null) {
          const numerator = f.numerator == null ? "" : "分子 " + f.numerator + " · ";
          b.append(node("small", numerator + "分母 " + f.denominator));
        }
        area.append(b);
      }
      if (!shown.size) area.append(node("p", "暂无匹配项，试试其他关键词。"));
    }
  }
  function add(b) {
    closeDrawer(false);
    change(() => {
      doc.blocks.splice(++active, 0, b);
    });
    focus(active);
  }
  on("add", () => add({ kind: "paragraph", text: "" }));
  on("heading", () => add({ kind: "heading", text: "" }));
  function focus(i) {
    const n = i < 0 ? el("title") : el("blocks").children[i];
    n?.scrollIntoView({ block: "nearest" });
    const field = n?.querySelector("[contenteditable]");
    if (field) {
      field.focus();
      const r = new Range();
      r.selectNodeContents(field);
      r.collapse(false);
      window.getSelection().removeAllRanges();
      window.getSelection().addRange(r);
    }
    active = i;
    caret = null;
  }
  function insert(key) {
    let i = active;
    if (i >= 0 && doc.blocks[i] && media(doc.blocks[i])) {
      add({ kind: "paragraph", text: "" });
      i = active;
    }
    const raw = textAt(i),
      { start, end } = caret?.i === i ? caret : { start: raw.length, end: raw.length };
    const ref = "{{" + key + "}}";
    recent = [key, ...recent.filter((k) => k !== key)].slice(0, 24);
    change(() => setText(i, raw.slice(0, start) + ref + raw.slice(end)));
    closeDrawer(false);
    focus(i);
    const n = (i < 0 ? el("title") : el("blocks").children[i]).querySelector("[contenteditable]");
    const chip = [...n.querySelectorAll(".st-chip")].find((t) => offset(n, t, 0) === start);
    if (chip) {
      const range = new Range();
      range.setStartAfter(chip);
      range.collapse(true);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
    }
    caret = { i, start: start + ref.length, end: start + ref.length };
  }
  function rawText(n) {
    if (n.nodeType === 3) return n.data;
    if (n.dataset?.key) return "{{" + n.dataset.key + "}}";
    if (n.tagName === "BR") return "\n";
    return Array.from(n.childNodes, rawText).join("");
  }
  function offset(n, target, pos) {
    const range = new Range();
    range.setStart(n, 0);
    if (target.dataset?.key) range.setEndBefore(target);
    else range.setEnd(target, pos);
    return rawText(range.cloneContents()).length;
  }
  function remember(n, i) {
    const s = getSelection();
    if (s.rangeCount && n.contains(s.anchorNode) && n.contains(s.focusNode)) {
      const r = s.getRangeAt(0);
      caret = {
        i,
        start: offset(n, r.startContainer, r.startOffset),
        end: offset(n, r.endContainer, r.endOffset),
      };
    }
  }
  function editable(i, placeholder) {
    const area = node("div", "", "st-text");
    area.contentEditable = "true";
    area.role = "textbox";
    area.setAttribute("aria-label", placeholder);
    area.dataset.placeholder = placeholder;
    const raw = textAt(i);
    let at = 0;
    for (const m of raw.matchAll(tags)) {
      area.append(document.createTextNode(raw.slice(at, m.index)));
      const f = seed.refs[m[1]],
        chip = node("span", f?.display || "需重新引用", "st-chip");
      chip.contentEditable = "false";
      chip.dataset.key = m[1];
      chip.title = f ? refsHint(f) : "请重新引用";
      chip.onclick = (e) => {
        e.stopPropagation();
        active = i;
        caret = { i, start: offset(area, chip, 0), end: offset(area, chip, 0) + m[0].length };
        const selected = caret;
        modal("核对数据引用");
        panel.append(
          node("h3", chip.textContent),
          node("p", chip.title),
          node("small", "行情批次 " + digest),
          button("替换引用", () => {
            dialog.close();
            active = i;
            caret = selected;
            showTab("refs");
          }),
        );
      };
      area.append(chip);
      at = m.index + m[0].length;
    }
    area.append(document.createTextNode(raw.slice(at)));
    area.onfocus = () => {
      active = i;
      caret = null;
      highlight();
      if (tab === "refs" && el("scope").value === "topic") materials();
    };
    area.onkeyup = area.onmouseup = () => remember(area, i);
    area.oninput = () => {
      const value = rawText(area).replace(/\n$/, "");
      change(() => setText(i, value), "text" + i, false);
      remember(area, i);
    };
    area.onpaste = (e) => {
      e.preventDefault();
      document.execCommand("insertText", false, e.clipboardData.getData("text/plain"));
    };
    area.ondrop = (e) => e.preventDefault();
    area.onkeydown = (e) => {
      if (e.isComposing) return;
      if (e.key === "Enter") {
        e.preventDefault();
        if (i < 0) focus(0);
        else if (e.shiftKey) document.execCommand("insertLineBreak");
        else {
          remember(area, i);
          split(i);
        }
      }
    };
    return area;
  }
  function split(i) {
    const s = textAt(i),
      at = caret?.i === i ? caret.start : s.length;
    change(() => {
      setText(i, s.slice(0, at));
      doc.blocks.splice(i + 1, 0, { kind: "paragraph", text: s.slice(at) });
    });
    focus(i + 1);
  }

  function highlight() {
    for (const [i, n] of Array.from(el("blocks").children).entries())
      n.classList.toggle("selected", active === i);
  }
  function move(i, j) {
    if (j < 0 || j >= doc.blocks.length) return;
    change(() => {
      doc.blocks.splice(j, 0, ...doc.blocks.splice(i, 1));
      active = j;
    });
    focus(j);
  }
  function configure(b, i) {
    const box = node("div", "", "st-chart-options"),
      c = seed.charts[b.chart];
    if (!c) return node("p", "图表已失效，请替换。");
    const names = Object.fromEntries(Object.entries(seed.charts).map(([k, v]) => [k, v.title]));
    box.append(
      dropdown(
        names,
        b.chart,
        (v) =>
          change(() => {
            b.chart = v;
            b.color = "auto";
            b.hide = [];
            b.text = "";
            b.caption = "";
          }),
        "图表内容",
      ),
    );
    if (c.story) {
      box.append(node("small", "图题、比例与完整分组由同批引用生成。可切换图型或转为数据表。"));
      return box;
    }
    box.append(
      dropdown(
        { auto: "主题色", red: "枣红", blue: "深蓝", green: "青绿" },
        b.color || "auto",
        (v) => change(() => (b.color = v)),
        "配色",
      ),
    );
    for (const [key, label, limit] of [
      ["text", "图题", 80],
      ["caption", "图注", 150],
    ]) {
      const field = node("input");
      field.placeholder = c[key === "text" ? "title" : key];
      field.value = b[key] || "";
      field.maxLength = limit;
      field.setAttribute("aria-label", label);
      field.oninput = () => change(() => (b[key] = field.value), key + i, false);
      box.append(field);
    }
    const d = node("details");
    d.append(node("summary", "显示项目 · " + c.rows.length + " 行"));
    c.rows.forEach((r, j) => {
      const l = node("label"),
        chk = node("input");
      chk.type = "checkbox";
      chk.checked = !b.hide?.includes(j);
      chk.onchange = () =>
        change(
          () => {
            const rows = new Set(b.hide);
            if (chk.checked) rows.delete(j);
            else rows.add(j);
            b.hide = Array.from(rows);
          },
          null,
          false,
        );
      l.append(chk, r.join(" · "));
      d.append(l);
    });
    box.append(d);
    return box;
  }
  function block(b, i) {
    const n = node("div", "", "st-block " + b.kind),
      tools = node("div", "", "st-block-tools");
    n.onpointerdown = () => {
      active = i;
      highlight();
    };
    const type = dropdown(
      media(b) ? { chart: "图表", table: "数据表" } : { paragraph: "正文", heading: "小标题", quote: "引文" },
      b.kind,
      (v) => change(() => (b.kind = v)),
      "段落类型",
    );
    const original = seed.doc.blocks.find((x) => x.role && x.role === b.role);
    const name = labels[b.role] || labels[b.kind];
    const menu = dropdown(
      {
        "": "更多",
        ...(media(b) ? {} : { split: "拆分段落", merge: "合并下段", rewrite: "本段改写" }),
        ...(original ? { reset: "恢复原文" } : {}),
        remove: "删除本段",
      },
      "",
      (v) => {
        menu.value = "";
        if (v === "split") split(i);
        if (v === "rewrite") assist(i);
        if (v === "merge") {
          const next = doc.blocks[i + 1];
          if (!next || media(next)) return status("下段需为文字");
          change(() => {
            b.text = textAt(i) + textAt(i + 1);
            doc.blocks.splice(i + 1, 1);
          });
        }
        if (v === "reset") change(() => (doc.blocks[i] = copy(original)));
        if (v === "remove")
          change(() => {
            doc.blocks.splice(i, 1);
            active = Math.min(i, doc.blocks.length - 1);
          });
      },
      "段落操作",
    );
    const up = button("↑", () => move(i, i - 1)), down = button("↓", () => move(i, i + 1));
    up.setAttribute("aria-label", "上移段落");
    down.setAttribute("aria-label", "下移段落");
    up.disabled = i === 0;
    down.disabled = i === doc.blocks.length - 1;
    tools.append(
      node("small", String(i + 1).padStart(2, "0") + "  " + name),
      type,
      up, down,
      menu,
    );
    n.append(tools, media(b) ? configure(b, i) : editable(i, name));
    return n;
  }
  function paint() {
    caret = null;
    active = Math.min(active, doc.blocks.length - 1);
    el("title").replaceChildren(editable(-1, "文章标题"));
    el("blocks").replaceChildren(...doc.blocks.map(block));
    el("theme").value = doc.theme;
    el("memo").value = doc.memo || "";
    materials();
    highlight();
    refresh();
  }
  function refresh() {
    el("undo").disabled = !undo.length;
    el("redo").disabled = !redo.length;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      reader();
      if (tab === "outline" || el("scope").value === "used") materials();
    });
  }
  function reader() {
    el("reader").replaceChildren(readerPage(doc, seed, day));
    el("count").textContent = doc.blocks.length + " 段 · " + citationKeys(doc).length + " 处引用";
  }
  function compare(title, other, apply, name, candidate = seed) {
    modal(title);
    const c = node("div", "", "st-compare");
    const left = explain(doc, seed),
      right = explain(other, candidate);
    for (const [label, lines, otherLines] of [
      ["当前文章", left, right],
      ["备选版本", right, left],
    ]) {
      const col = node("div");
      col.append(node("h3", label));
      lines.forEach((text, i) => col.append(node("p", text, text === otherLines[i] ? "" : "st-change")));
      c.append(col);
    }
    panel.append(
      node("small", "浅黄标出相同位置的内容差异，含段落顺序变化。"),
      c,
      button(name, run(apply), "st-primary"),
    );
  }
  async function compareNew() {
    await flush();
    const options = Object.fromEntries(fields.map((k) => [k, el(k).value]));
    const result = await api("open", { topic: seed.topic, ...options });
    compare(
      "新初稿 · 原稿将保留",
      result.doc,
      async () => {
        dialog.close();
        openSeed(result);
        invalidate();
        await flush();
      },
      "保存为新文章",
      result,
    );
  }
  on("regenerate", () => locked(compareNew));
  on("copy", async () => {
    if (!seed || busy) return;
    if (!broken) await flush();
    seed.id = crypto.randomUUID().replaceAll("-", "");
    seed.version = 0;
    broken = false;
    invalidate();
    await flush();
  });
  on("keep", async () => {
    if (!seed || busy) return;
    await locked(async () => {
      await flush();
      const row = await api("save", { ...source(), doc, keep: true });
      seed.version = row.version;
      review = null;
      status("已保留 · v" + row.version);
    });
  });
  on("versions", async () => {
    if (!seed || busy) return;
    await flush();
    const list = (await api("versions", source())).versions;
    modal("历史版本");
    if (!list.length) panel.append(node("p", "编辑后自动保存，也可手动保留版本。"));
    for (const r of list) {
      const line = node("div", "", "st-line");
      line.append(
        node(
          "span",
          "v" +
            r.version +
            "  ·  " +
            r.saved.slice(0, 19).replace("T", " ") +
            (r.reason === "manual" ? "  手动保留" : ""),
        ),
      );
      if (seed.version !== r.version)
        line.append(
          button(
            "对比与恢复",
            run(async () => {
              const old = await api("version", r);
              compare(
                "对比版本 v" + r.version,
                old.doc,
                async () => {
                  dialog.close();
                  change(() => (doc = old.doc));
                  await flush();
                },
                "恢复为新版本",
              );
            }),
          ),
        );
      panel.append(line);
    }
  });
  async function file(archive, kind, number = 0) {
    const r = await fetch("/api/market/studio/download", {
      method: "POST",
      redirect: "error",
      headers: {
        "Content-Type": "application/json",
        "X-QuantPact": document.querySelector('[name="market-token"]').content,
      },
      body: JSON.stringify({ archive, kind, number }),
    });
    if (!r.ok) throw Error("未能读取文件，请核对归档");
    if (kind === "rich") return r.text();
    const url = URL.createObjectURL(await r.blob()),
      a = node("a");
    a.href = url;
    a.download = r.headers.get("content-disposition").split('"')[1];
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    panel.append(node("p", "已请求下载 " + a.download));
  }
  function downloads(record, rich) {
    modal("导出文章");
    const { archive, images, legacy } = record;
    panel.append(node("p", "已在本机归档 · 仅供私人审校，公开传播授权尚未核实。"));
    if (!legacy) {
      panel.append(
        button(
          "复制公众号排版正文",
          run(async () => {
            const fragment = rich || (await file(archive, "rich"));
            const t = document.createElement("template");
            t.innerHTML = fragment;
            try {
              await navigator.clipboard.write([
                new ClipboardItem({
                  "text/html": new Blob([fragment], { type: "text/html" }),
                  "text/plain": new Blob([t.content.textContent], { type: "text/plain" }),
                }),
              ]);
              panel.prepend(
                node("p", "已复制富文本。粘贴后请核对样式，并将插图提示替换为对应 PNG。", "st-success"),
              );
            } catch {
              const preview = node("div");
              preview.append(t.content.cloneNode(true));
              panel.append(node("p", "浏览器未允许直接复制，请选中下方排版内容手动复制。"), preview);
              const range = new Range();
              range.selectNodeContents(preview);
              getSelection().removeAllRanges();
              getSelection().addRange(range);
            }
          }),
          "st-primary",
        ),
      );
      panel.append(node("h3", "读者稿"));
      for (const [name, k] of [
        ["Markdown", "reader"],
        ["HTML · 内嵌图片", "html"],
      ])
        panel.append(
          button(
            name,
            run(() => file(archive, k)),
          ),
        );
      if (record.cover)
        panel.append(button("下载封面 PNG", run(() => file(archive, "cover"))));
      if (images) {
        panel.append(
          node("h3", "插图 · PNG"),
          button(
            "下载全部图表",
            run(() => file(archive, "gallery")),
          ),
        );
        for (let i = 0; i < images; i++)
          panel.append(
            button(
              "图 " + (i + 1),
              run(() => file(archive, "png", i)),
            ),
          );
      }
    }
    panel.append(
      node("h3", "私人资料"),
      button(
        "完整审校稿",
        run(() => file(archive, "audit")),
      ),
    );
    if (!legacy)
      panel.append(
        button(
          "完整创作包 ZIP",
          run(() => file(archive, "zip")),
        ),
      );
  }
  on("library", async () => {
    await flush();
    const data = await api("library");
    modal("我的文章");
    const search = node("input"),
      rows = node("div");
    search.placeholder = "搜索日期、标题、题材或状态";
    function list() {
      rows.replaceChildren();
      for (const [group, items] of [
        ["工作稿", data.articles],
        ["已归档", data.archives],
      ]) {
        rows.append(node("h3", group));
        for (const x of items) {
          const desc = [x.day, topics[x.topic], x.status || "已归档", x.version ? "v" + x.version : "R25"]
            .filter(Boolean)
            .join(" · ");
          if (!(desc + x.title).includes(search.value.trim())) continue;
          const row = node("div", "", "st-line"),
            info = node("div");
          info.append(
            node(
              "strong",
              x.title.replace(tags, () => "〔引用〕"),
            ),
            node("small", desc),
          );
          row.append(info);
          if (x.archive) row.append(button("下载", () => downloads(x)));
          else if (x.digest === digest)
            row.append(
              button("打开", async () => {
                dialog.close();
                if (x.day === day) await select(x.topic, {}, x.id);
                else
                  location.assign(
                    "/?" + new URLSearchParams({ day: x.day, topic: x.topic, article: x.id }) + "#write",
                  );
              }),
            );
          else
            row.append(
              button(
                "查看旧稿",
                run(async () => {
                  const v = await api("version", x);
                  modal("旧批次 · 仅供核对");
                  panel.append(
                    node(
                      "pre",
                      [v.doc.title, ...v.doc.blocks.map((b) => b.text || (b.chart && "〔图表〕"))]
                        .filter(Boolean)
                        .join("\n\n")
                        .replace(tags, (_, k) => v.labels?.[k] || "〔需重新引用〕"),
                    ),
                  );
                }),
              ),
            );
          rows.append(row);
        }
      }
    }
    search.oninput = list;
    panel.append(search, rows);
    list();
    panel.append(
      button(
        "新建同题文章",
        run(async () => {
          dialog.close();
          await select(topic(), { new: true });
        }),
      ),
    );
  });

  function assist(i) {
    if (!seed || busy) return;
    const raw = textAt(i);
    const range = caret?.i === i && caret.end > caret.start ? caret : { start: 0, end: raw.length };
    const text = raw.slice(range.start, range.end);
    modal("本机写作助手");
    if (root.dataset.local !== "1") {
      panel.append(node("p", "当前未启用本机模型。可直接编辑，或使用备选标题。"));
      return;
    }
    if (!text.trim() || (i >= 0 && media(doc.blocks[i]))) {
      panel.append(node("p", "请先选中一段文字，或点击需要修改的标题或正文。"));
      return;
    }
    const choices =
      i < 0
        ? { title: "备选标题", shorten: "精简", check: "逻辑检查" }
        : { rewrite: "改写", intro: "润色导语", shorten: "精简", ending: "润色结尾", check: "逻辑检查" };
    const menu = dropdown(choices, i < 0 ? "title" : "rewrite", () => output.replaceChildren(), "写作操作");
    const output = node("div"),
      rev = revision;
    const ask = button(
      "生成建议",
      run(async () => {
        ask.disabled = menu.disabled = true;
        output.replaceChildren(node("p", "正在本机生成…"));
        try {
          const result = await api("assist", { model_id: root.dataset.model, action: menu.value, text });
          output.replaceChildren(node("h3", result.can_apply ? "建议稿" : "请核对"));
          for (const value of result.suggestions) {
            output.append(node("p", expand(value)));
            if (result.can_apply)
              output.append(
                button(
                  "采用此稿",
                  run(() => {
                    if (revision !== rev) throw Error("原文已变化，请重新生成");
                    dialog.close();
                    change(() => {
                      setText(i, raw.slice(0, range.start) + value + raw.slice(range.end));
                      doc.assisted = Array.from(new Set([...(doc.assisted || []), result.action]));
                    });
                  }),
                ),
              );
          }
        } catch (e) {
          output.replaceChildren(node("p", e.message, "st-alert"));
        } finally {
          ask.disabled = menu.disabled = false;
        }
      }),
      "st-primary",
    );
    panel.append(
      node("small", "仅把以下原文与引用标记交给本机 " + root.dataset.model + "。请亲自核对含义和方向。"),
      node("p", expand(text)),
      menu,
      ask,
      output,
    );
  }
  on("ai", () => assist(active));
  on("review", async () => {
    if (!seed || busy) return;
    await locked(async () => {
      if (!seed.version && !edited) invalidate();
      await flush();
      status("正在核对引用并排版…");
      const started = performance.now();
      const result = await api("preview", source());
      observe("browser_preview", review ? "retry" : "first", started);
      review = result.review;
      const version = source();
      const pending = result.pending.length > 0;
      status((pending ? "需修改" : "已预览") + " · v" + seed.version);
      modal("审校 · v" + seed.version);
      if (pending) {
        for (const reason of result.pending) panel.append(node("p", reason, "st-alert"));
        panel.append(button("返回修改", () => dialog.close()));
      }
      const pane = node("div", "", "st-proof"),
        screen = node("iframe");
      screen.title = "读者版最终排版";
      screen.setAttribute("sandbox", "");
      if (result.html) screen.srcdoc = result.html;
      const show = (content) => pane.replaceChildren(node("pre", content));
      const views = node("div", "", "st-views");
      function view(label, render) {
        const control = button(label, () => {
          for (const other of views.children) other.setAttribute("aria-pressed", String(other === control));
          render();
        });
        control.setAttribute("aria-pressed", String(!views.childElementCount));
        views.append(control);
      }
      if (result.html) {
        screen.style.width = "390px";
        pane.append(screen);
        for (const [device, width] of [
          ["手机", "390px"],
          ["桌面", "100%"],
        ]) {
          view(device, () => {
            screen.style.width = width;
            pane.replaceChildren(screen);
          });
        }
      } else show(result.reader);
      if (result.cover) view("封面", () => {
        const cover = node("img", "", "st-cover");
        cover.alt = result.doc.cover.title;
        cover.src = result.cover;
        pane.replaceChildren(cover, node("p", "封面单独归档，不占正文图号。请核对标题、日期和插图。"));
      });
      view("读者稿", () => show(result.reader));
      view("编辑审阅", () => show(result.editor));
      view("图表核验", () => show(result.inspection));
      view("完整审校稿", () => show(result.audit));
      let unsavedScore = false, refreshExport = () => {};
      const desk = reviewDesk({
        result, run,
        dirty(value) {
          unsavedScore = value;
          refreshExport();
        },
        async write(name, payload) {
          if (busy || edited || review !== result.review) throw Error("请重新预览");
          panel.inert = true;
          try {
            const update = await locked(() => api(name, {
              ...version, review, revision: result.desk.revision, payload,
            }));
            if (!panel.contains(views) || !dialog.open) return;
            Object.assign(result, update);
            review = result.review;
            refreshExport(true);
          } finally {
            panel.inert = false;
          }
        },
      });
      view("事实复核", () => pane.replaceChildren(desk.check));
      view("主编评分", () => pane.replaceChildren(desk.grade));
      view("记录反馈", () => pane.replaceChildren(desk.feedback));
      view("评审记录", () => pane.replaceChildren(desk.history));
      panel.append(desk.summary, views, pane);
      const refs = node("details");
      refs.append(node("summary", "引用与口径 · " + Object.keys(result.used).length + " 项"));
      for (const f of Object.values(result.used)) refs.append(node("p", f.display + " · " + refsHint(f)));
      panel.append(refs);
      if (pending) return;
      panel.append(node("small", "程序已核对当前版本、引用与图表。模型只辅助写作。以下三项由作者本人确认。"));
      const boxes = [],
        submit = button(
          "确认归档并导出",
          run(async () => {
            if (busy || review !== result.review || edited) throw Error("请重新预览");
            submit.disabled = true;
            const start = performance.now();
            try {
              const record = await locked(() =>
                api("export", { ...version, checks: boxes.map((x) => x.checked), review }),
              );
              observe("browser_export", "confirmed", start);
              if (dialog.open && panel.contains(submit)) downloads(record, record.rich);
              status("已归档 · v" + version.version + " · 在我的文章下载");
            } finally {
              refreshExport();
            }
          }),
          "st-primary",
        );
      refreshExport = (reset = false) => {
        if (reset) for (const box of boxes) box.checked = false;
        submit.disabled = result.desk.blocked || unsavedScore || !boxes.every(x => x.checked);
      };
      submit.disabled = true;
      for (const label of [
        "已核对日期、范围与分母",
        "已核对数字、来源与观点",
        "已检查隐私，仅供私人审校，公开传播授权另行确认",
      ]) {
        const l = node("label"),
          b = node("input");
        b.type = "checkbox";
        b.onchange = () => refreshExport();
        boxes.push(b);
        l.append(b, label);
        panel.append(l);
      }
      panel.append(submit);
    });
  });
  reload();
  return { active: activeStudio, dirty: () => edited, select };
}
