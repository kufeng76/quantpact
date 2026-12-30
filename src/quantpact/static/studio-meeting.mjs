import {node} from "./studio-reader.mjs?v=31d";

export function meetingDesk({api, modal, panel, button, run}) {
  function show(view) {
    modal("每日选题会 · " + view.day);
    const submit = async (action, fields = {}) => {
      try {
        const request = {action, stamp:view.stamp, ...fields};
        show(await api("meeting", {request}));
      } catch (error) {
        panel.replaceChildren(actionButton("重新核验", open));
        throw error;
      }
    };
    const actionButton = (label, fn) => button(label, run(fn));
    const choose = (parent, name, values) => {
      const label=node("label", name), el=node("select");
      for (const value of values) el.add(new Option(value,value));
      label.append(el);
      parent.append(label);
      return el;
    };
    const text = (parent, name) => {
      const field=node("label",name), el=node("input");
      field.append(el);
      parent.append(field);
      return el;
    };
    panel.append(node("p", (view.synthetic?"合成演练 · ":"")+
      "仅限本机审校。先定一句判断，再选写法。重新选题、改图或恢复后须重新审阅。","st-memo-note"));
    if (view.article) {
      const frame=node("iframe");
      frame.title="读者预览";
      frame.sandbox="";
      frame.srcdoc=view.html;
      frame.className="st-meeting-reader";
      const trace=node("details"), v={version:view.version};
      trace.append(node("summary","核对图文依据"),node("p",view.claim),
        node("pre",JSON.stringify(view.trace,null,2)));
      panel.append(node("h3","第 "+view.version+" 版 · "+({写:"待独立复核",复核:"待主编终审",终审:"主编已审"})[view.state]),frame,trace);
      if (view.review) panel.append(node("p",view.review.isolation+" · "+view.review.reviewer+"　"+view.review.basis,"st-memo-note"));
      if (view.state==="写") {
        const review=node("details","","st-meeting-fields");
        review.append(node("summary","登记已完成的独立复核"));
        const writer=text(review,"主笔"), reviewer=text(review,"复核人"), basis=text(review,"复算方法与反证");
        const isolation=choose(review,"复核方式",["人工复核","独立会话"]);
        review.append(actionButton("已独立核对原题、图文和限制",()=>submit("复核",{...v,review:{
          writer:writer.value,reviewer:reviewer.value,basis:basis.value,isolation:isolation.value,independent:true}})));
        panel.append(review);
      } else if (view.state==="复核") {
        panel.append(actionButton("主编确认本版",()=>submit("终审",v)));
      }
      panel.append(actionButton("否决本版",()=>submit("否决",v)));
    } else if (view.history.length) {
      const last=view.history.at(-1);
      panel.append(node("p",last.action+" · "+last.question+"　"+last.reason,"st-memo-note"));
    }
    if (!view.cards.some(c=>c.suggest==="写")) panel.append(node("p","本期无合格新稿，只留取舍记录。","st-alert"));
    for (const card of view.cards) {
      const box=node("details","","st-plan-card st-meeting-fields");
      box.append(node("summary",card.suggest+" · "+card.question),node("small",card.genre));
      for (const [name,key] of [["读者困惑","puzzle"],["发现","finding"],["反证","counter"],["限制","limit"],
          ["取舍理由","reason"],["读完带走","takeaway"]]) {
        if (card[key]) box.append(node("p", name+"　"+card[key]));
      }
      const key=card.key;
      if (card.suggest==="写") {
        for (const claim of card.claims) box.append(actionButton("判断　"+claim,()=>{
          modal("选择写法 · "+card.genre);
          const form=node("div","","st-meeting-fields");
          form.append(node("h3",card.question),node("p",claim,"st-memo-note"));
          const lead=choose(form,"开头",card.corrects?["直说","提问","纠错"]:["直说","提问"]);
          const tone=choose(form,"语气",card.humor?["认真","自嘲"]:["认真"]);
          const length=choose(form,"篇幅",["短稿","深度"]);
          const charts=choose(form,"图数",card.charts===2?["1","2"]:["1"]);
          const type=choose(form,"展示",["条形图","表格"]);
          form.append(actionButton("写成待审稿",()=>submit("写",{key,layout:{claim,lead:lead.value,
            length:length.value,tone:tone.value,charts:Number(charts.value),form:type.value}})),
            actionButton("返回选题",()=>show(view)));
          panel.append(form);
        }));
      }
      const actions=node("div");
      for (const name of ["追","存","弃"]) actions.append(actionButton(name,()=>submit(name,{key})));
      box.append(actions);
      panel.append(box);
    }
    const custom=node("details","","st-meeting-fields st-plan-card");
    custom.append(node("summary","另有原题 · 退回研究"));
    const question=text(custom,"读者原题"), gap=text(custom,"还缺什么对照或核实");
    custom.append(actionButton("保存追问",()=>submit("追",{question:question.value,gap:gap.value})));
    panel.append(custom,node("h3","本期取舍 · "+view.history.length));
    for (const item of view.history.slice().reverse()) {
      const row=node("div","","st-memo-row");
      row.append(node("span","第 "+item.version+" 条 · "+item.action+"　"+item.question+"　"+item.reason+
        (item.related?.length?"　同题记录 "+item.related.join("、"):"")));
      if (item.restorable) row.append(actionButton("恢复为待审稿",()=>submit("恢复",{version:item.version})));
      panel.append(row);
    }
  }
  const open=async()=>show(await api("meeting",{request:{}}));
  return open;
}
