// A fence is an opaque read reference. Only the owner-side host supplies reader data.
type Version = {job_id: string; revision: number};
type ElementFactory = (tag: string, props: object | null, ...children: any[]) => any;
type Picture = {file: string; alt: string; caption: string; title: string};
type Reader = {
  title: string; summary: string; notice: string; cover_alt: string; footer: string; byline: string;
  blocks: {heading: string; paragraphs: string[]; figures: Picture[]}[];
};
type Edition = Version & {issue_day?:string; as_of?:string; edition?:"daily"|"weekly"|"explain"; style?:string; synthetic: boolean; reason: string; reader: Reader; images: Record<string,string>};

export function parseFence(code: string): Version | null {
  if (typeof code !== "string" || code.length > 160) return null;
  const match = /^\s*\{\s*"job_id"\s*:\s*"([a-f0-9]{32})"\s*,\s*"revision"\s*:\s*([1-9]\d{0,9})\s*\}\s*$/.exec(code);
  return match && Number(match[2]) <= 2147483647 ? {job_id: match[1], revision: Number(match[2])} : null;
}

function showPicture(doc: Document, src: string, alt: string) {
  const dialog = doc.createElement("dialog");
  dialog.setAttribute("aria-label", "查看大图 · " + alt);
  dialog.style.cssText = "margin:auto;padding:12px;border:0;border-radius:12px;background:Canvas;color:CanvasText;" +
    "max-width:96vw;max-height:94vh;box-shadow:0 10px 80px #0007;box-sizing:border-box";
  const close = doc.createElement("button");
  close.type = "button";
  close.textContent = "关闭大图";
  close.style.cssText = "display:block;margin:0 0 10px auto;border:1px solid #8888;border-radius:6px;" +
    "padding:6px 12px;cursor:pointer;background:transparent;color:inherit";
  const controls = doc.createElement("div");
  controls.style.cssText = "display:flex;gap:8px";
  const zoom = doc.createElement("button");
  zoom.type = "button";
  zoom.style.cssText = close.style.cssText;
  controls.append(zoom, close);
  const viewport = doc.createElement("div");
  viewport.style.cssText = "max-width:calc(96vw - 24px);max-height:72vh;overflow:auto;overscroll-behavior:contain";
  const image = doc.createElement("img");
  image.src = src;
  image.alt = alt;
  let enlarged = false;
  function resize() {
    image.style.cssText = enlarged
      ? "display:block;max-width:none;max-height:none;width:auto;height:auto"
      : "display:block;width:min(1600px,calc(96vw - 24px));max-height:72vh;height:auto;object-fit:contain";
    zoom.textContent = enlarged ? "适应窗口" : "查看原图";
    zoom.setAttribute("aria-pressed", String(enlarged));
  }
  resize();
  zoom.onclick = () => { enlarged = !enlarged; resize(); };
  viewport.append(image);
  dialog.append(controls, viewport);
  close.onclick = () => dialog.close();
  dialog.onkeydown = event => {
    if (event.key === "Escape") { event.preventDefault(); dialog.close(); }
  };
  dialog.onclose = () => dialog.remove();
  doc.body.append(dialog);
  dialog.showModal();
}

