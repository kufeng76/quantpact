// Private author decisions. Never serialize this form into an article or model prompt.
import { node } from "./studio-reader.mjs?v=31d";

function choice(label, options, value = "") {
  const select = node("select");
  select.setAttribute("aria-label", label);
  if (!value) select.add(new Option(label, ""));
  for (const [key, text] of Object.entries(options)) select.add(new Option(text, key));
  select.value = value;
  select.required = true;
  return select;
}

function field(label, placeholder, limit = 600) {
  const input = node("textarea");
  input.rows = 2;
  input.required = true;
  input.maxLength = limit;
  input.setAttribute("aria-label", label);
  input.placeholder = placeholder;
  return input;
}

function action(label, handler, primary = false) {
  const b = node("button", label, primary ? "st-primary" : "");
  b.type = "button";
  b.onclick = handler;
  return b;
}

function note(item, data) {
  const box = node("section", "", "st-note");
  const type = item.status === "confirmed" ? "确认偏好" : data.kinds[item.kind];
  box.append(
    node("small", type + " · " + data.states[item.status] + " · " + item.day + " · v" + item.version),
    node("p", item.text),
  );
  if (item.kind === "candidate") box.append(node("p", data.actions[item.effect]));
  if (item.result) box.append(node("p", "v" + item.closed_version + " 复验　" + item.result));
  return box;
}

export function managePreferences(panel, data, save, run) {
  const desk = node("div", "", "st-assess");
  const render = () => {
    desk.replaceChildren(
      node(
        "p",
        "只有明确确认的偏好会用于新建自动稿。标题和版式分别以最近一次确认为准，撤回后恢复前一项。原文和旧稿保持不变。",
      ),
    );
    for (const [kind, label] of [
      ["candidate", "编辑偏好"],
      ["question", "新研究问题"],
    ]) {
      desk.append(node("h3", label));
      const list = data.items.filter((i) => i.kind === kind);
      if (!list.length) desk.append(node("small", "暂无记录，可在审校页的「记录反馈」中添加。"));
      for (const item of list) {
        const box = note(item, data);
        const change = (name, key) =>
          box.append(
            action(
              name,
              run(async () => {
                data = await save(data.revision, { target: item.seq, action: key });
                render();
              }),
            ),
          );
        if (item.status === "candidate") {
          change("确认用于新稿", "confirm");
          change("不采纳", "dismiss");
        } else if (item.status === "confirmed") {
          box.append(node("small", data.active.includes(item.seq) ? "当前生效　" : "已被新选择覆盖　"));
          change("撤回偏好", "revoke");
        } else if (item.status === "open" && item.kind === "question") {
          const followup = field("研究结果", "补记研究结果和依据，保留原问题的来源版本。");
          box.append(
            followup,
            action(
              "补记研究结果",
              run(async () => {
                if (!followup.reportValidity()) return;
                data = await save(data.revision, {
                  target: item.seq,
                  action: "resolve",
                  result: followup.value,
                });
                render();
              }),
            ),
          );
        }
        desk.append(box);
      }
    }
  };
  render();
  panel.append(desk);
}

function changes(delta) {
  if (!delta) return "本篇首次评审，无前次记录。";
  const entries = [
    ["新增", delta.added],
    ["移除", delta.removed],
    ["变更", delta.changed],
  ]
    .filter(([, keys]) => keys.length)
    .map(([label, keys]) => label + " " + keys.join("、"));
  return entries.length ? "相对前次评审　" + entries.join(" · ") : "与前次评审使用的引用相同。";
}

