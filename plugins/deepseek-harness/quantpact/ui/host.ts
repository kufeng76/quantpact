// The Python executable and account come from the installed bundle only.
import {execFile} from "node:child_process";
import {statSync} from "node:fs";
import {homedir} from "node:os";
import {join} from "node:path";

// The operator file is atomically replaced by every settings writer. Check
// metadata only, including changes made by another instance of the host.
function generation() {
  const root = process.env.QUANTPACT_DAILY_ROOT ?? join(homedir(), ".local/share/quantpact/daily");
  const {dev,ino,ctimeNs} = statSync(join(root, "operator.json"), {bigint:true});
  return [dev,ino,ctimeNs].join("/");
}

type Config = {python: string; account: string};
const denied = JSON.stringify({error:"请核对本机用户、模型和每日图文设置。"});

function invoke(config: Config, operation: string, model: string | null, data: object): Promise<any> {
  const {HOME, TMPDIR, QUANTPACT_DAILY_ROOT} = process.env;
  return new Promise((resolve, reject) => {
    const child = execFile(config.python, ["-I", "-m", "quantpact.daily_host", operation], {
      env:{HOME, TMPDIR, QUANTPACT_DAILY_ROOT}, maxBuffer:8388608, timeout:60000,
    }, (error, stdout) => {
      if (error) return reject(Error());
      try { resolve(JSON.parse(stdout)); } catch { reject(Error()); }
    });
    child.stdin!.on("error", () => reject(Error()));
    child.stdin!.end(JSON.stringify({account:config.account, model, data}));
  });
}

function selectedModel(ctx: any) {
  return routeKey(ctx.get("agentDefaultModel")?.currentSelection());
}

function routeKey(route: any) {
  if (typeof route?.provider !== "string" || typeof route?.model !== "string") return null;
  if (!route || !/^[a-zA-Z0-9][a-zA-Z0-9_.-]*$/.test(route.provider)
      || !/^[a-zA-Z0-9][a-zA-Z0-9_.:/-]*$/.test(route.model)) return null;
  return route.provider + ":" + route.model;
}


function ownerPrompt(ctx: any, agent: any, messages: any[]) {
  if (ctx.get("agentPresets")?.composedPreset(agent.ctx) !== "quantpact-daily") return false;
  return messages.some(({source,content}) => source?.kind === "user" && !source.principal
    && typeof source.rpcId === "string" && source.rpcId.length > 0
    && content.length === 1 && content[0].type === "text" && /^今天的稿子[。！？!?]?$/.test(content[0].text.trim()));
}

// JSON.parse discards earlier duplicate keys before a reviver can see them.
// Walk only strings and object boundaries. Let JSON.parse validate all syntax.
function checkKeys(text: string) {
  const scopes: Set<string>[] = [];
  for (let i=0; i<text.length; i++) {
    if (text[i] === "{") scopes.push(new Set());
    if (text[i] === "}") scopes.pop();
    if (text[i] !== '"') continue;
    const start = i;
    while (++i < text.length && text[i] !== '"') {
      if (text[i] === "\\") i++;
    }
    let next = i+1;
    while (next < text.length && /\s/.test(text[next])) next++;
    if (text[next] !== ":") continue;
    const key = JSON.parse(text.slice(start, i+1));
    const scope = scopes.at(-1);
    if (!scope || scope.has(key)) throw new SyntaxError();
    scope.add(key);
  }
}

// Per-stream offsets from adapter preparation. Keep only bounded, owner-local
// diagnostics, never wall times, identifiers, event contents or exceptions.
type Timing = {
  stage:string; status:string; output_chars:number;
  prepared_ms:number|null; request_ms:number|null; first_event_ms:number|null;
  first_text_ms:number|null; first_content_ms:number|null; last_text_ms:number|null;
  finish_ms:number|null; end_ms:number|null;
};

function streamTiming(stage: string, history: Timing[]) {
  const row: Timing = {stage, status:"", output_chars:0, prepared_ms:null, request_ms:null,
    first_event_ms:null, first_text_ms:null, first_content_ms:null, last_text_ms:null,
    finish_ms:null, end_ms:null};
  function sample() {
    try {
      const now = performance.now();
      if (Number.isFinite(now)) return now;
    } catch { /* Losing diagnostics must not interrupt a dispatch. */ }
    return null;
  }
  const start = sample();
  let previous = start;
  function elapsed() {
    if (start === null || previous === null) return null;
    const now = sample();
    if (now === null || now < previous || !Number.isFinite(now - start)) {
      previous = null; // Discard the whole stream, even if the clock recovers.
      return null;
    }
    previous = now;
    return Math.round(now - start);
  }
  function record(status: string) {
    if (row.status || row.prepared_ms === null || row.request_ms === null || row.end_ms === null
        || !["copy","repair","critique"].includes(stage)
        || !["ok","invalid","network","timeout","empty_timeout","refused","stopped"].includes(status)) return;
    row.status = status;
    history.push(row);
    if (history.length > 15) history.shift();
  }
  return {row, elapsed, record};
}