export function renderArticle(h: ElementFactory, edition: Edition) {
  const {reader, images} = edition;
  const muted = {fontSize: "0.9em", color: "#455a57", lineHeight: 1.65};
  const heading = {fontFamily: "'Songti SC','Noto Serif CJK SC',serif", lineHeight: 1.4, color: "#103c36"};
  function picture(file: string, alt: string) {
    const png = images[file];
    if (!/^(cover|0[1-5])\.png$/.test(file) || !/^iVBORw0KGgo[A-Za-z0-9+/]*={0,2}$/.test(png)) {
      throw Error("图文版本校验失败");
    }
    const src = "data:image/png;base64," + png;
    return h("button", {type:"button", "aria-label":"放大查看 · " + alt, title:"点击放大",
      style:{width:"100%", display:"block", border:0, padding:0, margin:0, background:"none", cursor:"zoom-in"},
      onClick:(event: any) => { event.stopPropagation(); showPicture(event.currentTarget.ownerDocument, src, alt); }},
      h("img", {src, alt, style: {width:"100%", maxWidth:"100%", height:"auto", display:"block", margin:0}}));
  }
  return h("article", {lang: "zh-CN", style: {
    boxSizing: "border-box", maxWidth: "42em", margin: "1em auto", padding: "clamp(12px,4%,32px)",
    color: "#1c302e", background: "#fcfbf7", lineHeight: edition.style==="compact"?1.6:1.9, fontSize:edition.style==="compact"?"16px":"17px",
    overflowWrap: "anywhere", whiteSpace: "normal", borderTop: "3px solid #205850",
  }},
    h("div", {style: muted}, "每日图文 · 第 " + edition.revision + " 版 · 点击图片放大"),
    edition.issue_day && edition.edition && h("div", {style:muted},
      edition.issue_day + " · " + ({daily:"日刊", weekly:"休市复盘", explain:"指标解释"})[edition.edition]
      + " · 沪深样本截至 " + edition.as_of),
    h("strong", {style: {color: "#8c440b", fontSize:"0.9em"}},
      edition.synthetic ? reader.notice + " · 待人工核对" : edition.reason),
    h("h1", {style: {...heading, fontSize: "1.7em", margin: ".6em 0"}}, reader.title),
    !edition.synthetic && h("div", {style: muted}, reader.notice),
    h("p", {style: {fontSize: "1.05em", margin: "1em 0"}}, reader.summary),
    picture("cover.png", reader.cover_alt),
    ...reader.blocks.map(block => h("section", null,
      h("h2", {style: {...heading, fontSize: "1.3em", margin: "1.6em 0 .7em"}}, block.heading),
      ...block.paragraphs.map(text => h("p", {style: {margin: ".85em 0"}}, text)),
      ...block.figures.map(fig => h("figure", {style: {margin: "1.2em 0"}},
        picture(fig.file, fig.alt),
        h("figcaption", {style: {...muted, paddingTop: ".6em"}}, fig.caption))))),
    reader.byline && h("p", null, reader.byline),
    h("footer", {style: {...muted, marginTop: "1em"}}, reader.footer));
}

// At three seconds per poll, allow each 300 s lease 30 s of dispatch overhead.
// Both reviewers and one empty-timeout recovery share a single stage key.
type Receipt = Version & {
  stage: string; route?:string; notes: string[]; budget: {model_left:number; repairs_left:number};
};
export function waitForStage() {
  let key = "", polls = 0;
  return ({revision,stage}: Pick<Receipt, "revision" | "stage">) => {
    const next = revision + ":" + stage;
    if (next !== key) { key = next; polls = 0; }
    return ++polls >= (stage === "critique" ? 440 : 110);
  };
}

// Never present an old fence as the current approval queue. A refresh is
// deliberate so that another reader's confirmation cannot erase a local edit.
export function readerSnapshot(view: any) {
  return view.stage === "ready" ? {...view, stage:"snapshot",
    reason:"本版已完成独立审校。确认进度以会话顶部「查看日稿」为准，也可点「刷新版本」核对。"} : view;
}

export function renderReceipt(h: ElementFactory, view: Receipt) {
  const labels: Record<string,string> = {
    waiting:"等待行情", researching:"核验选题", copy:"撰写初稿", repair:"定向返修",
    critique:"独立审校", checking:"核对图文", ready:"待作者确认", private_only:"人工复核",
    snapshot:"本机预览快照", syncing:"正在处理草稿", sync_unknown:"草稿回执待核对", saved_draft:"已存草稿",
    history:"历史版本", stale:"批次已变", cancelled:"已取消", paused:"已暂停",
  };
  if (view.route === "mock") labels.saved_draft = "本机模拟已存草稿";
  const title = [labels[view.stage] ?? "任务状态", "第 " + view.revision + " 版",
    "写作与终审剩余 " + view.budget.model_left + " 个名额", "返修剩余 " + view.budget.repairs_left + " 次",
    "事实复核、修订裁定与超时恢复另计"].join(" · ");
  return h("aside", {style:{fontSize:".92em", lineHeight:1.65, margin:"1em 0"}},
    h("div", null, title),
    view.notes.length > 0 && h("details", {open:true},
      h("summary", null, "本机核对事项"),
      h("ul", null, ...view.notes.map(note => h("li", null, note)))));
}

