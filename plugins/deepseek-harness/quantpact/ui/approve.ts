// Mounted exclusively under the session header's owner dialog, never in a chat fence.
export function renderApproval(h: ElementFactory, view: any, save: (action:string, value:object)=>void) {
  const {offer, reader, revision, images, changes, previous} = view;
  if (["syncing","sync_unknown","saved_draft"].includes(view.stage)) {
    return h("p", {role:"status"}, view.reason,
      view.stage === "sync_unknown" && view.recheck && h("button", {type:"button", onClick:(event:any)=>{
        event.stopPropagation();
        if (event.nativeEvent?.isTrusted && event.currentTarget.closest("dialog[open]")?.open) {
          save("recheck_draft", {});
        }
      }}, "仅核对已有草稿，不重发"));
  }
  if (view.stage !== "ready" || view.synthetic || !reader || revision !== view.current_revision) return null;
  if (view.comparison_unavailable) return h("p", null, "上版差异无法核对，暂不能确认。");
  const real = offer?.route === "wechat" && /^wx[0-9a-f]{16}$/.test(offer.account_id);
  const mock = offer?.route === "mock" && /^mock-[A-Za-z0-9_-]{1,48}$/.test(offer.account_id);
  if (!real && !mock) return h("p", null, "请核对本机账号设置与草稿许可。本次不会上传。");
  const {view_event, content_hash, account_alias, account_id, declarations} = offer;
  const pictures = Object.values(images).map(data=>"data:image/png;base64,"+data);
  const account = account_alias + "（" + account_id + "）";
  let submitted = false;
  const warning = {current:null as HTMLElement|null};
  function confirm(event:any) {
    event.stopPropagation();
    const button = event.currentTarget;
    const dialog = button.closest("dialog[open]");
    if (submitted || !button.isConnected || !dialog?.open || event.nativeEvent?.isTrusted !== true) return;
    const shown = dialog.querySelectorAll("article img");
    if (shown.length !== pictures.length || pictures.some((src,i)=>
        !shown[i].complete || !shown[i].naturalWidth || shown[i].src !== src)) {
      if (warning.current) warning.current.textContent = "图片尚未完整显示，请刷新版本后核对。";
      return;
    }
    submitted = true;
    save("confirm_draft", {view_event, account_alias, content_hash});
  }
  const style = {margin:".5em 0"};
  return h("section", {"aria-label":"作者核对", style:{padding:"1em", lineHeight:1.7, overflowWrap:"anywhere",
      whiteSpace:"normal", border:"1px solid #738f8988",borderRadius:10}},
    h("strong",null,real ? "实际上传微信 · 仅存草稿，不发表" : "仅本机模拟 · 不上传、不发表"),
    h("p",{style},(real ? "微信公众号 " : "模拟公众号 ")+account+" · 第 "+revision+" 版"),
    h("div",null,view.issue_day+" · 数据截至 "+view.as_of+" · 封面 1 张 · 内图 "+(pictures.length-1)+" 张"),
    h("p",{style},"标题　",reader.title),
    h("p",{style},"摘要　",reader.summary),
    h("strong",null,previous.length ? "与第 "+previous[0]+" 版对照" : "首版，无上版差异"),
    ...changes.map((change:any,i:number)=>h("div",{key:i,style},
      h("div",null,"原文　",change.before),h("div",null,"本版　",change.after))),
    previous.length>0 && !changes.length && h("div",null,"未见文字或版式改动。"),
    h("p",{style},"本版已通过程序核验和独立审校。模型仅辅助写作和审校，以下各项由作者本人确认。"),
    ...declarations.map((text:string,i:number)=>h("p",{key:"check"+i,style}, (i+1)+"．"+text)),
    h("p",{role:"status",ref:warning,style},"本次预览 10 分钟内有效。版本、账号或许可改变后请重新打开。"),
    h("button",{type:"button",onClick:confirm,style:{background:"#14584e",color:"#fff",whiteSpace:"normal",
      overflowWrap:"anywhere",maxWidth:"100%",padding:"10px 14px",border:0,borderRadius:8,cursor:"pointer"}},
      (real ? "我已逐项核对并确认实际上传并存入 " : "我已逐项核对并确认模拟存入 ")+account+" 草稿箱"));
}