async function completion(call: any, prompt: string, signal: AbortSignal,
                          {row, elapsed}: ReturnType<typeof streamTiming>, receipt: {empty:boolean}) {
  const messages = [{role:"user", content:[{type:"text", text:prompt}]}];
  signal.throwIfAborted();
  let text = "", stopped = false;
  row.request_ms = elapsed();
  try {
    for await (const chunk of call.stream({...call.config, messages, signal})) {
      const at = elapsed();
      row.first_event_ms ??= at;
      // An event can race cancellation. Mark any partial answer or finish even
      // if timing diagnostics failed or the signal has already fired.
      if (chunk.type === "finish" || (chunk.type === "text-delta" && chunk.text !== "")) receipt.empty = false;
      if (chunk.type === "finish" && refused(chunk.reason.kind)) {
        row.finish_ms = at;
        throw {code:"CONTENT_REFUSED"};
      }
      signal.throwIfAborted();
      if (stopped) throw Error();
      if (chunk.type === "finish") {
        row.finish_ms = at;
        if (chunk.reason.kind !== "stop") throw Error();
        stopped = true;
      } else if (chunk.type === "text-delta") {
        const delta = chunk.text;
        text += delta;
        if (typeof delta === "string" && delta.length) {
          row.first_text_ms ??= at;
          row.last_text_ms = at;
          if (row.first_content_ms === null && /\S/.test(delta)) row.first_content_ms = at;
        }
        if (text.length > 32000) throw new SyntaxError();
      }
    }
  } finally {
    row.end_ms = elapsed();
    // A surrogate pair can straddle two deltas. Count code points after joining.
    for (const _ of text) row.output_chars++;
  }
  if (!stopped) throw Error();
  checkKeys(text);
  const payload = JSON.parse(text);
  if (!payload || Array.isArray(payload) || typeof payload !== "object") throw new SyntaxError();
  return payload;
}

function refused(code: unknown) {
  return code === "CONTENT_REFUSED" || code === "content-refused";
}

// Run outside the chat transcript and MCP deadline. Each dispatch consumes one
// controller lease. No browser method can invoke this path or provide its prompts.
type Notice = {job_id:string; revision:number; stage:string; reason:string};

