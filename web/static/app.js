const state = {
  timeScales: [],
  timeScale: "fast",
  payload: null,
  selectedNodeId: null,
  expandedNodeIds: new Set(["substation:demo", "feeder:feeder_1", "transformer:transformer_1"]),
};

const levelLabels = {
  single: "BM4-2 单体资源",
  transformer: "BM4-3 台区同类聚合",
  transformerTotal: "台区汇总",
  feeder: "BM4-3 馈线异类聚合",
  substation: "BM4-3 变电站约束聚合",
};

const topologyLabels = {
  substation: "站",
  feeder: "线",
  transformer: "台区",
  transformerResource: "同类聚合",
  single: "单体资源",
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

const $ = (selector) => document.querySelector(selector);

function formatNumber(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "-";
  return Number(value).toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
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
  if (!response.ok) {
    throw new Error(data.detail || response.statusText);
  }
  return data;
}

function currentScaleMeta() {
  return state.payload?.timeScale || state.timeScales.find((item) => item.key === state.timeScale) || {};
}

function asArray(value) {
  if (!value) return [];
  return Array.isArray(value) ? value : [value];
}

function getLevelSeries(level) {
  const results = state.payload?.results || {};
  const value = results[level];
  return asArray(value);
}

function sumValues(values) {
  const nums = values.filter((value) => value !== null && value !== undefined && !Number.isNaN(Number(value))).map(Number);
  return nums.length ? nums.reduce((total, value) => total + value, 0) : null;
}

function statsFromPoints(points, eUp, eDown) {
  const pUp = points.map((point) => point.pUp).filter((value) => value !== null && value !== undefined);
  const pDown = points.map((point) => point.pDown).filter((value) => value !== null && value !== undefined);
  return {
    maxPUp: pUp.length ? Math.max(...pUp) : null,
    minPDown: pDown.length ? Math.min(...pDown) : null,
    avgPUp: pUp.length ? pUp.reduce((total, value) => total + value, 0) / pUp.length : null,
    avgPDown: pDown.length ? pDown.reduce((total, value) => total + value, 0) / pDown.length : null,
    eUp,
    eDown,
  };
}

function buildSyntheticSeries(id, title, description, children) {
  const series = children.map((child) => child.series).filter(Boolean);
  const template = series[0];
  if (!template) return null;
  const points = template.points.map((point, index) => ({
    ...point,
    pUp: sumValues(series.map((item) => item.points[index]?.pUp)),
    pDown: sumValues(series.map((item) => item.points[index]?.pDown)),
    baseline: sumValues(series.map((item) => item.points[index]?.baseline)),
  }));
  const eUp = sumValues(series.map((item) => item.stats?.eUp));
  const eDown = sumValues(series.map((item) => item.stats?.eDown));
  return {
    id,
    level: "transformerTotal",
    title,
    description,
    resourceType: "MIX",
    resourceLabel: "台区汇总",
    source: "由当前台区5类同类聚合结果汇总",
    global: template.global,
    containedResources: series.map((item) => item.resourceType),
    stats: statsFromPoints(points, eUp, eDown),
    points,
  };
}

function transformerNameFromTitle(title) {
  const match = String(title || "").match(/^(transformer_\d+)/i);
  return match ? match[1] : "transformer_1";
}

function sortByResource(items) {
  const order = ["ES", "EV", "TCL", "PV", "RL"];
  const rank = (item) => {
    const index = order.indexOf(item.resourceType);
    return index === -1 ? order.length : index;
  };
  return [...items].sort((a, b) => rank(a) - rank(b) || String(a.title).localeCompare(String(b.title), "zh-CN"));
}

function buildTopology() {
  const results = state.payload?.results || {};
  const substation = results.substation;
  const feeder = results.feeder;
  const transformerSeries = sortByResource(getLevelSeries("transformer"));
  const singleSeries = sortByResource(getLevelSeries("single"));
  const transformerName = transformerNameFromTitle(transformerSeries[0]?.title);

  const resourceNodes = transformerSeries.map((series) => {
    const singles = singleSeries
      .filter((item) => item.resourceType === series.resourceType)
      .map((item) => ({
        id: `single:${item.id}`,
        kind: "single",
        title: item.title,
        series: item,
        children: [],
      }));
    return {
      id: `transformer-resource:${series.resourceType}`,
      kind: "transformerResource",
      title: series.resourceLabel,
      series,
      children: singles,
    };
  });

  const transformerNode = {
    id: `transformer:${transformerName}`,
    kind: "transformer",
    title: transformerName,
    series: buildSyntheticSeries(
      `transformer-total:${transformerName}`,
      transformerName,
      "演示台区汇总：当前按5类同类聚合结果合成，正式多台区需要真实拓扑归属数据。",
      resourceNodes,
    ),
    children: resourceNodes,
  };

  const feederNode = {
    id: "feeder:feeder_1",
    kind: "feeder",
    title: feeder?.title || "feeder_1",
    series: feeder,
    children: [transformerNode],
  };

  return [
    {
      id: "substation:demo",
      kind: "substation",
      title: substation?.title || "演示变电站",
      series: substation,
      children: [feederNode],
    },
  ];
}

function flattenTree(nodes) {
  return nodes.flatMap((node) => [node, ...flattenTree(node.children || [])]);
}

function pathToNode(nodes, targetId, ancestors = []) {
  for (const node of nodes) {
    const path = [...ancestors, node];
    if (node.id === targetId) return path;
    const childPath = pathToNode(node.children || [], targetId, path);
    if (childPath) return childPath;
  }
  return null;
}

function expandableNodeIds(nodes) {
  return flattenTree(nodes)
    .filter((node) => node.children?.length)
    .map((node) => node.id);
}

function getSelectedSeries() {
  return getSelectedNode()?.series || null;
}

function getSelectedNode() {
  const nodes = flattenTree(buildTopology());
  if (!nodes.length) return null;
  if (!state.selectedNodeId || !nodes.some((node) => node.id === state.selectedNodeId)) {
    state.selectedNodeId = nodes[0].id;
  }
  return nodes.find((node) => node.id === state.selectedNodeId) || nodes[0];
}

function selectedPathText() {
  const tree = buildTopology();
  const selected = getSelectedNode();
  if (!selected) return "-";
  return (pathToNode(tree, selected.id) || [selected]).map((node) => node.title).join(" / ");
}

function renderScaleTabs() {
  const wrap = $("#scale-tabs");
  wrap.innerHTML = "";
  state.timeScales.forEach((scale) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = scale.name;
    button.className = scale.key === state.timeScale ? "active" : "";
    button.addEventListener("click", () => {
      if (state.timeScale === scale.key) return;
      state.timeScale = scale.key;
      loadResults();
    });
    wrap.appendChild(button);
  });
}

