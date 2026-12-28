const id = name => document.getElementById(name);
let state = JSON.parse(id("settings").textContent);
const buttons = Array.from(document.querySelectorAll("[data-provider]"));
const form = document.querySelector("form");
const fieldset = form.querySelector("fieldset");
const name = id("name"), key = id("key"), consent = id("consent");
let selected, busy = false, refreshId = 0;
const get = provider => state.providers.find(item => item.id === provider);

function show(text = "", type = "") {
  id("result").textContent = text;
  id("result").dataset.type = type;
}

function lock(value) {
  busy = value;
  fieldset.disabled = busy || state.offline;
  for (const button of buttons) button.disabled = busy;
}

function select(provider) {
  ++refreshId;
  id("refresh").disabled = false;
  selected = get(provider);
  const current = get(state.active);
  const missing = current.cloud && !current.saved && !current.env;
  for (const button of buttons) {
    button.querySelector("small").textContent = missing ? "待配置" : "使用中";
    button.setAttribute("aria-pressed", String(button.dataset.provider === provider));
    button.querySelector("small").hidden = state.offline || button.dataset.provider !== state.active;
  }
  id("active").textContent = state.offline ? "当前未调用模型" : missing ?
    current.label + " 尚未配置 API Key，当前无法使用云端推理。" :
    "当前使用 · " + current.label + " / " + current.name;
  id("provider").textContent = selected.label;
  id("kind").textContent = selected.cloud ? "云端模型" : "本地模型";
  id("endpoint").textContent = selected.endpoint;
  id("remote").hidden = !selected.cloud;
  id("local-note").hidden = id("refresh").hidden = selected.cloud;
  name.value = selected.name;
  id("installed").hidden = true;
  key.value = "";
  key.placeholder = selected.saved ? "已保存，留空沿用原密钥" :
    selected.env ? "留空使用环境变量" : "请输入服务商提供的 API Key";
  key.required = selected.cloud && !selected.saved && !selected.env;
  id("key-note").textContent = selected.env ?
    "已检测到环境变量。钥匙串中的密钥优先使用。" : "新密钥保存到系统钥匙串，页面不回显。";
  id("delete").hidden = !selected.saved;
  consent.checked = false;
  consent.required = selected.cloud;
  id("help").textContent = selected.cloud ? "填写服务商的模型 ID，无需添加服务商前缀。" :
    "输入完整模型标签，或从本机已安装的模型中选择。";
  show();
  lock(false);
}

async function refresh() {
  if (busy || state.offline || selected.cloud) return;
  const label = id("help"), request = ++refreshId;
  id("refresh").disabled = true;
  label.textContent = "正在读取本机模型…";
  try {
    const response = await fetch("/api/models/local", {cache:"no-store", redirect:"error"});
    if (!response.ok) throw Error();
    const {names} = await response.json();
    if (request !== refreshId) return;
    const list = id("installed");
    list.replaceChildren(new Option("选择已安装模型", ""), ...names.map(value => new Option(value, value)));
    list.hidden = selected.cloud || !names.length;
    if (!selected.cloud) label.textContent = names.length ?
      "本机已安装 " + names.length + " 个模型。可直接选择或输入完整标签。" :
      "未发现本地模型，请检查 Ollama 服务或安装模型。";
  } catch {
    if (request !== refreshId) return;
    id("installed").hidden = true;
    if (!selected.cloud) label.textContent = "无法读取模型列表，请检查本机 Ollama 服务。";
  } finally {
    if (request === refreshId) id("refresh").disabled = false;
  }
}

async function submit(action) {
  if (busy || state.offline) return;
  const removing = action === "delete";
  if (removing && !confirm("从系统钥匙串删除 " + selected.label + " 的 API Key？")) return;
  if (!removing && !form.reportValidity()) return;
  const data = {version:state.version, provider:selected.id, name:removing ? selected.name : name.value.trim()};
  if (!removing && selected.cloud) {
    data.api_key = key.value.trim();
    data.consent = consent.checked;
  }
  lock(true);
  show(action === "test" ? "正在测试推理和返回格式，请稍候…" : "正在更新配置…");
  try {
    const response = await fetch("/api/models/" + action, {
      method:"POST", redirect:"error", cache:"no-store",
      headers:{"Content-Type":"application/json","X-QuantPact":document.querySelector('[name="model-token"]').content},
      body:JSON.stringify(data)
    });
    const result = await response.json();
    if (!response.ok) {
      show(typeof result.detail === "string" ? result.detail : "操作失败，请刷新页面重试。", "error");
    } else if (action === "test") {
      show("连接成功，已验证推理结果 · " + result.elapsed + " 秒。当前配置未改变。", "success");
    } else {
      state = result;
      select(selected.id);
      show(removing ? "已从系统钥匙串删除密钥。" : "已启用 " + selected.name + "，可返回工作台提问。", "success");
    }
  } catch {
    show("操作未完成，请检查工作台服务并刷新页面。", "error");
  } finally {
    lock(false);
    if (!selected.cloud && action === "save") refresh();
    id("result").scrollIntoView({block:"nearest"});
  }
}

for (const button of buttons) button.onclick = () => {
  if (button.dataset.provider === selected.id) return;
  select(button.dataset.provider);
  if (!selected.cloud) refresh();
};
id("installed").onchange = event => {
  if (event.target.value) name.value = event.target.value;
  event.target.value = "";
  show();
};
id("refresh").onclick = refresh;
id("test").onclick = () => submit("test");
id("delete").onclick = () => submit("delete");
form.oninput = () => show();
form.onsubmit = event => {event.preventDefault(); submit("save");};
window.addEventListener("pagehide", () => {key.value = "";});
window.addEventListener("pageshow", event => {if (event.persisted) location.reload();});
select(state.active);
refresh();