// Start each interval on a visible article, excluding pending work and earlier versions.
export function readingTimer() {
  let key = "", start = 0;
  return (view:Version & {reader?:unknown}, now=Date.now()) => {
    if (!view.reader) { key = ""; return 0; }
    const next = view.job_id + ":" + view.revision;
    if (key !== next) { key = next; start = now; }
    return Math.max(0, Math.min(86400, Math.floor((now-start)/1000)));
  };
}

// Only verified owner RPC replies reach this panel. The fence supplies no action or form values.
export function renderEditor(h: ElementFactory, view: any, navigate: (rev:number)=>void,
                             save: (action:string, value:object)=>void, elapsed=readingTimer()) {
  const {revision, current_revision:head, previous, editable, recoverable} = view;
  elapsed(view);
  if (!previous) return null;
  const names:Record<string,string> = {
    topic:"选题", alternatives:"备选标题", title:view.prose?.cover_line ? "标题" : "标题与封面", cover_line:"封面标题", summary:"摘要", lead:"开头", observation:"主证据", comparison:"对照",
    context:"历史检索", caution:"限制", follow_up:"结尾", cover:"封面", style:"版式",
    "chart.observation":"图一", "chart.comparison":"图二", "chart.context":"图三",
  };
  const button = (label:string, run:()=>void) => h("button",{type:"button", key:label,
    style:{border:"1px solid #738f8988", borderRadius:6, padding:"4px 10px", margin:"3px 6px 3px 0",
      maxWidth:"calc(100% - 6px)", boxSizing:"border-box", whiteSpace:"normal", overflowWrap:"anywhere",
      color:"inherit", background:"transparent", cursor:"pointer", textAlign:"left"},
    onClick:(e:any)=>{e.stopPropagation(); if (e.nativeEvent?.isTrusted === true) run();}},label);
  const group = (label:string,...children:any[]) => h("details",{style:{padding:".25em 0"}},
    h("summary",{style:{cursor:"pointer", fontWeight:600}},label),...children);
  const review = {current:null as HTMLInputElement|null};
  const revise = (patch:any) => save("revise", {patch, review:patch.op !== "topic" && !!review.current?.checked});
  const restore = (revision:number) => revise({op:"restore", revision});
  const other = head && head !== revision;
  const history = previous.length > 0 && group("版本记录",
    ...previous.map((v:number)=>h("div",{key:v},
      button("查看第 "+v+" 版",()=>navigate(v)),
      (editable || recoverable) && button("恢复第 "+v+" 版",()=>restore(v)))));
  const tools = [other && button("查看当前版 · 第 "+head+" 版",()=>navigate(head)),
    (editable || recoverable) && previous.length > 0 && button("恢复上版 · 第 "+previous[0]+" 版",()=>restore(previous[0])),
    button("刷新版本",()=>navigate(revision)), history];
  if (editable) {
    const lastCall = view.budget.model_left === 1;
    const consent = {current:null as HTMLInputElement|null};
    const switchTopic = (rank:number) => {
      if (lastCall && !consent.current?.checked) return;
      revise({op:"topic",rank,accept_private:lastCall});
    };
    const fields = ["title","summary","lead","observation","comparison","context","caution","follow_up",
                    ...(view.prose.cover_line ? ["cover_line"] : [])]
      .flatMap(id=>[view.prose[id]].flat().map((text,index)=>({id,index,text})));
    const selected = {current:null as HTMLSelectElement|null};
    const text = {current:null as HTMLTextAreaElement|null};
    const reason = {current:null as HTMLSelectElement|null};

    const write = () => {
      const {id,index} = fields[Number(selected.current!.value)];
      const value = text.current!.value.trim();
      revise(id === "title" ? {op:"title",text:value} : {op:"paragraph",block_id:id,paragraph:index+1,text:value});
    };
    const charts = ["observation","comparison","context"].map((id,n) => h("div",{key:id},"图 "+(n+1)+" · "+names[id]+" ",
      button("换读图说明",()=>revise({op:"chart",block_id:id,variant:"method"})),
      id==="context" && view.common && button("改看共同样本",()=>revise({op:"chart",block_id:id,variant:"common"})),
      button("用原图",()=>revise({op:"chart",block_id:id,variant:"original"}))));
    const rate = (rating:string) => save("feedback",{rating, reason:reason.current!.value || null,
      seconds:elapsed(view)});
    const counts = (values:any) => Object.entries(values).map(([k,v])=>k+" "+v).join("、") || "暂无";
    const {week,ratings,issues,seconds} = view.week;
    tools.unshift(group("修改第 "+revision+" 版",
        h("p",null,"仅改选中的文字，事实句由本机保留。每次保存生成新版本，原确认失效。"),
        view.prose.alternatives && group("备选标题", ...view.prose.alternatives.map((title:string,n:number)=>
          h("p",{key:n},title))),
        h("select", {ref:selected,style:{maxWidth:"100%"},"aria-label":"修改位置",defaultValue:"2",
          onChange:(e:any)=>{text.current!.value = fields[Number(e.target.value)].text;}},
          ...fields.map(({id,index},n)=>h("option",{key:n,value:String(n)},names[id]+
            (Array.isArray(view.prose[id])?" · 第 "+(index+1)+" 段":"")))),
        h("textarea",{ref:text,defaultValue:view.prose.lead,rows:4,"aria-label":"修改文字",
          style:{display:"block",padding:8,margin: "6px 0",width:"100%",boxSizing:"border-box",
            font:"inherit", color:"inherit",background:"transparent",border:"1px solid #738f8988",borderRadius:6}}),
        button("保存文字",write),
        button(view.style==="compact"?"恢复舒展版式":"改为紧凑版式",
          ()=>revise({op:"style",style:view.style==="compact"?"plain":"compact"})),
        group("更换图位",...charts),
        group("更换题目",view.topics.length && view.budget.model_left
          ? h("div",null,"换题后发送「今天的稿子」，重新写作并沿用本期额度。",
            lastCall && h("label",{style:{display:"block"}},
              h("input",{ref:consent,type:"checkbox","aria-label":"接受仅供私人查看"}),
              " 仅余一次写作额度。用完后无法独立审校。我接受换题稿及此后恢复的版本仅供私人查看，不能存入草稿箱。"),
            ...view.topics.map((topic:any)=>button("第 "+topic.rank+" 题 · "+topic.question,
              ()=>switchTopic(topic.rank))))
          : h("p",null,"没有其他合格题目或本期写作额度已用完。"))));
    if (!view.synthetic && view.budget.model_left > 0) tools.push(h("label",{style:{display:"block"}},
      h("input",{ref:review,type:"checkbox"})," 改稿或恢复后申请独立审校。保存后发送「今天的稿子」启动，默认仅人工核对。"));
    tools.push(group("反馈与本周记录",
      h("p",null,"点击评分即同意仅在本机保存当版题型、改动类型、评分、原因和本版展示至评分的用时。再评会替换原记录。"),
      h("select",{ref:reason,style:{maxWidth:"100%"},"aria-label":"可选原因"},h("option",{value:""},"选择原因（可选）"),
        ...["重复选题","误报","事实修正","删图","改稿耗时","文风","其他"].map(v=>h("option",{key:v,value:v},v))),
      h("div",null,...["采用","小改","重写","弃用"].map(v=>button(v,()=>rate(v)))),
      h("div",null,week+" · "+counts(ratings)+" · 累计 "+seconds+" 秒"),
      h("div",null,"常见问题 · "+counts(issues))));
  }
  if (view.comparison_unavailable) tools.unshift(h("div",null,"上版未通过当前核验，无法对照。"));
  if (view.changes?.length) {
    const label = (change:any) => names[change.field] + (change.paragraph ? "第 "+change.paragraph+" 段" : "");
    tools.unshift(group("与第 "+previous[0]+" 版相比 · "+view.changes.map(label).join("、"),
      ...view.changes.map((change:any)=>h("div",{key:label(change),style:{margin:"8px 0"}},
        h("strong",null,label(change)), h("div",null,"原文　",change.before), h("div",null,"本版　",change.after)))));
  }
  return h("aside",{key:revision,style:{lineHeight:1.65,fontSize:".94em",padding:"10px 0",
    minWidth:0,maxWidth:"100%",overflowWrap:"anywhere",whiteSpace:"normal"}},...tools);
}