function expandAllTopology() {
  state.expandedNodeIds = new Set(expandableNodeIds(buildTopology()));
  renderDashboard();
}

function collapseAllTopology() {
  state.expandedNodeIds = new Set();
  renderDashboard();
}

function nodeMetaText(node) {
  const children = node.children?.length || 0;
  const stats = node.series?.stats || {};
  const parts = [];
  if (children) parts.push(`${children} 个下级`);
  if (stats.maxPUp !== null && stats.maxPUp !== undefined) parts.push(`pUp ${formatNumber(stats.maxPUp)} kW`);
  if (!parts.length && node.series?.resourceLabel) parts.push(node.series.resourceLabel);
  return parts.join(" · ");
}

function renderTreeNode(node, depth = 0) {
  const hasChildren = Boolean(node.children?.length);
  const isExpanded = state.expandedNodeIds.has(node.id);
  const toggleLabel = hasChildren ? (isExpanded ? "−" : "+") : "";
  const button = document.createElement("button");
  button.type = "button";
  button.className = `tree-node ${node.id === state.selectedNodeId ? "active" : ""}`;
  button.style.setProperty("--depth", depth);
  button.innerHTML = `
    <span class="tree-toggle">${toggleLabel}</span>
    <span class="tree-kind">${topologyLabels[node.kind] || node.kind}</span>
    <span class="tree-main">${node.title}</span>
    <span class="tree-meta">${nodeMetaText(node)}</span>
  `;
  button.addEventListener("click", (event) => {
    if (event.target.closest(".tree-toggle") && hasChildren) {
      if (isExpanded) state.expandedNodeIds.delete(node.id);
      else state.expandedNodeIds.add(node.id);
      renderDashboard();
      return;
    }
    state.selectedNodeId = node.id;
    renderDashboard();
  });

  const fragment = document.createDocumentFragment();
  fragment.appendChild(button);
  if (isExpanded) {
    (node.children || []).forEach((child) => fragment.appendChild(renderTreeNode(child, depth + 1)));
  }
  return fragment;
}

