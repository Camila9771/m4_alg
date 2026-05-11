const state = {
  activeTab: "bm4-1",
  timeScales: [],
  timeScale: "fast",
  bm41: { data: null, view: "resource" },
  bm42: { data: null, selectedId: null, expandedIds: new Set() },
  bm43: { data: null, selectedId: null, expandedIds: new Set(["substation:root"]) },
};

const RESOURCE_ORDER = ["ES", "EV", "TCL", "PV", "RL"];

const topologyLabels = {
  substation: "变电站",
  nodeHeterogeneous: "节点",
  transformer: "同类聚合",
  resourceGroup: "资源分类",
  single: "单体资源",
  supplyArea: "供电区",
  blackBoxUser: "黑箱用户",
};

const displayNames = {
  node_7: "节点7",
  node_8: "节点8",
  node_9: "节点9",
  transformer_1_TCL: "节点7温控资源",
  transformer_1_EV: "节点8充换电资源",
  transformer_1_ES: "节点9储能资源",
  transformer_1_PV: "节点9光伏资源",
  transformer_1_RL: "节点9可调节负荷资源",
  supply_area_1: "供电区1",
};

const colors = {
  up: "#2563a8",
  down: "#c2413a",
  base: "#1f8a70",
  fill: "rgba(37, 99, 168, 0.13)",
  grid: "#dce3eb",
  ink: "#17202a",
  muted: "#6b7785",
};

const $ = (sel) => document.querySelector(sel);

function displayName(value) {
  return displayNames[value] || value;
}

function formatNumber(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "-";
  const num = Number(value);
  if (Math.abs(num) < 1e-6) return "0";
  return num.toLocaleString("zh-CN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => toast.classList.remove("show"), 3200);
}

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  const text = await response.text();
  const data = text ? JSON.parse(text) : {};
  if (!response.ok) throw new Error(data.detail || response.statusText);
  return data;
}

/* ─── Drawing (reused for BM4-2 and BM4-3) ─── */

function drawChart(canvas, series) {
  canvas._chartSeries = series;
  canvas._chartMeta = null;
  const cssW = canvas.clientWidth;
  const cssH = canvas.clientHeight;
  if (cssW < 1 || cssH < 1) return;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.floor(cssW * dpr);
  canvas.height = Math.floor(cssH * dpr);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const width = canvas.width / dpr;
  const height = canvas.height / dpr;
  ctx.clearRect(0, 0, width, height);

  if (!series || !series.points?.length) {
    ctx.fillStyle = colors.muted;
    ctx.font = "14px system-ui";
    ctx.fillText("暂无曲线数据", 24, 42);
    return;
  }

  const margin = { top: 24, right: 22, bottom: 46, left: 68 };
  const plotW = width - margin.left - margin.right;
  const plotH = height - margin.top - margin.bottom;
  const values = [];
  series.points.forEach((p) => {
    ["pUp", "pDown", "baseline"].forEach((k) => {
      if (p[k] !== null && p[k] !== undefined) values.push(Number(p[k]));
    });
  });
  let min = Math.min(...values);
  let max = Math.max(...values);
  if (min === max) { min -= 1; max += 1; }
  const pad = (max - min) * 0.14;
  min -= pad;
  max += pad;

  const x = (i) => margin.left + (plotW * i) / Math.max(1, series.points.length - 1);
  const y = (v) => margin.top + ((max - v) / (max - min)) * plotH;

  ctx.strokeStyle = colors.grid;
  ctx.lineWidth = 1;
  ctx.fillStyle = colors.muted;
  ctx.font = "12px system-ui";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let i = 0; i <= 4; i++) {
    const v = min + ((max - min) * i) / 4;
    const yy = y(v);
    ctx.beginPath(); ctx.moveTo(margin.left, yy); ctx.lineTo(margin.left + plotW, yy); ctx.stroke();
    ctx.fillText(formatNumber(v, 1), margin.left - 8, yy);
  }

  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  const step = Math.ceil(series.points.length / 8);
  series.points.forEach((p, i) => {
    if (i % step === 0 || i === series.points.length - 1)
      ctx.fillText(p.label, x(i), margin.top + plotH + 14);
  });

  const up = series.points.filter((p) => p.pUp !== null);
  const dn = series.points.filter((p) => p.pDown !== null);
  if (up.length && dn.length) {
    ctx.beginPath();
    series.points.forEach((p, i) => { const xx = x(i); i === 0 ? ctx.moveTo(xx, y(p.pUp)) : ctx.lineTo(xx, y(p.pUp)); });
    [...series.points].reverse().forEach((p, ri) => { ctx.lineTo(x(series.points.length - 1 - ri), y(p.pDown)); });
    ctx.closePath();
    ctx.fillStyle = colors.fill;
    ctx.fill();
  }

  drawLine(ctx, series.points, "pUp", x, y, colors.up, false);
  drawLine(ctx, series.points, "pDown", x, y, colors.down, true);
  drawLine(ctx, series.points, "baseline", x, y, colors.base, false);

  ctx.strokeStyle = colors.ink;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(margin.left, margin.top);
  ctx.lineTo(margin.left, margin.top + plotH);
  ctx.lineTo(margin.left + plotW, margin.top + plotH);
  ctx.stroke();

  canvas._chartMeta = { margin, plotW, plotH, min, max, dpr };
  canvas._chartImage = ctx.getImageData(0, 0, canvas.width, canvas.height);
}

