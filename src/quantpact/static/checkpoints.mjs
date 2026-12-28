export function mayApply(start,current){
  return ["topic","revision","version"].every(key=>start[key]===current[key]);
}

const labels={title:"标题",intro:"导语",notes:"观察",ending:"结语",order:"段落顺序",extra:"附加引用",
  mode:"篇幅",rationale:"选题理由",angle:"角度",cut:"档位",group:"分组",band:"历史组"};
const reasons={auto:"自动",restore:"恢复前",export:"导出前",manual:"手动"};

export function mountVersions({id,post,inputs,state,lock,flush,reload,invalidate,copyAuthor}){
  const message=id("point-status"), list=id("points"), apply=id("apply-point");
  const clear=()=>{
    apply.hidden=true;
    apply.onclick=null;
    id("point-diff").textContent="";
  };
  function reset(){
    clear();
    list.replaceChildren();
    message.textContent="";
  }
  async function perform(action,checkpoint_id){
    if(state().busy) return;
    clear();
    lock(true);
    let reloading=false;
    try{
      if(!await flush()) return;
      const start=state(), before=inputs();
      if(action==="create" && !start.version) return message.textContent="请先编辑并保存稿件。";
      message.textContent="正在核对版本…";
      if(action==="restore"){invalidate(); start.revision=state().revision;}
      const result=await post("checkpoints/"+action,{...before,checkpoint_id});
      if(!mayApply(start,state())) return;
      if(action==="restore"){
        reloading=true;
        await reload();
      }else if(action==="compare"){
        const {edits,other_batch,day,digest}=result;
        message.textContent=day+" · "+digest.slice(0,12)+(other_batch?" · 旧批次，只能复制作者文字":" · 同批次");
        id("point-diff").textContent=Object.entries(edits).map(([key,value])=>
          labels[key]+(value===before[key]?"（相同）":"（有变化）")+"\n当前稿  "+(before[key]||"空")+"\n历史稿  "+(value||"空")
        ).join("\n\n");
        apply.hidden=other_batch?Boolean(start.version):!start.version;
        apply.textContent=other_batch?"复制作者文字到空白稿":"恢复为新版本";
        apply.onclick=()=>{
          if(state().busy || !mayApply(start,state())) return;
          if(other_batch){
            for(const [k,v] of Object.entries(copyAuthor(edits))) id(k).value=v;
            id("notes").dispatchEvent(new Event("input",{bubbles:true}));
          }else if(confirm("将先保留当前稿，再恢复为新版本。恢复后需要重新审校。")){
            perform("restore",checkpoint_id);
          }
        };
      }else{
        const {versions}=action==="list"?result:await post("checkpoints/list",inputs());
        list.replaceChildren();
        for(const point of versions){
          const button=document.createElement("button");
          button.className="control";
          button.textContent="对比 v"+point.version+" · "+reasons[point.reason]+" · "+point.created.slice(0,19).replace("T"," ")+" · "+point.digest.slice(0,8);
          button.onclick=()=>perform("compare",point.checkpoint_id);
          list.append(button);
        }
        message.textContent=(action==="create"?"已保留。":"")+"找到 "+versions.length+" 个版本。";
      }
    }catch(error){
      message.textContent=error.code?error.message:"结果未确认，请重新载入已存稿核对。";
    }finally{
      if(!reloading) lock(false);
    }
  }
  id("mark-point").onclick=()=>perform("create");
  id("list-points").onclick=()=>perform("list");
  return reset;
}
