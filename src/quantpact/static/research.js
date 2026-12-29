import {mountStudio} from "./studio.mjs?v=31d";
import {mountVersions} from "./checkpoints.mjs?v=17";
import {observation,exportFeedback,conflictNotice,saveAttempt,issueFields,copyAuthor,singleWriter,canRefresh,draftTopic,resetReview,allowExport} from "./review.mjs?v=20";
const id = name => document.getElementById(name);
const all = selector => Array.from(document.querySelectorAll(selector));
const {day,digest} = document.body.dataset;
const notify = message => { id("notice").textContent = message; };
import {showHealth} from "./health.mjs?v=27";
id("read-health").onclick=()=>showHealth(id("route-health"));
function navigate() {
  const target = ["#distribution", "#coverage", "#periods", "#lead", "#observations", "#findings"].includes(location.hash) ? id(location.hash.slice(1)) : null;
  const route = target ? "#" + target.closest("[data-view]").dataset.view : location.hash;
  const tab = all("nav a").find(a => a.hash && a.hash === route) || document.querySelector("nav a");
  for (const a of all("nav a")) {
    if (a === tab) a.setAttribute("aria-current","page");
    else a.removeAttribute("aria-current");
  }
  document.querySelector("h1").textContent = tab.textContent;
  for (const el of all("[data-view]")) el.hidden = "#"+el.dataset.view !== tab.hash;
  id("create").hidden = !day || tab.hash === "#write" || tab.hash === id("create").hash;
  id("scope-link").hidden = tab.hash === "#data";
  const empty = document.querySelector(".first-observation");
  if (empty) empty.hidden = tab.hash === "#data";
  document.title = tab.textContent + " · QuantPact";
  if (tab.hash === "#data") showHealth(id("route-health"));
  if (target) {
    target.focus({preventScroll:true});
    target.scrollIntoView();
  } else window.scrollTo(0,0);
}
window.addEventListener("hashchange",navigate);
navigate();
async function post(action,fields={}) {
  const response = await fetch("/api/market/"+action,{
    method:"POST",redirect:"error",headers:{"Content-Type":"application/json",
    "X-QuantPact":document.querySelector('[name="market-token"]').content},
    body:JSON.stringify({digest,day,format:"issue15",...fields})}).catch(() => {
      throw Error("未能连接工作台，请检查本机服务。");
    });
  if (!response.ok) {
    const detail = await response.json().catch(()=>({}));
    throw Object.assign(new Error(detail.detail || "操作失败，请刷新页面核对批次。"),
      {copy:detail.copy,version:detail.version,code:detail.code || (response.status<500?"REJECTED":null)});
  }
  return action === "export" ? response.blob() : response.json();
}
const go = date => location.assign("/"+(date ? "?day="+date : "")+location.hash);
let edited = false, editCount=0, inputAt=0, previewed=false;
function observe(kind,status,start){
  try{
    const token=document.querySelector('[name="market-token"]');
    if(token?.dataset.observing!=="1")return;
    const body=JSON.stringify(observation(kind,status,performance.now()-start));
    void fetch("/api/market/observations",{method:"POST",redirect:"error",
      headers:{"X-QuantPact":token.content,"Content-Type":"application/json"},body}).catch(()=>{});
  }catch{}
}
window.addEventListener("beforeunload",e=>{if(edited){e.preventDefault();e.returnValue=true;}});
if (day) id("day").onchange = e => go(e.target.value);
id("update").onclick = async () => {
  if (edited || studio?.dirty()) {notify("请等草稿保存完成或先保留尚未保存的内容。");return;}
  const started=editCount;
  id("update").disabled = true;
  id("notice").classList.add("pending");
  notify("正在采集市场数据，首次需要约一分钟，请稍候…");
  try {
    const state = await post("update");
    if(state.reason==="status_pending") notify(state.message);
    else if (state.message?.startsWith("更新未完成")) notify(state.message+"。请核对当前数据日期。");
    else if(canRefresh(started,editCount,edited || studio?.dirty())) go("");
    else notify("更新期间稿件有修改，本页已保留。请复制尚未保存的文字，再刷新核对批次。");
  } catch(e) {notify(e.message);}
  finally {id("update").disabled=false; id("notice").classList.remove("pending");}
};
id("recheck").onchange = async e => {
  const recheck=e.target.checked;
  try {
    await post("schedule",{recheck});
    notify(recheck?"历史回查已开启，下次符合条件的市场更新时执行。":"历史回查已关闭。");
  }catch(err){e.target.checked=!recheck;notify(err.message);}
};
id("auto").onchange = async e => {
  const automatic = e.target.checked;
  try { await post("schedule",{automatic}); notify(automatic?"市场自动更新已开启":"市场自动更新已暂停"); }
  catch(err) {e.target.checked=!automatic;notify(err.message);}
};
const studio = id("studio") ? mountStudio({post,day,digest,legacyDirty:()=>edited,observe}) : null;
if (day) {
  function choose(key) {
    if(studio?.active()) return studio.select(key);
    const radio=all("[name=topic]").find(el=>el.value===key);
    if(radio && !radio.checked) switchTopic(key);
  }
  for(const link of all("[data-compose]")) link.onclick=()=>choose(link.dataset.compose);
  const tip = document.querySelector(".graph-tip");
  for (const point of all(".graph a")) {
    const show = () => {
      tip.textContent = point.getAttribute("aria-label");
      tip.hidden = false;
    };
    const hide = () => { tip.hidden = true; };
    point.onmouseenter = point.onfocus = show;
    point.onmouseleave = point.onblur = hide;
  }
  if (id("pin")) {
    const button = id("pin"), picker = id("pin-type"), message = id("pin-status");
    const hint = message.textContent, pinned = new Set();
    const syncPin = () => {
      const saved = pinned.has(picker.selectedIndex);
      button.disabled = saved;
      button.textContent = saved ? "已跟踪" : "下期跟踪";
      message.textContent = saved ? "已记录，切换到后续日期即可核对。" : hint;
    };
    picker.onchange = syncPin;
    button.onclick = async () => {
      button.disabled = picker.disabled = true;
      message.textContent = "正在记录问题…";
      try {
        await post("pin", {question:picker.value, group:picker.selectedOptions[0].dataset.group});
        pinned.add(picker.selectedIndex);
        document.querySelector(".no-tracked")?.remove();
        syncPin();
      } catch (err) {
        button.disabled = false;
        message.textContent = err.message;
      } finally {
        picker.disabled = false;
      }
    };
  }
  const selection=()=>({cut:id("study-cut")?.value,group:id("study-group")?.value});
  function showCut(){
    const {cut,group}=selection();
    for(const row of all("[data-cut]")) row.hidden=row.dataset.cut!==cut;
    for(const row of all(".cross-row")) row.classList.toggle("chosen",row.dataset.group===group);
  }
  if(id("study-cut")){
    const initial=selection();
    id("study-cut").onchange=id("study-group").onchange=showCut;
    id("cross-reset").onclick=()=>{
      id("study-cut").value=initial.cut;
      id("study-group").value=initial.group;
      showCut();
    };
    showCut();
  }
  const studyBand=id("study-band");
  if(studyBand) {
    studyBand.onchange=()=>{
      const net=Number(studyBand.selectedOptions[0].dataset.net);
      for(const row of all("[data-band]"))row.classList.toggle("chosen",row.dataset.band===studyBand.value);
      id("history-flow").textContent=net?(net>0?"多出的 ":"减少的 ")+Math.abs(net)+" 家从哪来？":"上涨家数为何持平？";
    };
    studyBand.onchange();
  }
  async function ask(fields,label) {
    const block=document.createElement("article"), prompt=document.createElement("strong");
    const answer=document.createElement("p"), source=document.createElement("small");
    prompt.textContent=label;
    answer.textContent="正在核对所选批次…";
    block.append(prompt,answer,source);
    const answers = id("answers");
    answers.prepend(block);
    answers.scrollTop = 0;
    if (!answers.closest("[data-view]").hidden) {
      const rect = answers.getBoundingClientRect();
      if (rect.top < 0 || rect.top + innerHeight * .44 > innerHeight) {
        answers.focus({preventScroll:true});
        answers.scrollIntoView({block:"start"});
      }
    }
    const request = {...selection(),band:studyBand?.value,...fields};
    try {
      const result=await post("ask",request);
      answer.textContent=result.text;
      if(block === answers.firstElementChild && result.cut && id("study-cut")){
        id("study-cut").value=result.cut;
        id("study-group").value=result.group;
        showCut();
      }
      source.textContent=result.source;
      if(result.topic) {
        const link=document.createElement("a");
        link.href="#write";
        link.onclick=()=>result.cut?useScope(result):result.band?useBand(result.band):choose(result.topic);
        link.textContent=" 用此选题写稿 →";
        source.after(link);
        const list=document.createElement("details");
        list.className="sources";
        const summary=document.createElement("summary");
        summary.textContent="查看引用数据";
        list.append(summary);
        for (const f of result.facts) {
          const row=document.createElement("p");
          row.textContent=[f.scope,f.dates[0]+" 至 "+f.dates.at(-1),f.formula,f.reason||f.display,
              f.denominator!=null?"样本 "+f.denominator+(f.metric.startsWith("tail.history")?" 期":" 只"):"",f.source].filter(Boolean).join(" · ");
          list.append(row);
        }
        block.append(list);
      }
    } catch(e) {
      answer.textContent = e.message;
      const retry = document.createElement("button");
      retry.className = "control";
      retry.textContent = "重新提问";
      retry.onclick = () => { block.remove(); ask(request, label); };
      block.append(retry);
    }
  }
  for (const el of all("[data-ask]")) el.onclick=()=>ask({preset:el.dataset.ask},el.textContent);
  id("ask").onsubmit=e=>{
    e.preventDefault();
    const question=id("question").value.trim();
    if(question){ask({question,model_id:id("ask").dataset.model},question);id("question").value="";}
  };
  const fields=issueFields;
  const selected=()=>draftTopic(location.search,all("[name=topic]").map(el=>el.value));
  const boxes=()=>all("#review input");
  const status=message=>{id("saving").textContent=message;};
  let active=selected(), review="", revision=0, version=0, pending=false;
  let timer, saving=null, loading=false, conflict=false;
  function invalidate(){
    revision++;
    resetVersions();
    if(id("suggestion")) id("suggestion").textContent="";
    review="";
    pending=false;
    id("market-draft").replaceChildren();
    id("preview-tabs").hidden=true;
    id("review").hidden=true;
    resetReview(boxes());
    id("export").disabled=true;
    id("draft-message").textContent="请生成预览并核对当前稿件。";
  }
  const inputs=()=>({topic:active,version,...Object.fromEntries(fields.map(k=>[k,id(k).value]))});
  function lock(on){
    loading=on;
    for(const el of id("editor").elements) el.disabled=on;
  }
  function recovery(err,sentRevision=revision){
    conflict=["BATCH_CHANGED","DRAFT_CONFLICT","SAVE_UNCONFIRMED"].includes(err.code);
    if(err.code==="BATCH_CHANGED") invalidate();
    id("save-recovery").hidden=false;
    id("retry-save").hidden=conflict;
    status(conflictNotice(err,sentRevision,revision)+" 请先保留当前输入。");
  }
  id("copy-unsaved").onclick=async()=>{
    const buffer=id("copy-buffer");
    buffer.value=Object.values(copyAuthor(inputs())).join("\n\n");
    buffer.hidden=false;
    buffer.select();
    try {
      await navigator.clipboard.writeText(buffer.value);
      status("已复制作者文字，引用需要重新选择。");
    }catch{
      status("请手动复制选中的文字，引用需要重新选择。");
    }
  };
  id("check-latest").onclick=()=>window.open("/?day="+day+"&topic="+active+"#write","_blank","noopener");
  id("retry-save").onclick=()=>flush();
  const flush=singleWriter(async()=>{
    clearTimeout(timer);
    while(edited){
      if(conflict) return false;
      const current=revision, started=inputAt||performance.now();
      observe("browser_first","first",started);
      status("正在保存…");
      try{
        saving=saveAttempt({digest,day,format:"issue15",...inputs()},post,()=>current===revision,ms=>{
          status("工作区正在写入，文字已保留，稍后自动重试…");
          return new Promise(resolve=>setTimeout(resolve,ms));
        });
        const result=await saving;
        if(!result){observe("browser_save","canceled",started);continue;}
        observe("browser_save",current===revision?"confirmed":"canceled",started);
        version=result.version;
        if(current===revision){
          edited=false;
          id("save-recovery").hidden=true;
          status("已保存 · v"+version+" · "+result.saved.slice(11,19)+(result.protection==="failed"?" · 自动留点失败，请手动保留。":""));
        }
      }catch(err){
        observe("browser_save",err.code==="SAVE_UNCONFIRMED"?"unconfirmed":"failed",started);
        recovery(err,current);
        return false;
      }finally{saving=null;}
    }
    return true;
  });
  const resetVersions=mountVersions({id,post,inputs,lock,flush,copyAuthor,invalidate,
    state:()=>({topic:active,version,revision,busy:loading}),
    reload:()=>restore(active)});
  async function restore(topic){
    optionRequest++;
    lock(true);
    invalidate();
    try{
      const {current,history}=await post("restore",{topic});
      if(active!==topic || location.search.includes("topic=")){
        const url=new URL(location.href);
        url.searchParams.set("topic",topic);
        window.history.replaceState(null,"",url);
      }
      active=topic;
      previewed=false;
      for(const radio of all("[name=topic]")) radio.checked=radio.value===active;
      version=current?.version||0;
      for(const el of all("[data-titles]")) el.hidden=el.dataset.titles!==topic;
      const list=all("[data-titles]").find(el=>el.dataset.titles===topic);
      for(const key of ["extra","citation"]){
        const box=id(key);
        box.replaceChildren(new Option(key==="extra"?"不附加事实块":"插入已核对数字…",""));
        for(const [k,label] of JSON.parse(list.dataset.refs)) box.add(new Option(label,k));
      }
      const labels={volume:["成交变化幅度最大的组","换另一非空涨跌组核对"],board:["对照整体贡献与内部变化","对照板块内部变化最小的一组"],breadth:["对照前五个窗口","对照上一个窗口"]};
      id("angle").options[1].disabled=list.dataset.alternative!=="1";
      labels[topic]?.forEach((text,i)=>id("angle").options[i].text=text);
      const scope=id("feature-scope");
      scope.hidden=topic!=="volume" || scope.dataset.ready!=="1";
      id("other-angle").hidden=topic==="volume" || topic==="history";
      id("band-scope").hidden=topic!=="history";
      for(const key of fields) id(key).value=current?.edits[key]||"";
      if(topic==="history") id("band").value=current?.edits.band||id("band").dataset.default;
      if(!scope.hidden){
        id("cut").value=current?.edits.cut||"main";
        id("group").value=current?.edits.group||scope.dataset.default;
      }
      if(topic==="history" || current && (!scope.hidden || id("angle").value)) refreshOptions();
      const container=id("older");
      container.replaceChildren();
      for (const item of history) {
        const details=document.createElement("details");
        details.append(textNode("summary",(item.conflict?"冲突副本":item.lead?"旧批次":"旧版稿件")+" · "+item.saved.slice(0,16)+" · 只读"),
          textNode("p",["批次 "+item.digest.slice(0,12),...fields.map(k=>item.edits[k])].filter(Boolean).join("\n")));
        if(!current){
          const copy=textNode("button","复制作者文字为新稿","control");
          copy.type="button";
          copy.onclick=()=>{
            if(loading || edited || saving || version || active!==topic) return status("仅能复制到空白新稿。");
            for(const [key,value] of Object.entries(copyAuthor(item.edits))) id(key).value=value;
            id("notes").dispatchEvent(new Event("input",{bubbles:true}));
            status("已复制作者文字，旧数字需重新引用。");
          };
          details.append(copy);
        }
        container.append(details);
      }
      edited=false;
      conflict=false;
      id("save-recovery").hidden=true;
      status(current?"已恢复 v"+version+" · 请重新审校":"新稿 · 编辑后自动保存在本机");
      lock(false);
    }catch(err){
      status(err.message+" 暂停编辑，请刷新重试。");
    }
  }
  async function switchTopic(topic){
    if(loading || !topic || topic===active) return;
    lock(true);
    if(await flush()) await restore(topic);
    else {
      for(const radio of all("[name=topic]")) radio.checked=radio.value===active;
      lock(false);
    }
  }
  let optionRequest=0;
  async function refreshOptions(){
    const serial=++optionRequest,topic=active;
    const list=all("[data-titles]").find(el=>el.dataset.titles===topic);
    const buttons=Array.from(list.querySelectorAll("button"));
    for(const b of buttons)b.disabled=true;
    try{
      const result=await post("feature-options",{topic,band:id("band").value,cut:id("cut").value,group:id("group").value,angle:id("angle").value});
      if(serial!==optionRequest || topic!==active)return;
      buttons.forEach((b,i)=>{b.textContent=result.titles[i];b.disabled=false;});
      list.querySelector("p").textContent=result.summary||"样本不足，使用简报。";
      if(topic==="history")list.querySelectorAll("p")[1].textContent=result.comparison;
      list.querySelector("small").textContent=result.counter;
    }catch(err){if(serial===optionRequest && topic===active) list.querySelector("p").textContent=err.message;}
  }
  async function useBand(band){
    if(studio?.active()) return studio.select("history",{band});
    if(loading || !band)return;
    await switchTopic("history");
    if(loading || active!=="history" || conflict || id("band").value===band)return;
    id("band").value=band;
    id("band").dispatchEvent(new Event("input",{bubbles:true}));
  }
  if(id("history-write"))id("history-write").onclick=()=>useBand(studyBand.value);
  async function useScope({group,cut}){
    if(studio?.active()) return studio.select("volume",{group,cut});
    if(loading || !group){notify("请先选择有效的观察组，等草稿加载完毕后再带入。");return;}
    await switchTopic("volume");
    if(loading || active!=="volume" || conflict)return;
    if(id("group").value===group && id("cut").value===cut)return;
    id("group").value=group;
    id("cut").value=cut;
    id("cut").dispatchEvent(new Event("input",{bubbles:true}));
  }
  if(id("cross-write")) id("cross-write").onclick=()=>useScope(selection());
  if(active) restore(active);
  let target="notes";
  for(const key of fields.slice(0,4)) id(key).onfocus=()=>{target=key;};
  id("citation").onchange=e=>{
    if(!e.target.value) return;
    const field=id(target);
    field.setRangeText("{{"+e.target.value+"}}",field.selectionStart,field.selectionEnd,"end");
    e.target.value="";
    field.focus();
    field.dispatchEvent(new Event("input",{bubbles:true}));
  };
  id("editor").oninput=e=>{
    if(e.target.name==="topic"){switchTopic(e.target.value);return;}
    if(e.target.id==="citation") return;
    if(["group","cut","angle","band"].includes(e.target.id)){
      const options=all(".titles:not([hidden]) button");
      if(options.some(b=>b.textContent===id("title").value))id("title").value="";
      refreshOptions();
    }
    editCount++;
    inputAt=performance.now();
    edited=true;
    invalidate();
    status(conflict?"当前输入尚未保存，请先复制文字并核对已存稿。":"尚未保存");
    clearTimeout(timer);
    timer=setTimeout(flush,600);
  };
  id("reload-draft").onclick=()=>{
    if(loading || saving) return;
    if(!edited || confirm("恢复会替换当前输入，请先留存尚未保存的文字。")) {
      clearTimeout(timer);
      restore(active);
    }
  };
  if(id("suggest")) id("suggest").onclick=async()=>{
    const start=revision;
    const label=id("suggestion");
    label.textContent="仅发送题型和信号状态…";
    try{
      const {choice}=await post("suggest",{topic:active});
      if(start!==revision) return;
      label.textContent=choice?"建议"+(choice.order?"对照在前":"发现优先")+"，采用"+(choice.title==="question"?"提问":"直陈")+"标题。":"本机建议不可用，沿用规则和当前设置。";
    }catch(err){label.textContent=err.message;}
  };
  id("editor").onsubmit=async e=>{
    e.preventDefault();
    if(loading) return;
    lock(true);
    if(!await flush()){lock(false);return;}
    invalidate();
    const request=revision;
    try{
      const previewAt=performance.now();
      const result=await post("preview",inputs());
      observe("browser_preview",previewed?"retry":"first",previewAt);
      previewed=true;
      if(request!==revision) return;
      showArticle(result);
      pending=result.pending.length>0;
      review=result.review;
      id("review").hidden=pending;
      id("draft-message").textContent=pending?"待复核 · "+result.pending.join("、")+"。请检查措辞，手填数字需改用引用。":"请逐项核对，修改后需重新预览。";
      if(innerWidth<1130) id("draft-message").scrollIntoView();
    }catch(err){
      if(err.code==="BATCH_CHANGED") recovery(err);
      id("draft-message").textContent=err.message;
    }
    finally{lock(false);}
  };
  id("review").onchange=()=>{id("export").disabled=!allowExport(review,pending,boxes());};
  id("export").onclick=async()=>{
    if(!allowExport(review,pending,boxes())) return;
    const request=revision;
    id("export").disabled=true;
    const exportAt=performance.now();
    try {
      const blob=await post("export",{...inputs(),review,checks:boxes().map(el=>el.checked)});
      const a=document.createElement("a");
      a.href=URL.createObjectURL(blob);a.download="QuantPact-私人审校-"+day+".md";
      a.click();
      observe("browser_export","confirmed",exportAt);
      setTimeout(()=>URL.revokeObjectURL(a.href),10000);
      if(request===revision) id("draft-message").textContent="本机已归档，已请求浏览器下载。";
    }catch(err){
      observe("browser_export",err.code && err.code!=="EXPORT_UNCONFIRMED"?"failed":"unconfirmed",exportAt);
      const feedback=exportFeedback(err, request, revision);
      if (!feedback.invalidate) {
        id("last-export-notice").textContent=feedback.message;
        return;
      }
      invalidate();
      if(err.code==="BATCH_CHANGED") recovery(err);
      id("draft-message").textContent=feedback.message;
    }
    if(request===revision) id("export").disabled=!allowExport(review,pending,boxes());
  };
}