export function reviewDesk({ result, write, run, dirty }) {
  const summary = node("section", "", "st-review-summary");
  const check = node("form", "", "st-assess");
  const unsaved = new Set();
  function changed(form, value) {
    if (value) unsaved.add(form);
    else unsaved.delete(form);
    dirty(unsaved.size > 0);
  }
  const grade = node("form", "", "st-assess");
  const feedback = node("div", "", "st-assess");
  const history = node("div", "", "st-assess");
  const desk = result.desk;
  const status = node("p");
  status.setAttribute("role", "status");
  const facts = choice("人工事实复核", desk.facts);
  const decision = choice("主编决定", desk.decisions);
  const factNote = field("事实复核依据", "说明核对了哪些事实，或记录严重错数、图文冲突、缺少证据等问题。");
  const total = node("strong");
  check.append(
    node("h3", "事实复核"),
    node("p", "核对关键数字的来源、日期和分母，检查图文是否一致、因果解释是否有依据。"),
    facts,
    factNote,
    node("button", "保存事实复核", "st-primary"),
    action("撤销未保存复核", loadCheck),
  );
  function loadCheck() {
    facts.value = result.desk.check?.facts || "";
    factNote.value = result.desk.check?.fact_note || "";
    changed(check, false);
  }
  check.oninput = () => changed(check, true);
  check.onsubmit = (e) => {
    e.preventDefault();
    run(async () => {
      await write("facts", { facts: facts.value, fact_note: factNote.value });
      loadCheck();
      refresh("事实复核已保存");
    })();
  };
  grade.append(
    node("h3", desk.rubric + " 主编评分"),
    node("small", "每项填写整数和一条具体依据。85 分为内容参考线，事实问题单独处理。"),
  );
  const entries = desk.dimensions.map(([label, max, hint]) => {
    const line = node("div", "", "st-mark");
    const points = node("input");
    Object.assign(points, { type: "number", min: 0, max, step: 1, required: true, placeholder: "分数" });
    points.setAttribute("aria-label", label + "得分");
    const reason = field(label + "依据", hint, 300);
    line.append(node("strong", label + " / " + max), points, reason);
    grade.append(line);
    return { label, points, reason };
  });
  const updateTotal = () => {
    const filled = entries.filter((i) => i.points.value && i.points.validity.valid);
    total.textContent =
      filled.length === entries.length
        ? "合计 " + filled.reduce((n, i) => n + i.points.valueAsNumber, 0) + " / 100"
        : "已填分数 " + filled.length + " / " + entries.length;
  };
  function loadGrade(current) {
    decision.value = current?.decision || "";
    for (const { label, points, reason } of entries) {
      points.value = current?.marks[label].points ?? "";
      reason.value = current?.marks[label].reason || "";
    }
    updateTotal();
    changed(grade, false);
  }
  grade.oninput = () => {
    updateTotal();
    changed(grade, true);
  };
  grade.append(
    total,
    decision,
    node("button", "保存主编评审", "st-primary"),
    action("撤销未保存评分", () => loadGrade(result.desk.current)),
  );
  grade.onsubmit = (e) => {
    e.preventDefault();
    const marks = Object.fromEntries(
      entries.map(({ label, points, reason }) => [
        label,
        { points: points.valueAsNumber, reason: reason.value },
      ]),
    );
    run(async () => {
      await write("assessment", { marks, decision: decision.value });
      loadGrade(result.desk.current);
      refresh("主编评审已保存");
    })();
  };
  const kind = choice("反馈类型", desk.kinds, "edit");
  const effect = choice("确认后沿用方式", desk.actions, "remind");
  const text = field("反馈内容", "记录这篇要改的地方、希望沿用的写法或下一步研究问题。");
  const list = node("div");
  const hint = node("p");
  kind.onchange = () => {
    effect.hidden = kind.value !== "candidate";
    hint.textContent = {
      edit: "只留在本篇，修改后可回填复验结果。",
      candidate: "先记为候选，再到「偏好与问题」确认。自由文字作为提醒，只有选定的标题或版式设置会自动应用。",
      question: "列入本机研究问题清单，不自动研究或发给模型。",
    }[kind.value];
  };
  kind.onchange();
  feedback.append(
    node("h3", "记录反馈"),
    kind,
    effect,
    hint,
    text,
    action(
      "保存反馈",
      run(async () => {
        if (!text.reportValidity()) return;
        await write("feedback", {
          kind: kind.value,
          text: text.value,
          effect: effect.hidden ? "remind" : effect.value,
        });
        text.value = "";
        refresh("反馈已保存");
      }),
      true,
    ),
    list,
  );

  function refresh(message) {
    const d = result.desk,
      score = d.current;
    const machine = result.pending.length ? "程序核验待处理" : "程序核验通过";
    const factLabel = d.check ? d.facts[d.check.facts] : "人工待复核";
    const label = score
      ? [
          d.decisions[score.decision],
          score.total + "/100",
          score.meets ? "达到内容候选线" : "未达内容候选线",
        ].join(" · ")
      : d.records.some((r) => r.type === "assessment")
        ? "本版待重新评审"
        : "主编未评分";
    summary.replaceChildren(
      node("strong", result.stage + " · " + machine),
      node("p", factLabel + " · " + label),
      status,
    );
    if (d.blocked) {
      const needs = [];
      if (result.pending.length) needs.push("解决程序待核项");
      if (d.records.length && d.check?.facts !== "verified") needs.push("完成人工事实复核");
      if (d.records.some((r) => r.type === "assessment") && score?.decision !== "accept")
        needs.push("取得本版主编认可");
      summary.append(node("small", "归档前请" + needs.join("、") + "。"));
    }
    status.textContent = message;
    list.replaceChildren(node("h3", "本篇反馈"));
    if (!d.items.length) list.append(node("small", "暂无反馈。"));
    for (const item of [...d.items].reverse()) {
      const box = note(item, d);
      if (item.status === "open") {
        const answer = field("复验结果", "本版如何修改或验证？结果是什么？");
        box.append(
          answer,
          action(
            "记录复验",
            run(async () => {
              if (!answer.reportValidity()) return;
              await write("resolve", { target: item.seq, action: "resolve", result: answer.value });
              refresh("复验结果已保存");
            }),
          ),
        );
      }
      list.append(box);
    }
    const download = action("下载本版评审单", () => {
      const link = node("a");
      link.href = URL.createObjectURL(new Blob([result.worksheet], { type: "text/markdown;charset=utf-8" }));
      link.download = "QP-" + result.doc.day + "-private-review.md";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    });
    history.replaceChildren(
      node("h3", "评审记录 · " + d.rubric),
      download,
      node("small", "仅含已保存的本版评审与本篇反馈，供私人审阅。"),
      node("p", changes(d.delta)),
    );
    for (const r of [...d.records].reverse()) {
      const block = node("details", "", "st-note");
      const title = r.type === "facts" ? d.facts[r.facts] : r.total + " 分 · " + d.decisions[r.decision];
      block.append(
        node("summary", "v" + r.version + " · " + r.stage + " · " + title),
        node("small", r.saved + (r.rubric ? " · " + r.rubric : "")),
        node("p", r.pending.length ? r.pending.join("、") : "程序核验通过"),
        node("p", changes(r.delta)),
      );
      if (r.type === "facts") block.append(node("p", r.fact_note));
      for (const [key, mark] of Object.entries(r.marks || {}))
        block.append(node("p", key + " " + mark.points + "　" + mark.reason));
      history.append(block);
    }
  }
  refresh("");
  loadCheck();
  loadGrade(desk.current);
  return { summary, check, grade, feedback, history };
}