function renderTopologyTree() {
  const wrap = $("#topology-tree");
  const tree = buildTopology();
  wrap.innerHTML = "";
  if (!tree.length) {
    wrap.innerHTML = '<div class="muted">暂无拓扑结果</div>';
    return;
  }
  if (!state.selectedNodeId) state.selectedNodeId = tree[0].id;
  tree.forEach((node) => wrap.appendChild(renderTreeNode(node)));
}

function renderObjectSummary() {
  const node = getSelectedNode();
  const series = node?.series;
  if (!node || !series) {
    $("#object-summary").innerHTML = '<div class="muted">暂无对象</div>';
    return;
  }
  $("#object-summary").innerHTML = `
    <strong>${node.title}</strong>
    <span>${topologyLabels[node.kind] || node.kind} · ${series.resourceLabel || "-"} · ${series.source || "-"}</span>
  `;
}

function renderChildrenList() {
  const node = getSelectedNode();
  const children = node?.children || [];
  const wrap = $("#children-list");
  if (!children.length) {
    wrap.innerHTML = '<div class="muted">无下级对象</div>';
    return;
  }
  wrap.innerHTML = "";
  children.forEach((child) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "child-item";
    button.innerHTML = `
      <span>${topologyLabels[child.kind] || child.kind}</span>
      <strong>${child.title}</strong>
      <small>${nodeMetaText(child)}</small>
    `;
    button.addEventListener("click", () => {
      state.selectedNodeId = child.id;
      renderDashboard();
    });
    wrap.appendChild(button);
  });
}

function objectKpiItems() {
  const node = getSelectedNode();
  const series = node?.series || {};
  const stats = series.stats || {};
  return [
    ["对象层级", topologyLabels[node?.kind] || "-"],
    ["下级数量", `${node?.children?.length || 0}`],
    ["pUp 峰值", `${formatNumber(stats.maxPUp)} kW`],
    ["pDown 谷值", `${formatNumber(stats.minPDown)} kW`],
    ["eUp", `${formatNumber(stats.eUp, 3)} kWh`],
    ["eDown", `${formatNumber(stats.eDown, 3)} kWh`],
  ];
}

function renderObjectKpis() {
  $("#object-kpi-grid").innerHTML = objectKpiItems()
    .map(([label, value]) => `<div class="kpi"><span>${label}</span><strong>${value}</strong></div>`)
    .join("");
}

function renderHeader() {
  const scale = currentScaleMeta();
  $("#scale-title").textContent = `${scale.name || "-"} · ${scale.key || state.timeScale}`;
  $("#scale-horizon").textContent = `${scale.horizon || "-"} · ${scale.step || "-"} · dim ${scale.dim || "-"}`;
  $("#current-path").textContent = selectedPathText();
  $("#summary-source").textContent = state.payload?.summarySource || "-";
}

function renderEnergy(series) {
  const stats = series?.stats || {};
  $("#energy-box").innerHTML = `
    <div class="metric"><span>eUp / kWh</span><strong>${formatNumber(stats.eUp, 3)}</strong></div>
    <div class="metric"><span>eDown / kWh</span><strong>${formatNumber(stats.eDown, 3)}</strong></div>
    <div class="metric"><span>pUp 峰值 / kW</span><strong>${formatNumber(stats.maxPUp, 3)}</strong></div>
    <div class="metric"><span>pDown 谷值 / kW</span><strong>${formatNumber(stats.minPDown, 3)}</strong></div>
  `;
}

function renderTable(series) {
  const rows = series?.points || [];
  $("#detail-body").innerHTML = rows
    .map(
      (row) => `
        <tr>
          <td>${row.label}</td>
          <td>${formatNumber(row.pDown, 3)}</td>
          <td>${formatNumber(row.pUp, 3)}</td>
          <td>${formatNumber(row.baseline, 3)}</td>
        </tr>
      `,
    )
    .join("");
}

