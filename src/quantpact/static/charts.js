"use strict";
const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const data = JSON.parse($("#series")?.textContent || "[]");

function switchTab() {
  if (!$(".controls")) return;
  const tab = $$("nav a").find(a => a.hash === location.hash) || $("nav a");
  const view = tab.dataset.tab;
  document.body.dataset.view = view;
  $("h1").textContent = tab.textContent;
  $$("nav a").forEach(a => a === tab ? a.setAttribute("aria-current","page") : a.removeAttribute("aria-current"));
  $$("[data-panel]").forEach(p => p.hidden = !p.dataset.panel.split(" ").includes(view));
  $$(".period a,.step[href]").forEach(a => a.hash = tab.hash);
  window.scrollTo(0,0);
}

switchTab();
window.addEventListener("hashchange", switchTab);
window.addEventListener("pageshow", () => {
  document.body.classList.remove("loading");
});
const form = $(".controls");
form.addEventListener("change", () => {
  document.body.classList.add("loading");
  const params = new URLSearchParams(new FormData(form));
  location.assign("/?" + params + location.hash);
});
$$(".period a, .step[href], .brand").forEach(a =>
  a.addEventListener("click", () => document.body.classList.add("loading")));
$(".info")?.addEventListener("click", () => {
  const note = $(".formula");
  note.hidden = !note.hidden;
  $(".info").setAttribute("aria-expanded", String(!note.hidden));
});

function series(values, xs, y, color, id, base, spark=false) {
  let segments = [];
  values.forEach((value, i) => {
    if (value == null) return;
    if (values[i-1] == null || data[i-1].version !== data[i].version) segments.push([]);
    segments.at(-1).push([xs[i], y(value)]);
  });
  let svg = `<defs><linearGradient id="${id}" x2="0" y2="1">
    <stop stop-color="${color}" stop-opacity="${spark ? 0.29 : 0.19}"/>
    <stop offset="1" stop-color="${color}" stop-opacity=".018"/>
    </linearGradient></defs>`;
  for (const points of segments) {
    const coords = points.join(" ");
    svg += `<polygon points="${points[0][0]},${base} ${coords} ${points.at(-1)[0]},${base}" fill="url(#${id})"/>
      <polyline points="${coords}" fill="none" stroke="${color}" stroke-linejoin="round" stroke-width="${spark?1.8:2.5}"/>`;
    if (!spark || points.length === 1) {
      for (const [x,y] of points) svg += `<circle cx="${x}" cy="${y}" r="${spark?1.6:4.4}" fill="white" stroke="${color}" stroke-width="2"/>`;
    }
  }
  return svg;
}

function sparklines() {
  $$(".spark").forEach(el => {
    const w = el.clientWidth, h = el.clientHeight, key = el.dataset.series;
    if (!w) return;
    const values = data.map(r => r.counts[key]);
    const valid = values.filter(v => v != null);
    if (!valid.length || values.at(-1) == null) return;
    const min = Math.min(...valid), range = Math.max(...valid)-min;
    const y = v => range ? h-5-(h-10)*(v-min)/range : h/2;
    const xs = values.map((_,i) => 2+i*(w-4)/Math.max(values.length-1,1));
    el.innerHTML = `<svg width="${w}" height="${h}">${series(values,xs,y,getComputedStyle(el).getPropertyValue("--accent"),"mini"+key,h,true)}</svg>`;
  });
}