function textNode(tag,text,cls) {
  const node=document.createElement(tag);
  node.textContent=text;
  if (cls) node.className=cls;
  return node;
}
function renderChart(chart){
  const figure=document.createElement("figure");
  figure.className="print-chart";
  const {headers,rows,kind}=chart;
  if(kind==="cross"){
    figure.append(textNode("b","成交额净变化 · 亿元"));
    const scale=Math.max(...chart.values.flat().map(Math.abs),0.001);
    rows.forEach((row,j)=>{
      figure.append(textNode("b",row[0],"group-name"));
      chart.values[j].forEach((val,i)=>{
        const bar=textNode("div","","metric-bar");
        const track=textNode("span","","axis");
        const mark=document.createElement("i");
        const width=50*Math.abs(val)/scale;
        mark.style.width=width+"%";
        mark.style.left=(val<0?50-width:50)+"%";
        mark.style.background=val<0?"#087a62":"#d8484d";
        if(!i) mark.style.opacity=".48";
        track.append(mark);
        bar.append(textNode("small",i?"剔除后":"剔除前"),track,textNode("small",row[i+1]));
        figure.append(bar);
      });
    });
  } else if(kind==="volume" && !chart.deep){
    for(const i of [1,2]){
      const vals=rows.map(row=>row[i]==="—"?0:parseFloat(row[i]));
      const min=Math.min(...vals), max=Math.max(...vals);
      const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
      svg.setAttribute("viewBox","0 0 380 83");
      svg.setAttribute("aria-label",headers[i]+"，逐日数值见下表");
      svg.setAttribute("role","img");
      const line=document.createElementNS(svg.namespaceURI,"polyline");
      const points=vals.map((v,j)=>[5+j*370/(rows.length-1),max===min?41:77-70*(v-min)/(max-min)]);
      line.setAttribute("points",points.map(p=>p.join(",")).join(" "));
      line.setAttribute("fill","none");
      line.setAttribute("stroke",i===1?"#275ee8":"#088274");
      line.setAttribute("stroke-width","2.5");
      svg.append(line);
      points.forEach(([x,y],j)=>{
        const dot=document.createElementNS(svg.namespaceURI,"circle");
        dot.setAttribute("cx",x);dot.setAttribute("cy",y);dot.setAttribute("r","3");
        dot.setAttribute("fill",line.getAttribute("stroke"));
        const label=document.createElementNS(svg.namespaceURI,"title");
        label.textContent=rows[j][0]+" · "+rows[j][i];
        dot.append(label);svg.append(dot);
      });
      figure.append(textNode("b",headers[i]+" · "+rows[vals.indexOf(min)][i]+" 至 "+rows[vals.indexOf(max)][i]),svg);
    }
    figure.append(textNode("small",rows[0][0]+" 至 "+rows.at(-1)[0]+" · 各图纵轴独立"));
  } else {
    for(const i of kind==="board" && !chart.deep?[1,3]:[1]){
      const vals=rows.map(row=>row[i]==="—"?0:parseFloat(row[i]));
      const signed=(kind==="board" || kind==="volume" || kind==="history") && i===1;
      const scale=i===3 || (chart.deep && kind==="breadth")?100:Math.max(...vals.map(Math.abs),0.001);
      figure.append(textNode("b",signed && kind==="board"?(chart.deep?"整体贡献 / 内部变化":"等权均值 / 中位数"):headers[i]));
      rows.forEach((row,j)=>{
        const bar=textNode("div","","metric-bar");
        const track=textNode("span","",signed?"axis":"");
        const mark=document.createElement("i");
        const width=Math.abs(vals[j])/scale*(signed?50:100);
        mark.style.width=width+"%";
        mark.style.left=(signed?(vals[j]<0?50-width:50):0)+"%";
        if(vals[j]<0) mark.style.background="#00876c";
        track.append(mark);
        bar.append(textNode("small",kind==="history"?row[0]+" ("+row[2]+")":row[0]),track,textNode("small",row[i]+(signed && kind==="board"?" / "+row[2]:"")));
        figure.append(bar);
      });
    }
  }
  if(chart.participation?.length){
    const count=chart.participation.reduce((sum,r)=>sum+parseInt(r[1]),0);
    figure.append(textNode("b","成交额增减家数"));
    for(const [name,value] of chart.participation){
      const row=textNode("div","","metric-bar");
      const track=document.createElement("span"), mark=document.createElement("i");
      mark.style.width=(100*parseInt(value)/count)+"%";
      track.append(mark);
      row.append(textNode("small",name),track,textNode("small",value));
      figure.append(row);
    }
  }
  figure.append(textNode("figcaption",chart.caption),textNode("small","Tushare Pro daily · "+day+" · 沪深样本"));
  const details=textNode("details","","scroll");
  details.append(textNode("summary","查看图表数据与样本数"));
  const table=document.createElement("table");
  for(const [i,row] of [headers,...rows].entries()){
    const tr=document.createElement("tr");
    row.forEach(v=>tr.append(textNode(i?"td":"th",v)));
    table.append(tr);
  }
  details.append(table);
  figure.append(details);
  return figure;
}
function showArticle(result,audit=false){
  id("preview-tabs").hidden=!result.reader;
  for(const [key,mode] of [["reader-view",false],["audit-view",true]]){
    id(key).setAttribute("aria-pressed",String(audit===mode));
    id(key).onclick=()=>showArticle(result,mode);
  }
  const draft=id("market-draft");
  draft.replaceChildren();
  if(!audit && result.reader && result.audit_warning) draft.append(textNode("p",result.audit_warning));
  if(audit && result.mode==="deep" && result.sections){
    const next=result.sections.find(c=>c.role==="next");
    if(next) draft.append(textNode("small","下期问题 · "+next.text,"next-question"));
  }
  for(const [index,block] of result.blocks.entries()){
    if(!audit && result.reader && block==="## 数据范围与复核"){
      if(result.mode==="brief" && result.chart.deep) draft.append(renderChart(result.chart));
      break;
    }
    if(!result.chart.deep && index===result.chart_index+1) continue;
    if(index===result.chart_index) draft.append(renderChart(result.chart));
    else if(block.startsWith("| 档位 |")) {
      draft.append(textNode("pre",block,"exact-table"));
    }
    else if(result.chart.deep && block.startsWith("| ")) {
      if(result.mode==="brief") draft.append(renderChart(result.chart));
    }
    else if(result.sections?.some(c=>c.role==="answer" && c.text===block)) {
      draft.append(textNode("small","主判断"),textNode("p",block,"lead-answer"));
    }
    else if(block.startsWith("# ")) draft.append(textNode("h2",block.slice(2)));
    else if(block.startsWith("## ")) draft.append(textNode("h3",block.slice(3)));
    else draft.append(textNode(block.startsWith("批次摘要")?"small":"p",block));
  }
}
for(const el of all(".study-chart")) el.append(renderChart(JSON.parse(el.dataset.chart)));
for(const el of all(".titles button")) el.onclick=()=>{
  id("title").value=el.dataset.insert||el.textContent;
  id("title").dispatchEvent(new Event("input",{bubbles:true}));
};