function drawChart(series) {
  const canvas = $("#bounds-chart");
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.max(640, Math.floor(rect.width * dpr));
  canvas.height = Math.max(300, Math.floor(rect.height * dpr));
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
  series.points.forEach((point) => {
    ["pUp", "pDown", "baseline"].forEach((key) => {
      if (point[key] !== null && point[key] !== undefined) values.push(Number(point[key]));
    });
  });
  let min = Math.min(...values);
  let max = Math.max(...values);
  if (min === max) {
    min -= 1;
    max += 1;
  }
  const padding = (max - min) * 0.14;
  min -= padding;
  max += padding;

  const x = (index) => margin.left + (plotW * index) / Math.max(1, series.points.length - 1);
  const y = (value) => margin.top + ((max - value) / (max - min)) * plotH;

  ctx.strokeStyle = colors.grid;
  ctx.lineWidth = 1;
  ctx.fillStyle = colors.muted;
  ctx.font = "12px system-ui";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let i = 0; i <= 4; i += 1) {
    const value = min + ((max - min) * i) / 4;
    const yy = y(value);
    ctx.beginPath();
    ctx.moveTo(margin.left, yy);
    ctx.lineTo(margin.left + plotW, yy);
    ctx.stroke();
    ctx.fillText(formatNumber(value, 1), margin.left - 8, yy);
  }

  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  const labelStep = Math.ceil(series.points.length / 8);
  series.points.forEach((point, index) => {
    if (index % labelStep === 0 || index === series.points.length - 1) {
      ctx.fillText(point.label, x(index), margin.top + plotH + 14);
    }
  });

  const upPoints = series.points.filter((point) => point.pUp !== null);
  const downPoints = series.points.filter((point) => point.pDown !== null);
  if (upPoints.length && downPoints.length) {
    ctx.beginPath();
    series.points.forEach((point, index) => {
      const xx = x(index);
      const yy = y(point.pUp);
      if (index === 0) ctx.moveTo(xx, yy);
      else ctx.lineTo(xx, yy);
    });
    [...series.points].reverse().forEach((point, reverseIndex) => {
      const index = series.points.length - 1 - reverseIndex;
      ctx.lineTo(x(index), y(point.pDown));
    });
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
}

function drawLine(ctx, points, key, x, y, color, dashed) {
  const available = points.filter((point) => point[key] !== null && point[key] !== undefined);
  if (!available.length) return;
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.setLineDash(dashed ? [6, 5] : []);
  ctx.beginPath();
  points.forEach((point, index) => {
    if (point[key] === null || point[key] === undefined) return;
    const xx = x(index);
    const yy = y(point[key]);
    if (index === 0) ctx.moveTo(xx, yy);
    else ctx.lineTo(xx, yy);
  });
  ctx.stroke();
  ctx.restore();
}

function renderChartPanel() {
  const node = getSelectedNode();
  const series = getSelectedSeries();
  const levelLabel = series ? levelLabels[series.level] || topologyLabels[node?.kind] || "结果对象" : "结果对象";
  $("#chart-title").textContent = series ? `${topologyLabels[node?.kind] || levelLabel} · ${series.title}` : levelLabel;
  $("#chart-subtitle").textContent = series?.description || "";
  $("#baseline-legend").style.display = series?.points?.some((point) => point.baseline !== null) ? "" : "none";
  renderObjectKpis();
  renderEnergy(series);
  renderChildrenList();
  renderTable(series);
  window.requestAnimationFrame(() => drawChart(series));
}

function renderDashboard() {
  renderScaleTabs();
  renderTopologyTree();
  renderObjectSummary();
  renderHeader();
  renderChartPanel();
}

async function loadTimeScales() {
  const data = await fetchJson("/api/time-scales");
  state.timeScales = data.items || [];
  if (!state.timeScales.some((item) => item.key === state.timeScale)) {
    state.timeScale = state.timeScales[0]?.key || "fast";
  }
}

async function loadResults() {
  try {
    const data = await fetchJson(`/api/results/${state.timeScale}`);
    state.payload = data;
    state.selectedNodeId = null;
    state.expandedNodeIds = new Set(["substation:demo", "feeder:feeder_1", "transformer:transformer_1"]);
    renderDashboard();
  } catch (error) {
    showToast(error.message);
    renderScaleTabs();
  }
}

async function runAlgorithm() {
  const button = $("#run-btn");
  button.disabled = true;
  button.textContent = "运行中";
  try {
    state.payload = await fetchJson("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ timeScale: state.timeScale }),
    });
    state.selectedNodeId = null;
    state.expandedNodeIds = new Set(["substation:demo", "feeder:feeder_1", "transformer:transformer_1"]);
    renderDashboard();
    showToast("算法运行完成");
  } catch (error) {
    showToast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "运行算法";
  }
}

async function init() {
  $("#run-btn").addEventListener("click", runAlgorithm);
  $("#expand-all-btn").addEventListener("click", expandAllTopology);
  $("#collapse-all-btn").addEventListener("click", collapseAllTopology);
  window.addEventListener("resize", () => drawChart(getSelectedSeries()));
  await loadTimeScales();
  renderScaleTabs();
  await loadResults();
}

init().catch((error) => showToast(error.message));