function drawLine(ctx, points, key, x, y, color, dashed) {
  if (!points.some((p) => p[key] !== null && p[key] !== undefined)) return;
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.setLineDash(dashed ? [6, 5] : []);
  ctx.beginPath();
  points.forEach((p, i) => {
    if (p[key] === null || p[key] === undefined) return;
    i === 0 ? ctx.moveTo(x(i), y(p[key])) : ctx.lineTo(x(i), y(p[key]));
  });
  ctx.stroke();
  ctx.restore();
}

/* ─── Chart tooltip interaction ─── */

function initChartTooltip(canvas) {
  const tooltip = $("#chart-tooltip");

  canvas.addEventListener("mousemove", (e) => {
    const meta = canvas._chartMeta;
    const series = canvas._chartSeries;
    if (!meta || !series?.points?.length) { tooltip.style.display = "none"; return; }

    const rect = canvas.getBoundingClientRect();
    const cssX = e.clientX - rect.left;
    const { margin, plotW, plotH, min, max, dpr } = meta;
    const count = series.points.length;

    const plotX = cssX - margin.left;
    if (plotX < -10 || plotX > plotW + 10) { tooltip.style.display = "none"; return; }

    const nearIdx = Math.max(0, Math.min(count - 1, Math.round((plotX / plotW) * (count - 1))));
    const pointCssX = margin.left + (plotW * nearIdx) / Math.max(1, count - 1);
    const yFn = (v) => margin.top + ((max - v) / (max - min)) * plotH;

    const ctx = canvas.getContext("2d");
    if (canvas._chartImage) ctx.putImageData(canvas._chartImage, 0, 0);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    ctx.save();
    ctx.strokeStyle = "#94a3b8";
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    ctx.moveTo(pointCssX, margin.top);
    ctx.lineTo(pointCssX, margin.top + plotH);
    ctx.stroke();
    ctx.restore();

    const p = series.points[nearIdx];
    [[p.pUp, colors.up], [p.pDown, colors.down], [p.baseline, colors.base]].forEach(([val, color]) => {
      if (val === null || val === undefined) return;
      ctx.beginPath();
      ctx.arc(pointCssX, yFn(val), 4, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = 2;
      ctx.stroke();
    });

    let html = `<div class="tooltip-label">${p.label}</div>`;
    if (p.pUp !== null && p.pUp !== undefined)
      html += `<div class="tooltip-row"><span class="tooltip-dot" style="background:${colors.up}"></span>功率上限: ${formatNumber(p.pUp, 3)} kW</div>`;
    if (p.pDown !== null && p.pDown !== undefined)
      html += `<div class="tooltip-row"><span class="tooltip-dot" style="background:${colors.down}"></span>功率下限: ${formatNumber(p.pDown, 3)} kW</div>`;
    if (p.baseline !== null && p.baseline !== undefined)
      html += `<div class="tooltip-row"><span class="tooltip-dot" style="background:${colors.base}"></span>基准负荷: ${formatNumber(p.baseline, 3)} kW</div>`;
    tooltip.innerHTML = html;
    tooltip.style.display = "block";

    const tw = tooltip.offsetWidth;
    const th = tooltip.offsetHeight;
    let left = e.clientX + 12;
    let top = e.clientY - th / 2;
    if (left + tw > window.innerWidth - 8) left = e.clientX - tw - 12;
    if (top < 8) top = 8;
    if (top + th > window.innerHeight - 8) top = window.innerHeight - th - 8;
    tooltip.style.left = left + "px";
    tooltip.style.top = top + "px";
  });

  canvas.addEventListener("mouseleave", () => {
    tooltip.style.display = "none";
    if (canvas._chartImage && canvas._chartMeta) {
      const ctx = canvas.getContext("2d");
      ctx.putImageData(canvas._chartImage, 0, 0);
    }
  });
}

/* ─── Empty state helpers ─── */

function showPageEmpty(pageId, message) {
  const page = document.getElementById(pageId);
  let el = page.querySelector(".page-empty-state");
  if (!el) {
    el = document.createElement("div");
    el.className = "page-empty-state empty-state";
    page.insertBefore(el, page.firstChild);
  }
  el.innerHTML = `
    <p>${message}</p>
    <p class="empty-state-hint">点击下方按钮运行算法，生成全部时间尺度数据</p>
    <button class="primary-btn empty-state-btn" type="button">运行算法</button>
  `;
  el.querySelector("button").addEventListener("click", () => $("#run-btn").click());
  el.style.display = "";
  Array.from(page.children).forEach((c) => { if (c !== el) c.style.display = "none"; });
}

function hidePageEmpty(pageId) {
  const page = document.getElementById(pageId);
  const el = page.querySelector(".page-empty-state");
  if (el) el.style.display = "none";
  Array.from(page.children).forEach((c) => { if (!c.classList.contains("page-empty-state")) c.style.display = ""; });
}

/* ─── Shared helpers ─── */

function currentScaleMeta() {
  const tab = state.activeTab;
  const payload = tab === "bm4-2" ? state.bm42.data : tab === "bm4-3" ? state.bm43.data : null;
  return payload?.timeScale || state.timeScales.find((s) => s.key === state.timeScale) || {};
}

function sortByResource(items) {
  const rank = (it) => { const i = RESOURCE_ORDER.indexOf(it.resourceType); return i === -1 ? RESOURCE_ORDER.length : i; };
  return [...items].sort((a, b) => rank(a) - rank(b) || String(a.title).localeCompare(String(b.title), "zh-CN"));
}

/* ─── Tab / Scale navigation ─── */

function renderModuleTabs() {
  const tabs = [
    { key: "bm4-1", label: "BM4-1 参数辨识" },
    { key: "bm4-2", label: "BM4-2 单体调节能力" },
    { key: "bm4-3", label: "BM4-3 需求侧资源动态聚合" },
  ];
  const wrap = $("#module-tabs");
  wrap.innerHTML = "";
  tabs.forEach((t) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = t.label;
    btn.className = t.key === state.activeTab ? "active" : "";
    btn.addEventListener("click", () => {
      if (state.activeTab === t.key) return;
      state.activeTab = t.key;
      switchTab();
    });
    wrap.appendChild(btn);
  });
}

