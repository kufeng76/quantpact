// The builder places the Typert descriptors, settings and reader in this factory's closure.
(window as any).__ModuleLoader__.load({id:pkg, factory(require: any) {
  const {createElement:h, useRef, useEffect, useState} = require("react");
  return {inject:["slots","remote"], async apply(ctx: any) {
    await ctx.remote.$mount({package:pkg, descriptors});
    ctx.inject(["remote.quantpactDaily"], (scope: any) => {
      const remote = scope.remote.quantpactDaily;
      async function rpc(method: "preview" | "settings", input: object) {
        const response = await remote[method](JSON.stringify(input));
        if (!response.ok) throw Error();
        const result = JSON.parse(response.value);
        if (result.error) throw Error();
        return result;
      }
      const ownerDialog = Symbol();
      function ReaderLayer({code,streaming,children,source}: any) {
        const inDialog = source === ownerDialog;
        const [current, setCurrent] = useState(null);
        const version = parseFence(code);
        useEffect(() => {
          if (streaming || !version) return;
          let active = true;
          let timer: number;
          const expired = waitForStage();
          const elapsed = readingTimer();
          let ref = version;
          let generation = 0;
          let saving = false;
          async function load(note="") {
            const id = ++generation;
            const target = ref;
            try {
              const view = inDialog
                ? await rpc("settings", {action:"review_draft", value:target})
                : readerSnapshot(await rpc("preview", target));
              if (!active || generation !== id) return;
              if (view.job_id !== ref.job_id || view.revision !== ref.revision) throw Error();
              if (view.next_revision !== undefined) {
                if (!Number.isInteger(view.next_revision) || view.next_revision <= ref.revision
                    || view.next_revision > ref.revision + 2 || view.reader) throw Error();
                ref = {job_id:ref.job_id, revision:view.next_revision};
                return void load();
              }
              const timeout = view.pending && expired(view);
              const message = timeout
                ? "本机仍未收到完整回执。请核对模型与许可，重新发送「今天的稿子」检查进度。"
                : view.reason;
              const body = view.reader ? renderArticle(h, view) : h("p", {role:"status"}, message);
              // Keep the operator receipt outside reader content and exported files.
              function navigate(revision:number, note="") {
                if (!active || saving || generation !== id) return;
                window.clearTimeout(timer);
                ref = {job_id:target.job_id, revision};
                void load(note);
              }
              async function save(action:string, value:any) {
                if (!active || saving || generation !== id) return;
                saving = true;
                window.clearTimeout(timer);
                display("正在本机核对…");
                try {
                  const result = await rpc("settings",{action,value:{...target,...value}});
                  if (!result.saved) throw Error();
                  saving = false;
                  if (action === "confirm_draft" || action === "recheck_draft") {
                    navigate(target.revision);
                  } else if (action === "feedback") {
                    view.week = result.week;
                    display("已在本机记录本版反馈。");
                  } else {
                    if (result.revision !== target.revision+1) throw Error();
                    navigate(result.revision, result.state === "blocked"
                      ? "第 "+result.revision+" 版图文未生成，原确认已失效。"
                      : "已保存第 "+result.revision+" 版，原确认已失效。");
                  }
                } catch {
                  saving = false;
                  if (action === "confirm_draft" || action === "recheck_draft") {
                    navigate(target.revision, "本次确认回执未核实。请核对当前状态、图片与授权。");
                  } else display("操作未获确认。请检查文字、额度和版本，刷新版本后核对。");
                }
              }
              function display(text:string) {
                if (!active || generation !== id) return;
                setCurrent({code, body:h("div",null,h("div",{role:"status"},text),
                  renderEditor(h,view,navigate,save,elapsed),body,renderReceipt(h,view),
                  inDialog && !saving && renderApproval(h,view,save))});
              }
              display(note);
              if (view.pending && !timeout) timer = window.setTimeout(load, 3000);
            } catch {
              if (active && generation === id) setCurrent({code, body:h("p", {role:"status"},
                "当版暂时无法打开。请检查每日图文设置、任务版本和授权，重新发送「今天的稿子」。")});
            }
          }
          void load();
          return () => { active = false; window.clearTimeout(timer); };
        }, [code,streaming,inDialog]);
        if (streaming || !version) return children;
        return current?.code === code ? current.body : h("p", {role:"status"}, "正在本机核验图文…");
      }

      function DailyInbox({sessionId,useSessions}: any) {
        const preset = useSessions((state:any) => state.byId[sessionId]?.projectionValues?.agentPreset);
        const [item, setItem] = useState(null);
        const [opened, setOpened] = useState(false);
        const [error, setError] = useState("");
        const dialog = useRef(null);
        const refresh = useRef(null);
        useEffect(() => {
          if (preset !== "quantpact-daily") return;
          let active = true, generation = 0;
          async function load() {
            const id = ++generation;
            try {
              const snapshot = await rpc("settings", {action:"inbox",value:sessionId});
              if (active && generation === id) setItem({...snapshot,sessionId});
            } catch { if (active && generation === id) setItem(null); }
          }
          refresh.current = load;
          void load();
          // Leave a visible reader on its selected version. ReaderLayer owns
          // stage polling and deliberate version changes while editing.
          const timer = window.setInterval(() => {
            if (!dialog.current?.open || !dialog.current.querySelector("article")) void load();
          }, 30000);
          return () => { active=false; window.clearInterval(timer); };
        }, [sessionId,preset]);
        if (preset !== "quantpact-daily" || item?.sessionId !== sessionId || item.mode !== "live") return null;
        const complete = ["ready","private_only","previous","syncing","sync_unknown","saved_draft"].includes(item.state);
        const label = item.late ? "等待行情" : item.state === "previous" ? "查看上期" : complete ? "查看日稿"
          : item.active && item.state === "waiting" ? "日稿待办" : "日稿";
        async function change(event:any) {
          if (!event.nativeEvent?.isTrusted) return;
          const value = item.selected ? null : {session:sessionId, model:item.model};
          try {
            await rpc("settings", {action:"automatic",value});
            setError("");
            await refresh.current();
          } catch { setError("未保存。请核对当前会话、默认模型和用途授权。"); }
        }
        const style = {fontSize:"14px",color:"inherit",background:"transparent",border:"1px solid #8886",
          borderRadius:"7px",cursor:"pointer",padding:"5px 10px"};
        return h("span",null,
          h("button",{type:"button",style,onClick:(event:any)=>{
            if (event.nativeEvent?.isTrusted !== true) return;
            setOpened(true); dialog.current.showModal(); void refresh.current();
          }}, label),
          h("dialog",{ref:dialog,onClose:()=>setOpened(false),"aria-label":"每日图文",
            style:{color:"CanvasText",background:"Canvas",width:"min(94vw,48rem)",maxHeight:"90vh",margin:"auto",
              padding:"16px",border:0,borderRadius:"12px",whiteSpace:"normal",overflowWrap:"anywhere",lineHeight:1.65}},
            h("button",{type:"button",style:{...style,float:"right"},onClick:()=>dialog.current.close()},"关闭"),
            h("details",{key:complete ? "read" : "configure",open:!complete},
              h("summary",{style:{cursor:"pointer",padding:"4px 0"}},item.selected ? (item.active ? "已选此会话自动准备" : "自动准备暂停，请核对模型与授权") : "每日图文设置"),
              h("p",null,"本机 · "+item.account+" · "+(item.model ?? "未选择模型")+" · 每篇最多两轮定向返修"),
            h("p",null,item.eligible
              ? "DSH 运行时按本机已发布行情准备最新一期。模型与默认设置须一致。不会上传或发布。"
              : "自动准备需要本机研究、向指定模型发送市场汇总和自动准备用途许可，请在每日图文设置核对。"),
            (item.selected || item.eligible) && h("button",{type:"button",style,onClick:change},
              item.selected ? "切回手动发起" : "在此会话自动准备")),
            (error || item.reason) && h("p",{role:"status"},error || item.reason),
            opened && item.job_id && h(ReaderLayer,{source:ownerDialog,code:JSON.stringify({job_id:item.job_id, revision:item.revision})})));
      }

      function SettingsPanel() {
        const ref = useRef(null);
        useEffect(() => {
          const root = ref.current;
          async function show() {
            const read = () => rpc("settings", {action:"read"});
            const {account, model} = await read();
            if (!root.isConnected) return;
            await mountSettings(root, {
              device:"本机 · DSH 默认模型", account, model, budget:"每篇最多两轮定向修复",
              read:async () => {
                const snapshot = await read();
                return {...snapshot.settings, draft_target:snapshot.draft_target, current:snapshot.current, background:snapshot.background};
              },
              meeting:async value => rpc("settings", {action:"meeting",value}),
              followup:async (ref, version, followup) => rpc("settings", {action:"research",value:{ref,version,followup}}),
              research:async (ref, version) => rpc("settings", {action:"research",value:{ref,version}}),
              history:async () => (await rpc("settings", {action:"draft_history",value:null})).receipts,
              cancel:value => rpc("settings", {action:"cancel", value}),
              setPreferences:value => rpc("settings", {action:"preferences", value}),
              manual:()=>rpc("settings",{action:"automatic",value:null}),
              setMode:value => rpc("settings", {action:"mode", value}),
              pause:value => rpc("settings", {action:"pause", value}),
              setGrant:value => rpc("settings", {action:"grant", value}),
              revoke:value => rpc("settings", {action:"revoke", value}),
            });
          }
          void show().catch(() => {root.textContent = "无法读取每日图文设置，请核对本机用户与插件安装。";});
        }, []);
        return h("div", {ref, style:{padding:"1em", overflowWrap:"anywhere"}});
      }
      scope.slots.inject("conversation.chat.markdown.fence", () => scope.slots.register({
        name:"conversation.chat.markdown.fence", key:"quantpact-daily", id:pkg+"/reader",
      }, ReaderLayer));
      scope.slots.inject("conversation.session.header.actions", () => scope.slots.register({
        name:"conversation.session.header.actions", id:pkg+"/inbox",
      }, DailyInbox));
      scope.slots.inject("settings.section", () => scope.slots.register({
        name:"settings.section", id:"quantpact-daily", order:29, label:()=>"每日图文",
      }, SettingsPanel));
    });
  }};
}});
