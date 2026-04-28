const state = {
  timeScales: [],
  timeScale: "fast",
  payload: null,
  level: "substation",
  selectedId: null,
};

const levelLabels = {
  single: "BM4-2 单体资源",
  transformer: "BM4-3 台区同类聚合",
  feeder: "BM4-3 馈线异类聚合",
  substation: "BM4-3 变电站约束聚合",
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

function getLevelSeries(level = state.level) {
  const results = state.payload?.results || {};
  const value = results[level];
  if (!value) return [];
  return Array.isArray(value) ? value : [value];
}

function getSelectedSeries() {
  const series = getLevelSeries();
  if (!series.length) return null;
  return series.find((item) => item.id === state.selectedId) || series[0];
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

function renderLevelTabs() {
  const wrap = $("#level-tabs");
  wrap.innerHTML = "";
  Object.entries(levelLabels).forEach(([key, label]) => {
    const count = getLevelSeries(key).length;
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = `${label} (${count})`;
    button.className = key === state.level ? "active" : "";
    button.addEventListener("click", () => {
      state.level = key;
      state.selectedId = null;
      renderDashboard();
    });
    wrap.appendChild(button);
  });
}

function renderSeriesList() {
  const wrap = $("#series-list");
  const series = getLevelSeries();
  wrap.innerHTML = "";
  if (!series.length) {
    wrap.innerHTML = '<div class="muted">暂无结果</div>';
    return;
  }
  if (!state.selectedId || !series.some((item) => item.id === state.selectedId)) {
    state.selectedId = series[0].id;
  }
  series.forEach((item) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `series-item ${item.id === state.selectedId ? "active" : ""}`;
    button.innerHTML = `<strong>${item.title}</strong><span>${item.resourceLabel} · ${formatNumber(item.stats.maxPUp)} / ${formatNumber(item.stats.minPDown)} kW</span>`;
    button.addEventListener("click", () => {
      state.selectedId = item.id;
      renderDashboard();
    });
    wrap.appendChild(button);
  });
}

function kpiItems() {
  const kpis = state.payload?.kpis || {};
  const sub = kpis.substation || {};
  const feeder = kpis.feeder || {};
  const single = kpis.single || {};
  const transformer = kpis.transformer || {};
  return [
    ["变电站 pUp 峰值", `${formatNumber(sub.maxPUp)} kW`],
    ["变电站 pDown 谷值", `${formatNumber(sub.minPDown)} kW`],
    ["单体设备数量", `${single.count || 0}`],
    ["台区资源类型", `${transformer.count || 0}`],
    ["馈线 eUp", `${formatNumber(feeder.eUp)} kWh`],
    ["馈线 eDown", `${formatNumber(feeder.eDown)} kWh`],
    ["单体合计 eUp", `${formatNumber(single.totalEUp)} kWh`],
    ["单体合计 eDown", `${formatNumber(single.totalEDown)} kWh`],
  ];
}

function renderKpis() {
  $("#kpi-grid").innerHTML = kpiItems()
    .map(([label, value]) => `<div class="kpi"><span>${label}</span><strong>${value}</strong></div>`)
    .join("");
}

function renderHeader() {
  const scale = currentScaleMeta();
  $("#scale-title").textContent = `${scale.name || "-"} · ${scale.key || state.timeScale}`;
  $("#scale-horizon").textContent = scale.horizon || "-";
  $("#scale-step").textContent = `${scale.step || "-"} · dim ${scale.dim || "-"}`;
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
  const series = getSelectedSeries();
  $("#chart-title").textContent = series ? `${levelLabels[state.level]} · ${series.title}` : levelLabels[state.level];
  $("#chart-subtitle").textContent = series?.description || "";
  $("#baseline-legend").style.display = series?.points?.some((point) => point.baseline !== null) ? "" : "none";
  renderEnergy(series);
  renderTable(series);
  window.requestAnimationFrame(() => drawChart(series));
}

function renderDashboard() {
  renderScaleTabs();
  renderHeader();
  renderKpis();
  renderLevelTabs();
  renderSeriesList();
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
    if (!getLevelSeries(state.level).length) state.level = "substation";
    state.selectedId = null;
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
    state.selectedId = null;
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
  window.addEventListener("resize", () => drawChart(getSelectedSeries()));
  await loadTimeScales();
  renderScaleTabs();
  await loadResults();
}

init().catch((error) => showToast(error.message));