function renderScaleTabs() {
  const wrap = $("#scale-tabs");
  wrap.innerHTML = "";
  state.timeScales.forEach((s) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = s.name;
    btn.className = s.key === state.timeScale ? "active" : "";
    btn.addEventListener("click", () => {
      if (state.timeScale === s.key) return;
      state.timeScale = s.key;
      loadCurrentTabData();
    });
    wrap.appendChild(btn);
  });
}

function switchTab() {
  renderModuleTabs();
  document.querySelectorAll(".page-content").forEach((el) => (el.style.display = "none"));
  const page = $(`#page-${state.activeTab}`);
  if (page) page.style.display = "";

  const hideForBm41 = state.activeTab === "bm4-1";
  $("#scale-tabs").style.display = hideForBm41 ? "none" : "";
  $("#status-band").style.display = hideForBm41 ? "none" : "";

  loadCurrentTabData();
}

async function loadCurrentTabData() {
  try {
    if (state.activeTab === "bm4-1") {
      if (!state.bm41.data) state.bm41.data = await fetchJson("/api/bm4-1/params");
      renderBm41();
    } else if (state.activeTab === "bm4-2") {
      state.bm42.data = await fetchJson(`/api/bm4-2/${state.timeScale}`);
      renderBm42();
    } else {
      state.bm43.data = await fetchJson(`/api/bm4-3/${state.timeScale}`);
      renderBm43();
    }
  } catch {
    if (state.activeTab === "bm4-1") state.bm41.data = null;
    else if (state.activeTab === "bm4-2") state.bm42.data = null;
    else state.bm43.data = null;
    if (state.activeTab === "bm4-1") renderBm41();
    else if (state.activeTab === "bm4-2") renderBm42();
    else renderBm43();
  }
  renderScaleTabs();
  renderStatusBand();
}