async function advance(ctx: any, config: Config, agent: any, route: any, view: any,
                       stop: AbortSignal, timings: Timing[], report: (notice: Notice) => void, session?: string) {
  const send = (op: string, data: object) => session
    ? invoke(config, "automatic_" + op, target, {...data, session})
    : invoke(config, op, target, data);
  const target = routeKey(route);
  function selected() {
    return target && (!session || permittedSession(ctx, agent, session, target)) && selectedModel(ctx) === target && routeKey(agent.model.current()) === target
      && ctx.get("agentPresets")?.composedPreset(agent.ctx) === "quantpact-daily";
  }
  let recoveredLease: string | undefined, recoveryGeneration: string | undefined;
  while (view.next === "daily_evidence" || view.next === "host_critique" || view.next === "finish_private") {
    const ref = {job_id:view.job_id, revision:view.revision};
    const stage = view.stage;
    if (stop.aborted) return;
    let signal = AbortSignal.any([stop, AbortSignal.timeout(240000)]);
    let request_id: string | undefined, before: string | undefined;
    const low = stage === "critique" && target === "deepseek-account:deepseek-flash";
    const receipt = {empty:true};
    let failure = "route";
    let timing: ReturnType<typeof streamTiming> | undefined;
    try {
      if (!selected() || view.next === "finish_private") throw Error();
      // rc.5 pins this adapter generation. No tools, history or fallback provider.
      timing = streamTiming(stage, timings);
      const call = await ctx.get("llm").prepareCall({
        provider:route.provider, model:route.model, ...(low ? {reasoningEffort:"low"} : {})
      }, signal);
      timing.row.prepared_ms = timing.elapsed();
      signal.throwIfAborted();
      if (routeKey(call.config) !== target || (low && call.config.reasoningEffort !== "low") || !selected()) throw Error();
      failure = "prepare";
      before = generation();
      if (recoveryGeneration !== undefined && before !== recoveryGeneration) throw Error();
      const material = await send("prepare", {...ref, stage});
      if (material.state === "private_only" || material.next === "daily_status") return;
      if (!material.prompt || material.stage !== stage || !material.request_id) throw Error();
      request_id = material.request_id;
      failure = "route";
      if (request_id === recoveredLease) throw Error();
      signal.throwIfAborted();
      if (!selected() || generation() !== before) throw Error();
      const remaining = material.expires_ms - Date.now();
      if (!Number.isSafeInteger(material.expires_ms) || remaining <= 0) throw Error();
      signal = AbortSignal.any([signal, AbortSignal.timeout(Math.min(remaining, 240000))]);
      failure = "network";
      const payload = await completion(call, material.prompt, signal, timing, receipt);
      failure = "route";
      signal.throwIfAborted();
      timing.record("ok");
      if (!selected() || generation() !== before || Date.now() >= material.expires_ms) throw Error();
      failure = "submit";
      const result = await send("submit", {...ref, stage, request_id, payload});
      if (result.error) throw Error();
      view = result;
    } catch (error) {
      const code = (error as {code?:unknown})?.code;
      if (stop.aborted) failure = "stopped";
      else if (failure === "network" && refused(code)) failure = "refused";
      else if (signal.aborted) {
        const cancelled = error === signal.reason || code === "ABORTED" || code === "TIMEOUT";
        failure = low && !recoveredLease && failure === "network" && receipt.empty && cancelled
          && signal.reason?.name === "TimeoutError" ? "empty_timeout" : "timeout";
      } else if (failure === "network" && error instanceof SyntaxError) failure = "invalid";
      timing?.record(failure);
      // Never forward an exception message or model output to the browser.
      // Finish only a known lease, even on a lost response after submit.
      if (request_id) {
        const closed = await send("failed", {...ref, stage, request_id, failure}).catch(() => null);
        if (closed && !closed.error) {
          // A new lease must come from the controller for this same job and revision.
          if (failure === "empty_timeout" && closed.next === "host_critique"
              && closed.job_id === ref.job_id && closed.revision === ref.revision && closed.stage === stage
              && !stop.aborted && selected() && generation() === before) {
            recoveredLease = request_id;
            recoveryGeneration = before;
            view = closed;
            continue;
          }
          return;
        }
      } else if (stage === "critique") {
        const manual = await send("manual", ref).catch(() => null);
        if (manual?.state === "private_only") return;
      }
      report({...ref, stage, reason:request_id
        ? "本机未能确认回执。不会自动重发，请检查本机任务和授权。"
        : "当前模型或写作材料不可用。请检查默认模型、会话选择和授权。"});
      return;
    }
  }
}

function permittedSession(ctx: any, agent: any, id: string, target: string) {
  return agent && agent.id === id && agent.session?.id === id && ctx.get("agents")?.get(id) === agent
    && !ctx.get("workspaceRegistry")?.archivedSessionIds.includes(id)
    && ctx.get("agentPresets")?.composedPreset(agent.ctx) === "quantpact-daily"
    && routeKey(agent.model.current()) === target && selectedModel(ctx) === target;
}

