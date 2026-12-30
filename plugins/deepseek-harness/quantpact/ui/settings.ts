// Local operator panel. The host supplies this bridge only to its trusted UI.
const purposes = {
  local_research: "本机固定配方研究", model_summary: "向指定模型发送市场汇总",
  model_copy: "向指定模型发送待审稿件", reader_draft: "生成读者稿",
  public_values: "对外使用数值", public_statistics: "对外使用统计",
  public_charts: "对外使用图表", public_text: "对外使用文字",
  background: "行情到齐后自动准备", account_draft: "写入指定公众号草稿箱",
  autonomous_research: "隔离环境自主研究",
};
type Action = keyof typeof purposes;
type Mode = "rehearsal" | "live";
type Preferences = {
  column: string; audience: string; byline: string; tone: string; length: string;
  theme: string; banned_words: string[]; weekends: boolean; private_examples: string[];
};
type Grant = {
  action: Action; account_alias: string; account_id?:string; model: string | null; basis: string;
  expires_at: string; enabled: boolean; licensed: boolean;
};
type CurrentTask = {job_id: string; revision: number};
type DraftRecord = {day:string; revision:number; account_alias:string; account_id:string;
  route:"wechat"|"mock"; media_id:string|null; state:"saved_draft"|"sync_unknown"};
type ModelTiming = {
  stage:"copy"|"repair"|"critique"; status:"ok"|"invalid"|"network"|"stopped"|"timeout"|"empty_timeout"|"refused";
  prepared_ms:number; request_ms:number; first_event_ms:number|null; first_text_ms:number|null;
  first_content_ms:number|null; last_text_ms:number|null; finish_ms:number|null;
  end_ms:number; output_chars:number;
};
type Settings = {timings?:ModelTiming[]; draft_target?:string; automatic?:{model:string;session:string}; background?:string; mode: Mode; paused: boolean; preferences: Preferences; grants: Grant[]; current?: CurrentTask};

export interface OperatorBridge {
  meeting(request: object): Promise<{
    review?:{isolation:string; reviewer:string; basis:string};
    day:string; stamp:string; synthetic:boolean; html?:string; claim?:string; version?:number; state?:string; trace?:object;
    cards:{key:string; question:string; genre:string; suggest:string; puzzle:string; finding:string; counter:string;
      reason:string; limit:string; takeaway?:string; claims?:string[]; corrects?:number; humor:boolean; charts:number}[];
    history:{version:number; action:string; question:string; reason:string; restorable:boolean}[];
  }>;
  read(): Promise<Settings>;
  history(): Promise<DraftRecord[]>;
  followup(ref: string, version: number, reason: string): Promise<void>;
  research(ref: string, version: number): Promise<{title:string; sentence:string; as_of:string;
    use:string; scope:string; counterexample:string; limits:string}>;
  device: string;
  // Derived from the current host destination, never from assistant messages.
  account: string;
  model: string | null;
  budget: string;
  setPreferences(value: Preferences): Promise<void>;
  manual(): Promise<void>;
  setMode(value: Mode): Promise<void>;
  pause(value: boolean): Promise<void>;
  cancel(value: CurrentTask): Promise<void>;
  setGrant(value: Grant): Promise<void>;
  revoke(action: Action): Promise<void>;
}