function renderStatusBand() {
  const scale = currentScaleMeta();
  $("#scale-title").textContent = `${scale.name || "-"} · ${scale.key || state.timeScale}`;
  $("#scale-horizon").textContent = `${scale.horizon || "-"} · ${scale.step || "-"} · dim ${scale.dim || "-"}`;
}

/* ─── BM4-1 参数辨识 ─── */

function renderBm41() {
  if (!state.bm41.data) {
    showPageEmpty("page-bm4-1", "尚未生成参数辨识结果");
    return;
  }
  hidePageEmpty("page-bm4-1");
  renderBm41ViewTabs();
  if (state.bm41.view === "resource") renderBm41ByResource();
  else renderBm41ByNode();
}

function renderBm41ViewTabs() {
  const wrap = $("#bm41-view-tabs");
  wrap.innerHTML = "";
  [{ key: "resource", label: "按资源类型" }, { key: "node", label: "按节点" }].forEach((t) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = t.label;
    btn.className = t.key === state.bm41.view ? "active" : "";
    btn.addEventListener("click", () => { state.bm41.view = t.key; renderBm41(); });
    wrap.appendChild(btn);
  });
}

function paramRange(devices) {
  if (!devices?.length) return "";
  const allParams = devices.flatMap((d) => d.parameters || []);
  if (!allParams.length) return "";
  const label = allParams[0].label;
  const unit = allParams[0].unit;
  const vals = allParams.map((p) => p.value).filter((v) => v !== null && v !== undefined);
  if (!vals.length) return "";
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const fmt = (v) => Number(v).toFixed(2);
  return lo === hi ? `${label} ${fmt(lo)} ${unit}` : `${label} ${fmt(lo)}~${fmt(hi)} ${unit}`;
}

function renderBm41ByResource() {
  const data = state.bm41.data;
  if (!data) return;
  const cardsWrap = $("#bm41-cards");
  const panelsWrap = $("#bm41-panels");
  cardsWrap.innerHTML = "";
  panelsWrap.innerHTML = "";

  RESOURCE_ORDER.forEach((type) => {
    const devices = data[type] || [];
    if (!devices.length) return;
    const typeName = devices[0]?.resourceTypeName || type;

    cardsWrap.innerHTML += `
      <div class="bm41-card">
        <div class="bm41-card-type">${typeName} ${type}</div>
        <div class="bm41-card-count">${devices.length} <span style="font-size:14px;font-weight:400">台</span></div>
        <div class="bm41-card-range">${paramRange(devices)}</div>
      </div>`;

    const deviceHtml = devices.map((d) => `
      <div class="bm41-device">
        <div class="bm41-device-name">${d.name}</div>
        ${(d.parameters || []).map((p) => `<div class="bm41-device-param">${p.label}: ${p.displayValue}</div>`).join("")}
      </div>`).join("");

    panelsWrap.innerHTML += `
      <div class="bm41-group" data-type="${type}">
        <div class="bm41-group-header" onclick="this.parentElement.classList.toggle('collapsed')">
          <span class="bm41-group-toggle">▼</span>
          <span class="bm41-group-title">${typeName} ${type}</span>
          <span class="bm41-group-meta">${devices.length} 台 · ${paramRange(devices)}</span>
        </div>
        <div class="bm41-group-body">${deviceHtml}</div>
      </div>`;
  });
}

