const labels={ok:"已到目标日",waiting:"等待数据，可能休市或延迟",busy:"正在更新",skipped:"未执行",partial:"回查未完成",failed:"更新异常",interrupted:"更新中断"};
const reasons={history_gap:"自选历史待核，已保留上次记录",invalid_state:"请核对备份",status_pending:"数据已生效，状态待修复",empty:"名单为空",batch_mismatch:"任务与实际批次不符，请核对更新记录",date_mismatch:"批次日期与记录不符",not_configured:"未配置",update_failed:"保留原数据，请检查后重试",previous_interrupted:"请核对日期后重试"};
const steps={directory:"目录",daily:"日线",recheck:"回查",validation:"核验",freeze:"冻结",publish:"发布",status:"状态落盘",lock:"写锁",check:"检查"};
const stamp=s=>s?s.slice(0,16).replace("T"," "):"未知";
export function dateSummary({market,watchlist}){
  const label=(x,name)=>name+(!x.actual_day?"日期未知":
    (x.actual_day<x.target_day?"仍截至 ":"已到 ")+x.actual_day);
  return label(market,"全市场")+"，"+label(watchlist,"自选");
}

export async function showHealth(el,watchOnly=false){
  const token=document.querySelector(watchOnly?'[name="watch-token"]':'[name="market-token"]');
  const mark=Symbol();
  el.request=mark;
  el.textContent="正在核对本机记录…";
  try{
    const r=await fetch("/api/update/health",{method:"POST",headers:{"X-QuantPact":token.content},redirect:"error"});
    if(!r.ok)throw Error();
    const report=await r.json();
    if(el.request!==mark)return;
    el.replaceChildren();
    if(!watchOnly){
      const headline=document.createElement("strong");
      headline.textContent=dateSummary(report);
      el.append(headline);
    }
    const grid = document.createElement("div");
    grid.className = "health-grid";
    el.append(grid);
    for(const [key,name] of [["market","全市场"],["watchlist","我的自选"]]){
      if(watchOnly && key==="market")continue;
      const x=report[key];
      const title=document.createElement("h3"), detail=document.createElement("p");
      title.textContent=name+" · "+labels[x.outcome]+" "+(reasons[x.reason]||"");
      detail.textContent = "实际 "+(x.actual_day||"未知")+" · 目标 "+(x.target_day||"未知")+" · "+(x.next_check||"请先核对状态");
      const item = document.createElement("div"), more = document.createElement("details");
      const heading = document.createElement("summary"), log = document.createElement("p");
      heading.textContent = "最近成功 " + stamp(x.last_success_at) + " · 查看重试记录";
      log.textContent = "尝试 "+stamp(x.started_at)+" · "+(steps[x.stage]||"待核对")+" · 重试 "+(x.retry_count??0)+" 次 · HTTP 重试 "+(x.http_retry_count??0)+" 次 · 锁忙 "+(x.lock_busy_count??0)+" 次";
      more.append(heading,log);
      if(x.outcome==="waiting" && x.warnings?.includes("recheck_incomplete"))
        detail.textContent+=" · 历史回查未完成，请核对沿用日期";
      if (x.missing_days?.length)
        detail.textContent+=" · 缺少 "+x.missing_days.length+" 日 "+x.missing_days.join("、")+"，可重新更新";
      item.append(title,detail,more);
      grid.append(item);
    }
    if(report.observations){
      const panel=document.createElement("details");
      const heading=document.createElement("summary");
      heading.textContent="运行统计与排队情况";
      panel.append(heading);
      for(const text of summarizeDays(report.observations,watchOnly)){
        const p=document.createElement("p"); p.textContent=text; panel.append(p);
      }
      el.append(panel);
    }
    if(!watchOnly){
      const local=report.local_backup, summary=document.createElement("p");
      const hours=local.snapshot_at?Math.max(0,Math.floor((Date.now()-Date.parse(local.snapshot_at))/3600000))+" 小时":"未知";
      summary.textContent="本机快照 · "+(local.status==="verified"?"最近验证成功 "+stamp(local.verified_at):local.status==="failed"?"验证失败":"状态未知")+" · 年龄 "+hours+
        (local.stale?" · 请核对本机快照":"");
      el.append(summary);
      const proof=document.createElement("details");
      const heading=document.createElement("summary");
      heading.textContent="版本数量、快照覆盖与隔离恢复";
      proof.append(heading);
      for(const line of protectionLines(local)){
        const row=document.createElement("p");
        row.textContent=line;
        row.style.overflowWrap="anywhere";
        proof.append(row);
      }
      el.append(proof);
      const b=report.backup, line=document.createElement("p");
      const age=b.snapshot_at?Math.max(0,Math.floor((Date.now()-Date.parse(b.snapshot_at))/3600000))+" 小时":"未知";
      line.textContent="独立副本 · 当前可读取性未知 · 最近验证成功 "+stamp(b.verified_at)+
        " · 快照年龄 "+age+(b.stale?" · 尚无 24 小时内的验证记录，请核对新增工作并备份":"")+
        (b.files?" · "+b.files+" 个文件 · "+(b.size/1048576).toFixed(1)+" MiB":"")+
        (b.seconds!=null?" · 上次操作 "+b.seconds+" 秒":"")+
        (b.status==="failed"?" · 本次失败 "+b.reason:"");
      el.append(line);
    }
  }catch{if(el.request===mark)el.textContent="无法读取更新状态，请重新打开页面。";}
}