function plot() {
  const el = $("#plot"), w=el.clientWidth, h=el.clientHeight;
  if (!w) return;
  const left=w<500?38:52, right=w<500?17:20, base=h-32;
  const span=(w-left-right)/Math.max(1,data.length-1);
  const xs=data.map((_,i) => data.length===1 ? w/2 : left+span*i);
  const y=n => base-n*(base-18)/100;
  let svg="";
  for (let n=0;n<=100;n+=20) {
    svg+=`<text x="${left-11}" y="${y(n)+4}" text-anchor="end">${n}%</text>
        <path d="M${left-4} ${y(n)} H${w-right+5}" stroke="${n?"#cbd6e8":"#92a0b8"}" stroke-dasharray="${n?"4 4":"none"}"/>`;
  }
  const step=Math.ceil(data.length/(w<500?5:10));
  data.forEach((row,i) => {
    if ((data.length-1-i)%step===0)
      svg+=`<text x="${xs[i]}" y="${base+23}" text-anchor="middle">${row.day.slice(5)}</text>`;
  });
  for (const [key,color] of [["advance","#1d72ff"],["ma20","#9144fa"]])
    svg+=series(data.map(r=>r[key]),xs,y,color,key,base);
  svg+=`<path id="guide" visibility="hidden" stroke="#91a5cd" stroke-dasharray="3 4"/>`;
  const dailyOnly = !Object.hasOwn(data[0], "ma20");
  const title=(row,key,a,b)=>key==="ma20" && row.limited ? "历史名单待复核" : row[key]==null ? "无可比样本" : row[key].toFixed(1)+"% ("+row.counts[a]+"/"+row.counts[b]+")";
  data.forEach((row,i)=>{
    svg+=`<rect tabindex="0" aria-label="${row.day} 上涨占比 ${title(row,"advance",1,0)}${dailyOnly?"":" 站上均线占比 "+title(row,"ma20",5,4)}" data-i="${i}" x="${Math.max(0,xs[i]-span/2)}" width="${Math.min(w,xs[i]+span/2)-Math.max(0,xs[i]-span/2)}" height="${base+8}" fill="transparent"/>`;
  });
  el.innerHTML = `<svg width="${w}" height="${h}">${svg}</svg><div class="tooltip" hidden></div>`;
  const tip=$(".tooltip"), guide=$("#guide");
  function hide(){tip.hidden=true;guide.setAttribute("visibility","hidden")}
  $$("#plot rect").forEach(hit=>{
    function show() {
      const i=Number(hit.dataset.i), row=data[i];
      tip.innerHTML=`<b>${row.day}</b><span>上涨占比　${title(row,"advance",1,0)}</span>${dailyOnly?"":"<span>站上 MA20　"+title(row,"ma20",5,4)+"</span>"}`;
      tip.hidden=false;
      tip.style.left=Math.max(0,Math.min(w-tip.offsetWidth,xs[i]+(xs[i]>w/2?-tip.offsetWidth-12:12)))+"px";
      guide.setAttribute("d",`M${xs[i]} 12V${base}`);
      guide.setAttribute("visibility","visible");
    }
    ["mouseenter","focus","click"].forEach(ev=>hit.addEventListener(ev,show));
    ["mouseleave","blur"].forEach(ev=>hit.addEventListener(ev,hide));
  });
}

function donut(){
  const [total,...parts]=data.at(-1).counts;
  let offset=0, content="";
  const colors=["#f24e5b","#22bf76","#a5afc1"];
  if (!total || parts.slice(0,3).includes(null)) {
    content='<circle cx="110" cy="110" r="83" fill="none" stroke="#edf1f8" stroke-width="50"/>';
  } else {
    parts.slice(0,3).forEach((count,i)=>{
      if (!count) return;
      const share=count/total, gap=share===1?0:0.003;
      const angle=2*Math.PI*(offset+share/2)-Math.PI/2;
      content+=`<circle cx="110" cy="110" r="83" fill="none" pathLength="1" stroke="${colors[i]}" stroke-width="50"
          stroke-dasharray="${share-gap} 1" stroke-dashoffset="${-offset}" transform="rotate(-90 110 110)"/>`;
      if (share>=.115) content+=`<text x="${110+83*Math.cos(angle)}" y="${115+83*Math.sin(angle)}" text-anchor="middle" font-size="14" font-weight="650" fill="white">${(share*100).toFixed(1)}%</text>`;
      offset+=share;
    });
  }
  $("#donut").insertAdjacentHTML("beforeend",`<svg viewBox="0 0 220 220" aria-hidden="true">${content}</svg>`);
}

if (data.length){
  donut();
  const resize=new ResizeObserver(()=>{
    if (!$("#plot")) return resize.disconnect();
    plot();sparklines();
  });
  resize.observe($("#plot"));
  resize.observe($(".summary"));
}