function renderBm41ByNode() {
  const data = state.bm41.data;
  if (!data) return;
  const mapping = data.nodeResourceMapping || {};
  const cardsWrap = $("#bm41-cards");
  const panelsWrap = $("#bm41-panels");
  cardsWrap.innerHTML = "";
  panelsWrap.innerHTML = "";

  Object.entries(mapping).forEach(([node, types]) => {
    const allDevices = types.flatMap((t) => data[t] || []);
    cardsWrap.innerHTML += `
      <div class="bm41-card">
        <div class="bm41-card-type">${node}</div>
        <div class="bm41-card-count">${allDevices.length} <span style="font-size:14px;font-weight:400">台</span></div>
        <div class="bm41-card-range">${types.join(", ")}</div>
      </div>`;

    const deviceHtml = allDevices.map((d) => `
      <div class="bm41-device">
        <div class="bm41-device-name">${d.name}</div>
        ${(d.parameters || []).map((p) => `<div class="bm41-device-param">${p.label}: ${p.displayValue}</div>`).join("")}
      </div>`).join("");

    panelsWrap.innerHTML += `
      <div class="bm41-group">
        <div class="bm41-group-header" onclick="this.parentElement.classList.toggle('collapsed')">
          <span class="bm41-group-toggle">▼</span>
          <span class="bm41-group-title">${node}</span>
          <span class="bm41-group-meta">${allDevices.length} 台 · ${types.join(", ")}</span>
        </div>
        <div class="bm41-group-body">${deviceHtml}</div>
      </div>`;
  });
}

/* ─── BM4-2 单体调节能力 ─── */

function bm42Tree() {
  const data = state.bm42.data;
  if (!data) return { resources: [], blackBox: [] };
  const singles = sortByResource(data.single || []);
  const groups = {};
  singles.forEach((s) => {
    if (!groups[s.resourceType]) groups[s.resourceType] = [];
    groups[s.resourceType].push(s);
  });

  const resources = RESOURCE_ORDER.filter((t) => groups[t]).map((type) => ({
    id: `resource:${type}`,
    kind: "resourceGroup",
    title: `${(groups[type][0] || {}).resourceLabel || type}`,
    series: null,
    children: groups[type].map((s) => ({
      id: `single:${s.id}`,
      kind: "single",
      title: s.title,
      series: s,
      children: [],
    })),
  }));

  const blackBox = (data.blackBoxUsers || []).map((u) => ({
    id: `bb:${u.id}`,
    kind: "blackBoxUser",
    title: u.title,
    series: u,
    children: [],
  }));

  return { resources, blackBox };
}

function flatTree(nodes) {
  return nodes.flatMap((n) => [n, ...flatTree(n.children || [])]);
}

function getSelected(tree, stateObj) {
  const flat = flatTree(tree);
  if (!flat.length) return null;
  if (!stateObj.selectedId || !flat.some((n) => n.id === stateObj.selectedId)) {
    stateObj.selectedId = flat.find((n) => n.series)?.id || flat[0].id;
  }
  return flat.find((n) => n.id === stateObj.selectedId) || flat[0];
}

function renderTreeNodes(container, tree, stateObj, onRender) {
  container.innerHTML = "";
  if (!tree.length) { container.innerHTML = '<div class="muted">暂无数据</div>'; return; }
  tree.forEach((n) => container.appendChild(buildTreeNode(n, 0, stateObj, onRender)));
}