export function summarizeDays(report,watchOnly=false){
  if(!report)return [];
  const state={empty:"未观察到",disabled:"未开启",incomplete:"记录不完整",ok:"已开启"};
  const lines=["本机汇总 · "+(state[report.state]||"未知")+" · "+report.days.length+" 个记录日"];
  if(!watchOnly)lines.push("仅保留最近 60 天的本机汇总。在 ~/.config/quantpact/ 创建 observations.off 可停用，刷新页面后生效。");
  if(!report.days.length)return lines;
  const names={watchlist:"自选调度",manual_watch:"手动自选",history:"历史待核与编辑"};
  if(!watchOnly)Object.assign(names,{market:"全市场调度",manual_market:"手动市场",home:"首页",boards:"板块排名",preset:"其他预设",text:"自由提问",invalid:"无效问题",save:"保存请求",point:"周期留点",export:"归档请求",preview:"预览",browser_first:"输入至首次保存尝试",browser_save:"浏览器保存",browser_preview:"浏览器预览",browser_export:"浏览器导出"});
  const status={...labels,ok:"完成",busy:"写锁忙，来源未知",first:"首次",ongoing:"持续",restored:"已补回",changed:"换名单不可比",expired_gap:"滚出",superseded:"旧任务作废",unknown:"未知",failed:"失败",invalid:"无效",expired:"需重新核对",conflict:"版本冲突",confirmed:"已确认",unconfirmed:"结果待核",canceled:"已取消",retry:"再次预览",created:"已创建",unchanged:"未新增"};
  for(const [key,label] of Object.entries(names)){
    const rows=report.days.map(d=>d.events[key]).filter(Boolean);
    if(!rows.length)continue;
    const sum=field=>rows.reduce((n,r)=>n+(r[field]||0),0);
    const collect=field=>{
      const all={};
      for(const r of rows)for(const [k,v] of Object.entries(r[field]||{}))all[k]=(all[k]||0)+v;
      return all;
    };
    const results=Object.entries(collect("results")).map(([k,v])=>(status[k]||"其他")+" "+v);
    const confirmed=key==="browser_save"||key==="browser_export";
    const buckets=collect(confirmed?"confirmed_buckets":"buckets");
    const count=Object.values(buckets).reduce((n,x)=>n+x,0);
    let remaining=Math.ceil(.95*count);
    const p95=Object.keys(buckets).sort((a,b)=>a-b).find(k=>(remaining-=buckets[k])<=0);
    if(p95)results.push((confirmed?"确认":"")+"P95 分桶上界 "+p95+" ms（"+count+" 次）");
    if(key==="watchlist")results.push("累计等待前一路 "+(sum("queue_ms")/1000).toFixed(2)+" 秒");
    if(key==="market")results.push(rows.some(r=>r.delay_ms!=null)?"累计启动延迟 "+sum("delay_ms")+" ms":"启动延迟未知");
    lines.push(label+" "+sum("count")+" 次 · "+results.join(" · "));
  }
  if(!watchOnly){
    lines.push("首个已知截止日后新增 "+(report.new_days??0)+" 个观测日 · 可能重取 "+(report.possible_refetch_days??0)+" 日");
    const c=report.coverage;
    lines.push(c?.eligible?"回查按日期去重 · 已核验 "+c.verified+" / "+c.eligible+" · 曾未完成 "+c.incomplete:"回查覆盖 · 不适用");
    lines.push("浏览器确认可能缺报，保存与归档结果以本机记录为准。没有记录的事件视为未观察到。");
  }
  return lines;
}

export function protectionLines(local){
  const coverage={same:"核对时与快照一致，后续更改需另核",changed:"内容已变化，请重新备份"};
  const recovery={started:"已隔离恢复并验证启动",copied:"已复制，未验证启动",failed:"恢复或启动验证失败"};
  const lines=[
    "工作目录 · "+(coverage[local.coverage]||"待核对")+" · 核对时间 "+stamp(local.coverage_at),
    "本机恢复 · "+(recovery[local.restore]||"未验证启动")+" · 最近成功 "+stamp(local.last_started_at)
  ];
  if(local.versions!=null)lines.push("上次核对时共 "+local.versions+" 个版本 · "+local.sources+" 份来源");
  if(local.stamp){
    const command=".venv/bin/python tools/check_local_recovery.py --snapshot "+local.stamp;
    lines.push("在项目目录核对最新工作",command+" --mode coverage","隔离恢复并启动检查",command+" --mode restore");
  }
  return lines;
}
