export function resetReview(boxes){
  for(const box of boxes) box.checked=false;
}
export function allowExport(proof,pending,boxes){
  return Boolean(proof) && !pending && boxes.length===3 && boxes.every(box=>box.checked);
}
export function draftTopic(search,available){
  const key=new URLSearchParams(search).get("topic");
  return available.includes(key)?key:available[0];
}
export function singleWriter(drain){
  let running;
  return ()=>{
    if(!running) running=drain().finally(()=>{running=null;});
    return running;
  };
}
export function canRefresh(start,current,dirty){
  return !dirty && start===current;
}
export function copyAuthor(edits){
  return Object.fromEntries(["title","intro","notes","ending"].map(key=>
    [key,(edits[key]||"").replace(/\{\{[^{}]+\}\}/g,"[需重新引用]")]));
}
export const leadFields=["title","intro","notes","ending","order","extra","mode","rationale","angle"];
export const featureFields=[...leadFields,"cut","group"];
export const issueFields=[...featureFields,"band"];

export function conflictNotice(error,sentRevision,currentRevision){
  return error.code==="DRAFT_CONFLICT" && sentRevision!==currentRevision
    ? "只有较早的修改已另存冲突副本，当前输入尚未保存。"
    : error.message;
}
export function retryDelay(code,retries){
  return code==="MARKET_BUSY" ? [150,350,700][retries] ?? null : null;
}
export function sameSavedEdit(sent,current){
  return Boolean(current && !current.conflict && current.issue15===true && (sent.format==="issue15" && sent.issue15===undefined ||
      sent.issue15===true && (sent.format===undefined || sent.format==="issue15")) &&
    !sent.feature && !sent.lead && !sent.series &&
    !current.series && !current.lead && !current.feature &&
    current.version===sent.version+1 && ["digest","day","topic"].every(k=>sent[k]===current[k]) &&
    current.edits && Object.keys(current.edits).length===issueFields.length &&
    issueFields.every(k=>current.edits[k]===(sent[k]??"")));
}

// A failed response may be a lost receipt. Only retry a confirmed, pre-write lock miss.
export async function saveAttempt(sent,post,isCurrent,wait=ms=>new Promise(resolve=>setTimeout(resolve,ms))){
  for(let retries=0;isCurrent();retries++){
    try{
      return await post("save",sent);
    }catch(error){
      const delay=retryDelay(error.code,retries);
      if(delay!==null){
        await wait(delay);
        continue;
      }
      if(error.code && error.code!=="SAVE_UNCONFIRMED") throw error;
      try{
        const {current}=await post("restore",{topic:sent.topic});
        if(sameSavedEdit(sent,current)) return current;
      }catch(readError){
        if(readError.code==="BATCH_CHANGED") throw readError;
      }
      throw Object.assign(new Error("保存结果未确认，请核对已存稿。"),{code:"SAVE_UNCONFIRMED"});
    }
  }
  return null;
}

export function exportNotice(error) {
  if (error.code === "BATCH_CHANGED") return error.message;
  return "导出未确认，请核对本机归档并重新预览。" + (error.message || "");
}

export function exportFeedback(error,requested,current) {
  if (requested!==current)
    return {invalidate:false, message:"上次导出未确认，请核对本机归档。当前编辑已保留。"};
  return {invalidate:true, message:exportNotice(error)};
}

export function observation(kind,status,elapsed){
  const buckets=[5,10,25,50,65,75,100,150,200,300,500,650,700,800,1000,2000,5000,10000,30000,60000,120000,300000,86400000];
  return {kind,status,ms:buckets.find(bound=>elapsed<=bound)??86400000};
}