function buildTreeNode(node, depth, stateObj, onRender) {
  const hasChildren = Boolean(node.children?.length);
  const isExpanded = stateObj.expandedIds.has(node.id);
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = `tree-node ${node.id === stateObj.selectedId ? "active" : ""}`;
  btn.style.setProperty("--depth", depth);

  const metaParts = [];
  if (node.children?.length) metaParts.push(`${node.children.length} 个下级`);
  const stats = node.series?.stats;
  if (stats?.maxPUp !== null && stats?.maxPUp !== undefined) metaParts.push(`功率上限 ${formatNumber(stats.maxPUp)} kW`);
  if (!metaParts.length && node.series?.containedResources?.length)
    metaParts.push(node.series.containedResources.join(", "));

  btn.innerHTML = `
    <span class="tree-toggle">${hasChildren ? (isExpanded ? "−" : "+") : ""}</span>
    <span class="tree-kind">${topologyLabels[node.kind] || node.kind}</span>
    <span class="tree-main">${node.title}</span>
    <span class="tree-meta">${metaParts.join(" · ")}</span>
  `;
  btn.addEventListener("click", (e) => {
    if (hasChildren && !node.series) {
      isExpanded ? stateObj.expandedIds.delete(node.id) : stateObj.expandedIds.add(node.id);
      const firstLeaf = flatTree(node.children).find((c) => c.series);
      if (firstLeaf) stateObj.selectedId = firstLeaf.id;
      onRender();
      return;
    }
    if (e.target.closest(".tree-toggle") && hasChildren) {
      isExpanded ? stateObj.expandedIds.delete(node.id) : stateObj.expandedIds.add(node.id);
      onRender();
      return;
    }
    stateObj.selectedId = node.id;
    onRender();
  });

  const frag = document.createDocumentFragment();
  frag.appendChild(btn);
  if (isExpanded) (node.children || []).forEach((c) => frag.appendChild(buildTreeNode(c, depth + 1, stateObj, onRender)));
  return frag;
}

function renderPanel(prefix, series) {
  const kpiEl = $(`#object-kpi-grid${prefix}`);
  const energyEl = $(`#energy-box${prefix}`);
  const titleEl = $(`#chart-title${prefix}`);
  const subEl = $(`#chart-subtitle${prefix}`);
  const baselineEl = $(`#baseline-legend${prefix}`);
  const bodyEl = $(`#detail-body${prefix}`);
  const canvas = $(`#bounds-chart${prefix}`);

  const stats = series?.stats || {};
  titleEl.textContent = series?.title || "-";
  subEl.textContent = series?.description || "";
  baselineEl.style.display = series?.points?.some((p) => p.baseline !== null) ? "" : "none";

  kpiEl.innerHTML = [
    ["资源类型", series?.resourceLabel || "-"],
    ["下级数量", `${series?.containedResources?.length || 0}`],
    ["功率上限峰值", `${formatNumber(stats.maxPUp)} kW`],
    ["功率下限谷值", `${formatNumber(stats.minPDown)} kW`],
    ["总能量上限", `${formatNumber(stats.eUp, 3)} kWh`],
    ["总能量下限", `${formatNumber(stats.eDown, 3)} kWh`],
  ].map(([l, v]) => `<div class="kpi"><span>${l}</span><strong>${v}</strong></div>`).join("");

  energyEl.innerHTML = `
    <div class="metric"><span>总能量上限 / kWh</span><strong>${formatNumber(stats.eUp, 3)}</strong></div>
    <div class="metric"><span>总能量下限 / kWh</span><strong>${formatNumber(stats.eDown, 3)}</strong></div>
    <div class="metric"><span>功率上限峰值 / kW</span><strong>${formatNumber(stats.maxPUp, 3)}</strong></div>
    <div class="metric"><span>功率下限谷值 / kW</span><strong>${formatNumber(stats.minPDown, 3)}</strong></div>
  `;

  bodyEl.innerHTML = (series?.points || []).map((r) => `
    <tr>
      <td>${r.label}</td>
      <td>${formatNumber(r.pDown, 3)}</td>
      <td>${formatNumber(r.pUp, 3)}</td>
      <td>${formatNumber(r.baseline, 3)}</td>
    </tr>`).join("");

  window.requestAnimationFrame(() => drawChart(canvas, series));
}

