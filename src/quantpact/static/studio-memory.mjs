import {node} from "./studio-reader.mjs?v=31d";

const labels = {record:"待复核", approve:"汇总已授权", confirm:"本版已审", restore:"恢复稿待复核",
  revoke:"已撤权", reject:"作者否决", invalid:"依据或授权已失效"};
const questions = {control:"补做对照", sample:"复查样本", counterexample:"寻找反例", update:"更新观测"};

export function memoryDesk({api, modal, panel, button, run}) {
  const add = (...items) => panel.append(...items);
  const action = (label, fn) => button(label, run(fn));
  async function list() {
    const {items} = await api("research-library");
    modal("研究档案");
    add(node("p","本机私有记录。仅已授权的汇总可供日稿引用，研究笔记不随稿导出。","st-memo-note"));
    if (!items.length) add(node("p","还没有归档的研究。关闭并保留实验后，可由作者登记研究成果。"));
    for (const item of items.reverse()) {
      const line = node("div","","st-memo-row");
      line.append(node("small",item.day+" · "+labels[item.status]), action(item.question, () => show(item)));
      add(line);
    }
  }

  async function show({ref, version}) {
    const request = (action, fields={}) => api("research-note",{request:{ref,version,action,...fields}});
    const view = await request("read");
    const first = view.history[0], source = first.source, origin = first.origin;
    const material = view.material;
    const change = async (name, fields) => show(await request(name, fields));
    modal("研究档案 · "+labels[view.status]);
    add(action("返回档案",list), node("h3",source.chain[0].question));
    const trace = (where) => {
      const block = node("details","","st-memo-trace");
      block.append(node("summary","反查"+where+"依据"));
      block.append(node("p","成果 "+ref+" · 第 "+material.version+" 版 · 截止 "+material.as_of));
      for (const item of source.chain) {
        block.append(node("strong",item.card+" · "+item.question),
          node("p",item.method),node("p","原尝试 "+item.attempt+" · 复跑 "+item.replay+" · "+item.at.slice(0,10)),
          node("pre",JSON.stringify(item.metrics,null,2)));
      }
      const review = view.history.find(e=>e.version===material.version).grant;
      block.append(node("p","复核人 "+review.reviewer+" · "+review.method),
        node("p","批次 "+first.batch));
      return block;
    };
    if (material) {
      add(node("p",(material.synthetic?"合成演练 · ":"")+(material.use==="historical"?"历史专题":"当期观察")+
        " · 截至 "+material.as_of+" · 成果 v"+material.version,"st-memo-note"),
        node("h3",material.title),node("p",material.sentence),trace("这句话"));
      const chart = node("figure","","st-memo-chart");
      chart.append(node("figcaption","按触发次数分组"));
      const max = Math.max(1,...material.chart.map(p=>p.value));
      for (const p of material.chart) {
        const bar=node("progress");
        bar.max=max;
        bar.value=p.value;
        bar.setAttribute("aria-label",p.label);
        const line = node("div");
        line.append(node("span",p.label),bar,node("strong",p.value+" 次"));
        chart.append(line);
      }
      add(chart,trace("图表"),node("p",material.counterexample),node("p",material.scope),
        node("p",material.limits,"st-memo-note"));
      if (view.status==="approve") {
        add(action("已核对本版图文、反例与用途",()=>change("confirm",{preview:view.preview})));
      } else if (view.status==="confirm") {
        add(action("导出本版审校稿",async()=>{
          const {markdown}=await request("export",{preview:view.preview});
          const link=node("a");
          link.download="研究审校稿-"+material.as_of+"-v"+material.version+".md";
          link.href=URL.createObjectURL(new Blob([markdown],{type:"text/markdown;charset=utf-8"}));
          link.click();
          setTimeout(()=>URL.revokeObjectURL(link.href),1000);
        }));
      }
    } else {
      add(node("p","本版仅供本机追溯。重新引用须由作者在本机复核并授权。","st-alert"));
    }
    const notes = node("details","","st-memo-trace");
    notes.append(node("summary","仅本机 · 研究过程与作者档案"));
    for (const [name,text] of [["作者档案",origin.profile],["原判断",origin.hypothesis],["反例",origin.counterexample],
      ["修正",origin.correction],["下一问",origin.next_question]]) notes.append(node("p",name+"　"+text));
    for (const c of source.chain) notes.append(node("p",c.card+"　"+c.question));
    for (const a of source.attempts) notes.append(node("p","尝试 "+a.attempt+"　"+a.status+
      (a.replay_of?" · 复跑 "+a.replay_of:"")));
    add(notes,node("h4","作者决定与日稿追问"));
    for (const e of view.history) {
      const row=node("div","","st-memo-row");
      row.append(node("span","v"+e.version+" · "+e.at.slice(0,10)+" · "+labels[e.action]+
        (e.reason?" · "+e.reason:"")+(e.from_version?" · 来自 v"+e.from_version:"")));
      if (["approve","confirm"].includes(e.action)) row.append(action("恢复为待审稿",async()=>{
        if (confirm("恢复后当前引用及确认将失效，需要重新审核授权。")) await change("restore",{restore_version:e.version});
      }));
      add(row);
    }
    for (const copy of view.copies) add(node("p","日稿审校副本 v"+copy.version+" · "+
      (copy.status==="active"?"可引用":"已失效，停止引用")));
    for (const e of view.feedback) add(node("p","日稿退回 v"+e.version+" · "+questions[e.reason]));
    const reason=node("input");
    reason.placeholder="撤权或否决的原因（仅本机）";
    reason.setAttribute("aria-label",reason.placeholder);
    const decide = (label,kind) => action(label,async()=>{
      if (!reason.value.trim()) return reason.focus();
      if (confirm(label+"后，旧引用和确认将失效。")) await change(kind,{reason:reason.value.trim()});
    });
    add(reason,decide("撤回授权","revoke"),decide("否决观点","reject"));
  }
  return list;
}