export async function mountSettings(root: HTMLElement, host: OperatorBridge) {
  const doc = root.ownerDocument;
  async function render() {
    const {account, model} = host;
    const state = await host.read();
    const panel = doc.createElement("section");
    panel.className = "qp-daily";
    const style = doc.createElement("style");
    style.textContent = `
      .qp-daily {container-type:inline-size; font: inherit; line-height:1.6; overflow-wrap:anywhere}
      .qp-daily > section {padding:16px 0;border-bottom:1px solid #8884}
      .qp-daily > section:first-of-type {background:#648d8411;border:1px solid #648d8444;border-radius:12px;padding:16px}
      .qp-daily h3 {font-size:1.08em;font-weight:650;margin:0 0 6px}
      .qp-daily p {font-size:.92em;opacity:.83;margin:6px 0 10px}
      .qp-daily details {padding:8px 0}
      .qp-daily summary {font-weight:550;cursor:pointer;padding:4px 0}
      .qp-daily summary span {float:right;font-size:.9em;font-weight:400;opacity:.8}
      .qp-daily label {display:grid;grid-template-columns:8em minmax(0,1fr);align-items:center;gap:8px;margin:10px 0}
      .qp-daily label:has([type=checkbox]) {display:flex;flex-direction:row-reverse;justify-content:start}
      .qp-daily input:not([type=checkbox]), .qp-daily textarea {background:transparent;color:inherit;box-sizing:border-box;
        width:100%;min-width:0;padding:7px 10px;border:1px solid #8886;border-radius:7px;font:inherit}
      .qp-daily input[type=checkbox] {width:16px;height:16px;accent-color:#24645d}
      .qp-daily button {color:inherit;background:transparent;border:1px solid #8886;border-radius:8px;cursor:pointer;
        font-weight:500;padding:7px 12px;margin:6px 8px 0 0}
      .qp-daily button:first-of-type {color:white;background:#205d56;border-color:#205d56}
      .qp-daily button:disabled {opacity:.5}
      .qp-daily button:hover {box-shadow:0 0 0 2px #63888155}
      .qp-daily output:not(:empty) {display:block;position:sticky;bottom:4px;background:Canvas;color:CanvasText;
        border:1px solid #8885;border-radius:8px;padding:8px}
      @container (max-width:380px) {.qp-daily label {grid-template-columns:1fr;gap:4px}}
    `;
    panel.append(style);
    const status = doc.createElement("output");
    status.setAttribute("aria-live", "polite");
    function section(label: string) {
      const box = doc.createElement("section");
      const title = doc.createElement("h3");
      title.textContent = label;
      box.append(title);
      panel.append(box);
      return box;
    }
    function details(container: HTMLElement, label: string, note = "") {
      const box = doc.createElement("details");
      const summary = doc.createElement("summary");
      summary.textContent = label;
      const badge = doc.createElement("span");
      badge.textContent = note;
      summary.append(badge);
      box.append(summary);
      container.append(box);
      return box;
    }
    function hint(container: HTMLElement, message: string) {
      const row = doc.createElement("p");
      row.textContent = message;
      container.append(row);
    }
    function field<T extends HTMLElement>(box: HTMLElement, name: string, element: T): T {
      const label = doc.createElement("label");
      label.append(doc.createTextNode(name), element);
      box.append(label);
      return element;
    }
    function input(box: HTMLElement, name: string, value: string, type = "text") {
      const el = doc.createElement("input");
      el.type = type;
      el.value = value;
      return field(box, name, el);
    }
    function check(box: HTMLElement, name: string, value: boolean) {
      const el = input(box, name, "", "checkbox");
      el.checked = value;
      return el;
    }
    function area(box: HTMLElement, name: string, value: string) {
      const el = doc.createElement("textarea");
      el.value = value;
      return field(box, name, el);
    }
    function button(box: HTMLElement, name: string, save: () => Promise<void>, refresh = false, readOnly = false) {
      const el = doc.createElement("button");
      el.type = "button";
      el.textContent = name;
      el.onclick = async event => {
        if (!event.isTrusted || el.disabled) return;
        el.disabled = true;
        try {
          await save();
          if (refresh) await render();
          else status.textContent = readOnly ? "" : "已保存";
        } catch {
          status.textContent = readOnly ? "无法读取，请检查本机研究许可和任务记录。" : "未保存，请核对输入或重新打开设置。";
        } finally {
          el.disabled = false;
        }
      };
      box.append(el);
    }

    const rehearsal = state.mode === "rehearsal";
    const control = section((rehearsal ? "合成演练" : "正式材料") + (state.paused ? " · 已暂停" : state.automatic ? " · 已选自动准备" : " · 手动发起"));
    hint(control, rehearsal
      ? "默认使用虚构数据。新建「QuantPact 每日图文」会话，发送「今天的稿子」即可试读，不会上传稿件。"
      : "请在每日图文会话选用与默认设置相同的模型。发送「今天的稿子」后，本机逐项核验行情和授权。");
    hint(control, host.device + "  " + (model ?? "未选模型"));
    if (!state.paused && model && host.meeting) {
      const meeting = details(control, "每日选题会", "仅本机审校");
      const body = doc.createElement("div");
      async function load(request: object) {
        body.replaceChildren();
        const view = await host.meeting(request);
        const send = (action:string, values = {}) => load({stamp:view.stamp,action,...values});
        const choose = (box:HTMLElement, title:string, items:string[]) => {
          const el = doc.createElement("select");
          for (const item of items) {
            const option = doc.createElement("option");
            option.textContent = item;
            el.append(option);
          }
          return field(box, title, el);
        };
        hint(body, (view.synthetic ? "独立合成演练" : "本机材料") + " · " + view.day + " · 不改写当日作业");
        if (view.html) {
          hint(body, "第 "+view.version+" 版 · "+view.state+" · "+view.claim);
          const frame = doc.createElement("iframe");
          frame.setAttribute("sandbox", "");
          frame.title = "读者预览";
          frame.style.cssText = "width:100%;height:55vh;border:0";
          frame.srcdoc = view.html;
          body.append(frame);
          hint(details(body,"核对图文依据"),JSON.stringify(view.trace));
          if (view.review) hint(body,view.review.isolation+" · "+view.review.reviewer+"　"+view.review.basis);
          const version = view.version;
          if (view.state === "写") {
            const review = details(body,"登记已完成的独立复核");
            const writer = input(review,"主笔",""), reviewer = input(review,"复核人",""), basis = area(review,"复算与反证","");
            const isolation = choose(review,"复核方式",["人工复核","独立会话"]);
            button(review,"已独立核对原题与图文",()=>send("复核",{version,review:{independent:true,
              writer:writer.value,reviewer:reviewer.value,basis:basis.value,isolation:isolation.value}}));
          }
          if (view.state === "复核") button(body,"主编确认本版",()=>send("终审",{version}));
          button(body,"否决本版",()=>send("否决",{version}));
        }
        for (const c of view.cards) {
          const box = details(body,c.question,c.suggest+" · "+c.genre);
          for (const line of [c.puzzle,c.finding,c.counter,c.limit,c.reason,c.takeaway]) if (line) hint(box,line);
          const key = c.key;
          for (const claim of c.claims || []) {
            const form = details(box,"判断　"+claim);
            const lead = choose(form,"开头",c.corrects?["直说","提问","纠错"]:["直说","提问"]);
            const tone = choose(form,"语气",c.humor?["认真","自嘲"]:["认真"]);
            const length = choose(form,"篇幅",["短稿","深度"]);
            const charts = choose(form,"图数",c.charts===2?["1","2"]:["1"]);
            const style = choose(form,"展示",["条形图","表格"]);
            button(form,"写成待审稿",()=>send("写",{key,layout:{claim,lead:lead.value,tone:tone.value,
              length:length.value,charts:Number(charts.value),form:style.value}}));
          }
          for (const action of ["追","存","弃"]) button(box,action,()=>send(action,{key}));
        }
        const custom = details(body,"另有原题 · 退回研究");
        const question = input(custom,"原题",""), gap = input(custom,"待查证据","");
        button(custom,"保存追问",()=>send("追",{question:question.value,gap:gap.value}));
        for (const item of view.history.reverse()) {
          hint(body,item.version+" · "+item.action+"　"+item.question+"　"+item.reason);
          if (item.restorable) button(body,"恢复为待审稿",()=>send("恢复",{version:item.version}));
        }
      }
      button(meeting,"核对本期选题",()=>load({}),false,true);
      meeting.append(body);
    }
    if (!rehearsal && !state.paused && model) {
      const box = details(control, "核对自主研究成果", "只读审校稿");
      hint(box, "按工作台的成果编号与授权版本核验。本页不会改写当日稿件或重启研究。");
      const ref = input(box, "成果编号", "");
      const version = input(box, "授权版本", "", "number");
      const result = doc.createElement("div");
      const reset = () => result.replaceChildren();
      ref.oninput = version.oninput = reset;
      button(box, "核对本版", async () => {
        reset();
        const id = ref.value.trim(), n = Number(version.value);
        const row = await host.research(id, n);
        if (id !== ref.value.trim() || n !== Number(version.value)) return;
        hint(result, (row.use === "historical" ? "历史专题" : "当期观察") + " · 截至 " + row.as_of);
        for (const text of [row.title, row.sentence, row.counterexample, row.scope, row.limits]) hint(result, text);
      }, false, true);
      box.append(result);
      const reason = doc.createElement("select");
      for (const [value, label] of [["control","补做对照"],["sample","复查样本"],
        ["counterexample","寻找反例"],["update","更新观测"]]) {
        const option = doc.createElement("option");
        option.value = value;
        option.textContent = label;
        reason.append(option);
      }
      field(box, "追问方向", reason);
      button(box, "退回追问", async () => {
        reset();
        await host.followup(ref.value.trim(), Number(version.value), reason.value);
      });
    }
    hint(control, "账号别名  " + account + "  ·  " + host.budget);
    if (state.timings?.length) {
      const stages = {copy:"写作",repair:"定向修订",critique:"审稿"};
      const results = {ok:"已收到回复",invalid:"格式异常",network:"流中断",timeout:"超时",empty_timeout:"无回复超时",refused:"模型拒绝",stopped:"已停止"};
      const timings = details(control, "最近模型耗时", "最新在前");
      hint(timings, "仅显示本次启动以来最近十二次请求。等待从发出请求起算，首个事件可能不含正文。收到回复后仍须校验稿件。");
      const seconds = (ms:number) => (ms / 1000).toFixed(2) + " 秒";
      for (const t of state.timings.slice(-15).reverse()) {
        const wait = t.first_content_ms === null ? "未收到正文" :
          "等待正文 " + seconds(t.first_content_ms - t.request_ms);
        const row = details(timings, stages[t.stage] + " · " + results[t.status],
          seconds(t.end_ms));
        hint(row, "发出前 " + seconds(t.request_ms) + " · " + wait + " · " + t.output_chars + " 字符");
        hint(row, "适配器准备 " + seconds(t.prepared_ms) + " · 发出前其他处理 " + seconds(t.request_ms - t.prepared_ms));
        const marks = [["首个事件",t.first_event_ms],["首段文本",t.first_text_ms],
          ["末段文本",t.last_text_ms],["完成标记",t.finish_ms]] as const;
        hint(row, marks.map(([label, ms]) => label + " " +
          (ms === null ? "未收到" : seconds(ms - t.request_ms))).join(" · "));
        hint(row, "总时长含发出前的准备，不含回复提交和后续审校。");
      }
    }
    button(control, state.paused ? "恢复后续动作" : "暂停后续动作", () => host.pause(!state.paused), true);
    button(control, state.mode === "rehearsal" ? "使用已获授权的正式材料" : "切回合成演练",
      () => host.setMode(state.mode === "rehearsal" ? "live" : "rehearsal"), true);

    if (!rehearsal) {
      hint(control, "请在已开始的每日图文会话顶部点「日稿」，绑定目标会话和模型。自动准备还需单独授权。");
      if (state.automatic) {
        hint(control, "自动准备 · " + state.automatic.model + " · 会话 " + state.automatic.session);
        hint(control, state.automatic.model !== model ? "默认模型已变，自动准备暂停。" :
          state.background || "仅在 DSH 运行、会话可用且所需许可有效时执行。若宿主不能唤醒，请打开该会话发送「今天的稿子」。");
        button(control, "切回手动发起", () => host.manual(), true);
      }
    }
    if (!rehearsal && !state.paused) {
      const history = details(control, "草稿回执记录", "只读");
      const records = doc.createElement("div");
      hint(history, "换批后仅查本机记录。待核对时请人工检查草稿箱，不要重发。");
      button(history, "查看本机回执", async () => {
        records.replaceChildren();
        const rows = await host.history();
        if (!rows.length) hint(records, "尚无回执。");
        for (const row of rows) {
          const route = row.route === "mock" ? "本机模拟，未上传微信" : "微信公众号";
          const state = row.state === "saved_draft" ? "已存草稿，未发表" : "待核对";
          hint(records, [row.day,"第 "+row.revision+" 版",route,row.account_alias+"（"+row.account_id+"）",
            row.media_id ? "编号 "+row.media_id : "编号未知",state].join(" · "));
        }
      }, false, true);
      history.append(records);
    }
    const task = state.current;
    if (task && !rehearsal) {
      button(control, "取消本期任务", async () => {
        const question = "取消账号 " + account + " 当前第 " + task.revision +
          " 版任务？未完成的工作稿将清除，已完成版本保留供核验，已用额度不会退回。";
        if (doc.defaultView?.confirm(question)) await host.cancel(task);
      }, true);
    }

    const prefs = section("写作偏好");
    const p = state.preferences;
    const column = input(prefs, "栏目", p.column);
    hint(prefs, "栏目仅在本机区分稿件，封面和内图固定显示「每日市场观察」。");
    const audience = input(prefs, "读者", p.audience);
    const byline = input(prefs, "作者署名", p.byline);
    const tone = input(prefs, "语气", p.tone);
    const length = input(prefs, "常用篇幅", p.length);
    const theme = input(prefs, "图表主题", p.theme);
    const words = area(prefs, "禁用词（每行一个）", p.banned_words.join("\n"));
    const weekends = check(prefs, "准备休市稿", p.weekends);
    const samples = details(prefs, "本机范文", "选填 · 不发送给模型");
    const examples = [0, 1, 2].map(i => area(samples, "本机范文 " + (i + 1), p.private_examples[i] ?? ""));
    button(prefs, "保存写作偏好", () => host.setPreferences({
      column: column.value, audience: audience.value, byline: byline.value, tone: tone.value,
      length: length.value, theme: theme.value, banned_words: words.value.split("\n").map(s => s.trim()).filter(Boolean),
      weekends: weekends.checked, private_examples: examples.map(el => el.value.trim()).filter(Boolean),
    }));

    const permissions = section("正式材料授权");
    hint(permissions, "按用途展开并分别保存。本机研究和模型汇总用于写作，待审稿件许可用于返修和独立审校。切换模式不会自动授权。");
    for (const action of Object.keys(purposes) as Action[]) {
      const grant = state.grants.find(g => g.action === action);
      const isModel = action === "model_copy" || action === "model_summary";
      const isDraft = action === "account_draft";
      const target = state.draft_target;
      const current = grant?.account_alias === account && (!isModel || grant.model === model)
        && (!isDraft || (target && grant.account_id === target)) ? grant : undefined;
      const note = grant && !current ? "目标已变" : !current?.enabled ? "未启用" : !current.licensed ? "缺少许可"
        : new Date(current.expires_at).getTime() <= Date.now() ? "已过期" : "已配置";
      const scope = details(permissions, purposes[action], note);
      if (isDraft) hint(scope, target
        ? (target.startsWith("mock-") ? "仅本机模拟" : "实际微信账号") + " · " + target + "。更换目标后须重新核实许可。"
        : "尚无可用目标。请先绑定唯一账号并重新打开设置。");
      if (grant) hint(scope, [grant.account_alias, grant.account_id, grant.model, "到期 " + new Date(grant.expires_at).toLocaleString()]
        .filter(Boolean).join(" · "));
      const enabled = check(scope, "启用此用途", current?.enabled ?? false);
      const licensed = check(scope, "已核验此用途的数据许可", current?.licensed ?? false);
      const basis = input(scope, "使用依据", current?.basis ?? "");
      const expiry = input(scope, "到期时间（本机时间）", "", "datetime-local");
      if (current) {
        const d = new Date(current.expires_at);
        expiry.value = new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
      }
      button(scope, "保存此用途", async () => {
        if (!basis.value.trim() || !expiry.value || (isModel && !model) || (isDraft && !target)) throw Error();
        await host.setGrant({action, account_alias: account, ...(isDraft ? {account_id:target} : {}), model: isModel ? model : null,
          basis: basis.value.trim(), expires_at: new Date(expiry.value).toISOString(),
          enabled: enabled.checked, licensed: licensed.checked});
      }, true);
      if (grant) button(scope, "撤销此用途", () => host.revoke(action), true);
    }
    panel.append(status);
    root.replaceChildren(panel);
  }
  await render();
}