function renderBm42() {
  if (!state.bm42.data) {
    showPageEmpty("page-bm4-2", "尚未生成单体调节能力数据");
    return;
  }
  hidePageEmpty("page-bm4-2");

  const { resources, blackBox } = bm42Tree();
  const allNodes = [...flatTree(resources), ...flatTree(blackBox)];

  if (!state.bm42.selectedId || !allNodes.some((n) => n.id === state.bm42.selectedId)) {
    state.bm42.selectedId = allNodes.find((n) => n.series)?.id || allNodes[0]?.id;
  }
  const selected = allNodes.find((n) => n.id === state.bm42.selectedId) || allNodes[0];

  renderTreeNodes($("#topology-tree"), resources, state.bm42, renderBm42);

  const bbDivider = $("#blackbox-divider");
  const bbTree = $("#blackbox-tree");
  if (blackBox.length) {
    bbDivider.style.display = "";
    renderTreeNodes(bbTree, blackBox, state.bm42, renderBm42);
  } else {
    bbDivider.style.display = "none";
    bbTree.innerHTML = "";
  }

  $("#object-summary").innerHTML = selected?.series
    ? `<strong>${selected.title}</strong><span>${topologyLabels[selected.kind] || ""} · ${selected.series.resourceLabel || ""}</span>`
    : '<div class="muted">暂无对象</div>';
  $("#children-list").innerHTML = "";

  renderPanel("", selected?.series);
}

/* ─── BM4-3 需求侧资源动态聚合 ─── */

function bm43Tree() {
  const data = state.bm43.data;
  if (!data) return { topo: [], supply: [] };
  const mapping = data.nodeResourceMapping || {};
  const transformerSeries = sortByResource(data.transformer || []);
  const nodeSeries = data.nodeHeterogeneous || [];
  const substation = data.substation;

  const nodeNodes = Object.entries(mapping).map(([nodeName, types]) => {
    const nodeDisplayName = displayName(nodeName);
    const nodeData = nodeSeries.find((n) => n.title === nodeDisplayName || n.title === nodeName || n.id.includes(nodeName.replace("node_", "node_")));
    const children = types
      .map((type) => transformerSeries.find((t) => t.resourceType === type))
      .filter(Boolean)
      .map((t) => ({
        id: `transformer:${t.id}`,
        kind: "transformer",
        title: `${t.resourceLabel} 同类聚合`,
        series: t,
        children: [],
      }));
    return {
      id: `node:${nodeName}`,
      kind: "nodeHeterogeneous",
      title: `${nodeDisplayName} [${types.join(",")}]`,
      series: nodeData || null,
      children,
    };
  });

  const topo = [{
    id: "substation:root",
    kind: "substation",
    title: substation?.title || "变电站",
    series: substation,
    children: nodeNodes,
  }];

  const supply = [];
  if (data.supplyArea) {
    supply.push({
      id: "supply:area_1",
      kind: "supplyArea",
      title: `供电区1 [${(data.supplyArea.containedResources || []).join(",")}]`,
      series: data.supplyArea,
      children: [],
    });
  }

  return { topo, supply };
}