export function apply(ctx: any, config: Config) {
  const serviceKey = "quantpactDaily";
  // Single-user fallback only when the ledger or adapter itself is unavailable.
  let notice: Notice | undefined;
  const timings: Timing[] = [];
  const sessions = new Map<AbortController, string>();
  const shutdown = new AbortController();
  let authorization = new AbortController();
  let background: AbortController | undefined;
  let message = "";
  let running = false;

  // The timer holds no prompts. Only a fresh local event may activate the saved
  // daily Session. Neither schedule inbox messages nor UI refreshes enter here.
  async function inspect() {
    if (running || shutdown.signal.aborted) return;
    running = true;
    const admitted = authorization.signal;
    try {
      const route = ctx.get("agentDefaultModel")?.currentSelection();
      const model = routeKey(route);
      const event = await invoke(config, "wake", model, {});
      if (event.error) throw Error();
      message = event.reason ?? "";
      if (!model || !event.session || shutdown.signal.aborted) return;
      message = "行情已到，正在核对会话和模型。";
      const controller = ctx.get("sessionController");
      const llm = ctx.get("llm");
      if (!controller || !await llm?.isModelInCatalog(route.provider, route.model)
          || ctx.get("workspaceRegistry")?.archivedSessionIds.includes(event.session)) throw Error();
      const {agent} = await controller.resolveAgent(event.session);
      if (admitted.aborted || shutdown.signal.aborted || !permittedSession(ctx, agent, event.session, model)) throw Error();
      const {session, job_id} = event;
      background = new AbortController();
      sessions.set(background, job_id);
      const stop = AbortSignal.any([admitted, shutdown.signal, background.signal]);
      const view = await invoke(config, "automatic_open", model, {session, job_id});
      if (view.job_id !== job_id || stop.aborted) throw Error();
      message = "";
      if (view.next !== "daily_status") notice = undefined;
      await advance(ctx, config, agent, route, view, stop, timings, value => { notice = value; }, session);
    } catch {
      message = "待打开会话。请核对每日图文设置与行情，发送「今天的稿子」续做。";
    } finally {
      if (background) sessions.delete(background);
      background = undefined;
      running = false;
    }
  }
  ctx.effect?.(() => {
    const initial = setTimeout(inspect, 1500);
    const timer = setInterval(inspect, 30000);
    return () => { clearTimeout(initial); clearInterval(timer); shutdown.abort(); };
  });

  async function remote(receiver: any, operation: "settings" | "preview", input: string) {
    try {
      const peer = receiver.ctx.invocation?.peer;
      if (peer?.principal?.kind !== "owner" || typeof input !== "string"
          || input.length > (operation === "settings" ? 65536 : 160)) return denied;
      const data = JSON.parse(input);
      const model = selectedModel(ctx);
      const optingIn = operation === "settings" && data?.action === "automatic" && data.value !== null;
      const research = operation === "settings" && ["research", "meeting"].includes(data?.action);
      if (research || optingIn || (operation === "settings" && data?.action === "grant" && data?.value?.model != null)) {
        const route = ctx.get("agentDefaultModel")?.currentSelection();
        if (!model || routeKey(route) !== model || !await ctx.get("llm")?.isModelInCatalog(route.provider, route.model)
            || selectedModel(ctx) !== model) return denied;
        if (optingIn && (!data.value?.session || !permittedSession(ctx,
            ctx.get("agents")?.get(data.value.session), data.value.session, model))) return denied;
      }
      const value = await invoke(config, operation, model, data);
      if (research && selectedModel(ctx) !== model) return denied;
      if (operation === "settings" && data?.action === "inbox" && value.active && value.state !== "previous" && message) {
        value.reason = message;
      }
      if (operation === "settings" && data?.action === "read") {
        value.background = message;
        if (value.settings && !value.error) value.settings.timings = timings;
      }
      if (operation === "settings" && value.saved && ["automatic","pause","mode","revoke","grant"].includes(data.action)) {
        if (data.action === "automatic") background?.abort();
        else {
          authorization.abort();
          authorization = new AbortController();
        }
        if (optingIn || (data.action === "pause" && !data.value)) void inspect();
      }
      if (operation === "settings" && data?.action === "cancel" && value.saved) {
        for (const [controller, job] of sessions) {
          if (data.value.job_id === job) controller.abort();
        }
      }
      // A stale local adapter warning must never stop another writer's live preview.
      if (operation === "preview" && notice && value.pending && !value.in_flight && value.job_id === notice.job_id
          && value.revision === notice.revision && value.stage === notice.stage) {
        return JSON.stringify({...value, pending:false, reason:notice.reason});
      }
      return JSON.stringify(value);
    } catch { return denied; }
  }
  const service: any = {
    // Cordis rebinds this.ctx to the Gateway invocation's Context at the call site.
    [Symbol.for("cordis.tracker")]: {property:"ctx", associate:serviceKey}, ctx,
    preview(input: string) { return remote(this, "preview", input); },
    settings(input: string) { return remote(this, "settings", input); },
  };
  service.typertRemote = {service, serviceKey, namespace:serviceKey};
  ctx.provide(serviceKey);
  ctx.set(serviceKey, service);
  ctx.on("agent/pre-step", async ({agent, modelSelection, signal}: any, next: any) => {
    const decision = await next();
    if (!signal || signal.aborted || decision.kind !== "enter" || !ownerPrompt(ctx, agent, decision.messages)) return decision;
    const model = routeKey(modelSelection);
    if (!model || model !== selectedModel(ctx) || model !== routeKey(agent.model.current())) return decision;
    // Finish the local admission before daily_open asks for the opaque job id.
    // Failures remain local. An unavailable or unlicensed route sends no data.
    const admitted = authorization.signal;
    const view = await invoke(config, "open", model, {}).catch(() => null);
    if (view?.next && !signal.aborted && !admitted.aborted && !shutdown.signal.aborted) {
      if (view.next !== "daily_status") notice = undefined;
      const session = new AbortController();
      sessions.set(session, view.job_id);
      const stop = AbortSignal.any([admitted, shutdown.signal, signal, session.signal]);
      void advance(ctx, config, agent, modelSelection, view, stop, timings, value => { notice = value; })
        .catch(() => { notice = {job_id:view.job_id, revision:view.revision, stage:view.stage,
          reason:"本机未能处理任务，请核对当前版本和授权。"}; })
        .finally(() => sessions.delete(session));
    }
    return decision;
  });
}