function renderBm43() {
  if (!state.bm43.data) {
    showPageEmpty("page-bm4-3", "尚未生成需求侧资源动态聚合数据");
    return;
  }
  hidePageEmpty("page-bm4-3");

  const { topo, supply } = bm43Tree();
  const allNodes = [...flatTree(topo), ...flatTree(supply)];

  if (!state.bm43.selectedId || !allNodes.some((n) => n.id === state.bm43.selectedId)) {
    state.bm43.selectedId = allNodes[0]?.id;
  }
  const selected = allNodes.find((n) => n.id === state.bm43.selectedId) || allNodes[0];

  renderTreeNodes($("#topology-tree-3"), topo, state.bm43, renderBm43);
  renderTreeNodes($("#supply-area-tree"), supply, state.bm43, renderBm43);

  const summaryEl = $("#object-summary-3");
  summaryEl.innerHTML = selected?.series
    ? `<strong>${selected.title}</strong><span>${topologyLabels[selected.kind] || ""} · ${selected.series.resourceLabel || ""}</span>`
    : '<div class="muted">暂无对象</div>';

  const childrenWrap = $("#children-list-3");
  const children = selected?.children || [];
  if (!children.length) {
    childrenWrap.innerHTML = '<div class="muted">无下级对象</div>';
  } else {
    childrenWrap.innerHTML = "";
    children.forEach((c) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "child-item";
      btn.innerHTML = `<span>${topologyLabels[c.kind] || c.kind}</span><strong>${c.title}</strong>`;
      btn.addEventListener("click", () => { state.bm43.selectedId = c.id; renderBm43(); });
      childrenWrap.appendChild(btn);
    });
  }

  renderPanel("-3", selected?.series);
}

/* ─── Algorithm run ─── */

async function runAlgorithm() {
  const btn = $("#run-btn");
  const overlay = $("#run-overlay");
  const elapsedEl = $("#run-elapsed");
  btn.disabled = true;
  overlay.style.display = "";

  const start = Date.now();
  const timer = setInterval(() => {
    elapsedEl.textContent = `已用时 ${Math.floor((Date.now() - start) / 1000)} 秒`;
  }, 1000);
  elapsedEl.textContent = "已用时 0 秒";

  try {
    await fetchJson("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ timeScale: "all" }),
    });
    state.bm41.data = null;
    await loadCurrentTabData();
    showToast("算法运行完成（全部时间尺度）");
  } catch (err) {
    showToast("算法执行失败: " + err.message);
  } finally {
    clearInterval(timer);
    overlay.style.display = "none";
    btn.disabled = false;
  }
}

/* ─── Expand / Collapse ─── */

function expandAll(tree, stateObj) {
  flatTree(tree).filter((n) => n.children?.length).forEach((n) => stateObj.expandedIds.add(n.id));
}

function collapseAll(stateObj) {
  stateObj.expandedIds = new Set();
}

/* ─── Init ─── */

async function init() {
  $("#run-btn").addEventListener("click", runAlgorithm);

  initChartTooltip($("#bounds-chart"));
  initChartTooltip($("#bounds-chart-3"));

  $("#expand-all-btn").addEventListener("click", () => { const { resources } = bm42Tree(); expandAll(resources, state.bm42); renderBm42(); });
  $("#collapse-all-btn").addEventListener("click", () => { collapseAll(state.bm42); renderBm42(); });
  $("#expand-all-btn-3").addEventListener("click", () => {
    const { topo, supply } = bm43Tree();
    expandAll(topo, state.bm43);
    expandAll(supply, state.bm43);
    renderBm43();
  });
  $("#collapse-all-btn-3").addEventListener("click", () => { collapseAll(state.bm43); renderBm43(); });

  window.addEventListener("resize", () => {
    if (state.activeTab === "bm4-2") {
      const { resources, blackBox } = bm42Tree();
      const all = [...flatTree(resources), ...flatTree(blackBox)];
      const sel = all.find((n) => n.id === state.bm42.selectedId);
      drawChart($("#bounds-chart"), sel?.series);
    } else if (state.activeTab === "bm4-3") {
      const { topo, supply } = bm43Tree();
      const all = [...flatTree(topo), ...flatTree(supply)];
      const sel = all.find((n) => n.id === state.bm43.selectedId);
      drawChart($("#bounds-chart-3"), sel?.series);
    }
  });

  try {
    const data = await fetchJson("/api/time-scales");
    state.timeScales = data.items || [];
  } catch {
    state.timeScales = [];
  }
  if (!state.timeScales.some((s) => s.key === state.timeScale)) state.timeScale = state.timeScales[0]?.key || "fast";

  switchTab();
}

init();
