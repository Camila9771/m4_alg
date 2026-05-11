# BM4 前端 UI 改造实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 适配新算法输出（节点级异类聚合、黑箱用户、供电区聚合），将单页面改造为 BM4-1/BM4-2/BM4-3 三 Tab 页面，统一中文字段命名。

**Architecture:** 渐进改造现有纯 HTML/CSS/JS + FastAPI 架构。后端拆分为 3 个独立 API 端点，前端通过顶层 Tab 切换三个页面，各页面按需加载数据。复用现有 Canvas 图表、拓扑树渲染等组件。

**Tech Stack:** Python FastAPI, 原生 JavaScript, HTML5 Canvas, CSS3

**Spec:** `docs/superpowers/specs/2026-05-10-bm4-ui-upgrade-design.md`

---

## File Structure

| 文件 | 职责 | 改动类型 |
|-----|------|---------|
| `web/app.py` | 后端 API：新增 3 个端点，移除旧端点 | 修改 |
| `web/static/index.html` | HTML 结构：顶层 Tab、BM4-1 容器、BM4-2 黑箱用户区域 | 修改 |
| `web/static/styles.css` | 样式：顶层 Tab、资源卡片、折叠面板、黑箱用户区、供电区分隔 | 修改 |
| `web/static/app.js` | 前端逻辑：Tab 切换、BM4-1/2/3 渲染、拓扑树重构、中文字段 | 修改 |

---

### Task 1: 后端 — 新增 BM4-1 参数辨识 API

**Files:**
- Modify: `web/app.py`

- [ ] **Step 1: 添加常量和加载函数**

在 `web/app.py` 中，在 `OUTPUT_DIR` 行之后添加 `PARAM_ID_OUTPUT_DIR`，在 `RESULT_DESCRIPTIONS` 中添加新层级描述，添加 `NODE_RESOURCE_MAPPING`：

```python
# 在 OUTPUT_DIR = ALGORITHM_DIR / "BM4Output" 之后添加
PARAM_ID_OUTPUT_DIR = ALGORITHM_DIR / "ParamIdentificationOutput"
```

```python
# 替换 RESULT_DESCRIPTIONS
RESULT_DESCRIPTIONS = {
    "single": "BM4-2 单体资源能力可行域",
    "blackBoxUser": "BM4-2 黑箱用户能力估计",
    "transformer": "BM4-3 台区级同类聚合能力",
    "nodeHeterogeneous": "BM4-3 节点级异类聚合能力",
    "supplyArea": "BM4-3 供电区级异类聚合能力",
    "substation": "BM4-3 变电站级拓扑/潮流约束能力",
}
```

```python
# 在 RESULT_DESCRIPTIONS 之后添加
NODE_RESOURCE_MAPPING: dict[str, list[str]] = {
    "node_7": ["TCL"],
    "node_8": ["EV"],
    "node_9": ["ES", "PV", "RL"],
}
```

- [ ] **Step 2: 添加 BM4-1 API 路由**

在 `web/app.py` 的路由区域（`@app.get("/api/time-scales")` 之前）添加：

```python
@app.get("/api/bm4-1/params")
def bm4_1_params() -> dict[str, Any]:
    core_params_path = PARAM_ID_OUTPUT_DIR / "identified_core_params.json"
    if not core_params_path.exists():
        raise HTTPException(status_code=404, detail="尚未生成参数辨识结果，请先运行算法")
    data = read_json(core_params_path)
    data["nodeResourceMapping"] = NODE_RESOURCE_MAPPING
    return data
```

- [ ] **Step 3: 验证 BM4-1 API**

Run: `cd /Users/zhenghongli/dev/power/m4_alg && .venv12/bin/python -c "from web.app import app; import json; from fastapi.testclient import TestClient; c=TestClient(app); r=c.get('/api/bm4-1/params'); print(r.status_code); d=r.json(); print(list(d.keys())); print(len(d.get('ES',[])), len(d.get('EV',[])), len(d.get('TCL',[])), len(d.get('PV',[])), len(d.get('RL',[]))); print(d.get('nodeResourceMapping'))"`

Expected: 状态码 200，keys 包含 `meta, ES, EV, TCL, PV, RL, nodeResourceMapping`，每类 3 台设备，nodeResourceMapping 包含 node_7/8/9 映射。

- [ ] **Step 4: Commit**

```bash
git add web/app.py
git commit -m "feat: 新增 /api/bm4-1/params 参数辨识接口"
```

---

### Task 2: 后端 — 新增 BM4-2 单体能力 API（含黑箱用户）

**Files:**
- Modify: `web/app.py`

- [ ] **Step 1: 添加黑箱用户数据加载函数**

在 `load_transformer_results()` 函数之后添加：

```python
def load_black_box_user_results(scale_dir: Path) -> list[dict[str, Any]]:
    root = scale_dir / "BM4-2-black_box_user_bounds"
    if not root.exists():
        return []
    results = []
    for path in sorted(root.glob("*_bounds.json")):
        data = read_json(path)
        series = normalize_series(data, "mixResults", "blackBoxUser", path, "BLACKBOXUSER")
        bb_info = data.get("blackBoxUser") or {}
        series["title"] = bb_info.get("name") or series["title"]
        series["estimationMethod"] = bb_info.get("estimationMethod", "")
        results.append(series)
    return results
```

- [ ] **Step 2: 添加 BM4-2 API 路由**

在 `bm4_1_params()` 路由之后添加：

```python
@app.get("/api/bm4-2/{time_scale}")
def bm4_2_results(time_scale: str) -> dict[str, Any]:
    validate_time_scale(time_scale)
    scale_dir = OUTPUT_DIR / time_scale
    if not scale_dir.exists():
        raise HTTPException(status_code=404, detail=f"尚未生成 {time_scale} 时间尺度结果，请先运行算法")
    summary_path = scale_dir / "module4_summary.json"
    summary = read_json(summary_path) if summary_path.exists() else {}
    return {
        "timeScale": summary.get("timeScale") or TIME_SCALES[time_scale],
        "single": load_single_resource_results(scale_dir),
        "blackBoxUsers": load_black_box_user_results(scale_dir),
    }
```

- [ ] **Step 3: 验证 BM4-2 API**

Run: `cd /Users/zhenghongli/dev/power/m4_alg && .venv12/bin/python -c "from web.app import app; from fastapi.testclient import TestClient; c=TestClient(app); r=c.get('/api/bm4-2/fast'); d=r.json(); print(r.status_code); print('single:', len(d['single'])); print('blackBoxUsers:', len(d['blackBoxUsers'])); bb=d['blackBoxUsers'][0]; print('bb title:', bb['title'], 'method:', bb['estimationMethod'])"`

Expected: 200, single 15 项, blackBoxUsers 2 项, 黑箱用户 title 为 "黑箱用户01", estimationMethod 为 "meter_history_quantile_envelope"。

- [ ] **Step 4: Commit**

```bash
git add web/app.py
git commit -m "feat: 新增 /api/bm4-2/{time_scale} 单体能力接口（含黑箱用户）"
```

---

### Task 3: 后端 — 新增 BM4-3 聚合分析 API

**Files:**
- Modify: `web/app.py`

- [ ] **Step 1: 添加节点异类聚合和供电区加载函数**

在 `load_black_box_user_results()` 之后添加：

```python
def load_node_heterogeneous_results(scale_dir: Path) -> list[dict[str, Any]]:
    root = scale_dir / "BM4-3-node_heterogeneous"
    if not root.exists():
        return []
    results = []
    for path in sorted(root.glob("node_*_aggregation_result.json")):
        results.append(normalize_series(read_json(path), "mixResults", "nodeHeterogeneous", path, "MIX"))
    return results


def load_supply_area_result(scale_dir: Path) -> dict[str, Any] | None:
    return load_optional_series(
        scale_dir / "BM4-3-supply_area" / "supply_area_1_aggregation_result.json",
        "mixResults",
        "supplyArea",
        "MIX",
    )
```

- [ ] **Step 2: 添加 BM4-3 API 路由**

在 `bm4_2_results()` 路由之后添加：

```python
@app.get("/api/bm4-3/{time_scale}")
def bm4_3_results(time_scale: str) -> dict[str, Any]:
    validate_time_scale(time_scale)
    scale_dir = OUTPUT_DIR / time_scale
    if not scale_dir.exists():
        raise HTTPException(status_code=404, detail=f"尚未生成 {time_scale} 时间尺度结果，请先运行算法")
    summary_path = scale_dir / "module4_summary.json"
    summary = read_json(summary_path) if summary_path.exists() else {}
    substation = load_optional_series(
        scale_dir / "BM4-3-substation_powerflow" / "substation_powerflow_result.json",
        "aggregationResults",
        "substation",
        "POWERFLOW_AGGREGATION",
    )
    return {
        "timeScale": summary.get("timeScale") or TIME_SCALES[time_scale],
        "transformer": load_transformer_results(scale_dir),
        "nodeHeterogeneous": load_node_heterogeneous_results(scale_dir),
        "supplyArea": load_supply_area_result(scale_dir),
        "substation": substation,
        "nodeResourceMapping": NODE_RESOURCE_MAPPING,
    }
```

- [ ] **Step 3: 验证 BM4-3 API**

Run: `cd /Users/zhenghongli/dev/power/m4_alg && .venv12/bin/python -c "from web.app import app; from fastapi.testclient import TestClient; c=TestClient(app); r=c.get('/api/bm4-3/fast'); d=r.json(); print(r.status_code); print('transformer:', len(d['transformer'])); print('nodeHeter:', len(d['nodeHeterogeneous'])); print('supplyArea:', d['supplyArea']['title'] if d['supplyArea'] else None); print('substation:', d['substation']['title'] if d['substation'] else None); print('mapping:', d['nodeResourceMapping'])"`

Expected: 200, transformer 5 项, nodeHeterogeneous 3 项 (node_7/8/9), supplyArea title "supply_area_1", substation title 含 "变电站", mapping 正确。

- [ ] **Step 4: Commit**

```bash
git add web/app.py
git commit -m "feat: 新增 /api/bm4-3/{time_scale} 聚合分析接口"
```

---

### Task 4: 后端 — 移除旧 API，更新 /api/run

**Files:**
- Modify: `web/app.py`

- [ ] **Step 1: 移除旧的 load_result_payload 和 /api/results 路由**

删除 `load_result_payload()` 函数（从 `def load_result_payload` 到 `return` 语句结束的整个函数体）。

删除 `@app.get("/api/results/{time_scale}")` 路由及其 `results()` 函数。

- [ ] **Step 2: 更新 run_algorithm_sync 返回值**

将 `run_algorithm_sync()` 函数中最后一行 `return load_result_payload(time_scale)` 改为：

```python
def run_algorithm_sync(time_scale: str) -> dict[str, Any]:
    validate_time_scale(time_scale)
    if not ALGORITHM_DIR.exists():
        raise HTTPException(status_code=500, detail=f"算法目录不存在: {ALGORITHM_DIR}")
    with run_lock:
        python_bin = os.environ.get("BM4_PYTHON", sys.executable)
        command = [python_bin, str(ALGORITHM_DIR / "BM4Pipeline.py"), "--time-scale", time_scale]
        env = {
            **os.environ,
            "MPLCONFIGDIR": os.environ.get("MPLCONFIGDIR", "/tmp/m4_alg_matplotlib"),
        }
        process = subprocess.run(
            command,
            cwd=ALGORITHM_DIR,
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
            env=env,
        )
        if process.returncode != 0:
            detail = (process.stderr or process.stdout or "算法执行失败").strip()
            raise HTTPException(status_code=500, detail=detail[-2000:])
        return {"status": "ok", "timeScale": time_scale}
```

- [ ] **Step 3: 也可以移除不再需要的 aggregate_kpis 函数**

删除 `aggregate_kpis()` 函数，它只被旧的 `load_result_payload()` 使用。

- [ ] **Step 4: 验证无导入错误**

Run: `cd /Users/zhenghongli/dev/power/m4_alg && .venv12/bin/python -c "from web.app import app; print('import ok')"`

Expected: `import ok`

- [ ] **Step 5: Commit**

```bash
git add web/app.py
git commit -m "refactor: 移除旧的 /api/results 端点，简化 /api/run 返回"
```

---

### Task 5: 前端 — HTML 结构改造

**Files:**
- Modify: `web/static/index.html`

- [ ] **Step 1: 重写 index.html**

将 `web/static/index.html` 内容替换为以下完整内容：

```html
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>BM4 可调节潜力评估</title>
    <link rel="stylesheet" href="/static/styles.css" />
  </head>
  <body>
    <div class="app-shell">
      <header class="topbar">
        <div>
          <div class="eyebrow">模块 4</div>
          <h1>可调节潜力评估</h1>
        </div>
        <div class="actions">
          <div id="module-tabs" class="segmented" aria-label="算法层级"></div>
          <div id="scale-tabs" class="segmented" aria-label="时间尺度"></div>
          <button id="run-btn" class="primary-btn" type="button">运行算法</button>
        </div>
      </header>

      <main>
        <section class="status-band" id="status-band">
          <div>
            <span class="muted">当前尺度</span>
            <strong id="scale-title">-</strong>
          </div>
          <div>
            <span class="muted">预测范围</span>
            <strong id="scale-horizon">-</strong>
          </div>
          <div>
            <span class="muted">当前路径</span>
            <strong id="current-path">-</strong>
          </div>
          <div>
            <span class="muted">数据源</span>
            <strong id="summary-source">-</strong>
          </div>
        </section>

        <!-- BM4-1 参数辨识 -->
        <section id="page-bm4-1" class="page-content" style="display:none">
          <div class="bm41-toolbar">
            <div id="bm41-view-tabs" class="segmented" aria-label="视图切换"></div>
          </div>
          <div id="bm41-cards" class="bm41-cards"></div>
          <div id="bm41-panels" class="bm41-panels"></div>
        </section>

        <!-- BM4-2 单体能力 -->
        <section id="page-bm4-2" class="page-content" style="display:none">
          <section class="workspace">
            <aside class="sidebar">
              <div class="section-title tree-title">
                <span>资源列表</span>
                <span class="tree-actions">
                  <button id="expand-all-btn" type="button">全部展开</button>
                  <button id="collapse-all-btn" type="button">全部折叠</button>
                </span>
              </div>
              <div id="topology-tree" class="topology-tree"></div>
              <div class="section-title compact">当前对象</div>
              <div id="object-summary" class="object-summary"></div>
            </aside>

            <section class="panel">
              <div class="panel-head">
                <div>
                  <h2 id="chart-title">-</h2>
                  <p id="chart-subtitle">-</p>
                </div>
                <div class="legend">
                  <span><i class="line up"></i>功率上限</span>
                  <span><i class="line down"></i>功率下限</span>
                  <span id="baseline-legend"><i class="line base"></i>基准负荷</span>
                </div>
              </div>
              <section class="kpi-grid object-kpi-grid" id="object-kpi-grid"></section>
              <div class="chart-wrap">
                <canvas id="bounds-chart" width="960" height="420"></canvas>
              </div>
              <div class="detail-grid">
                <div>
                  <div class="section-title">能量边界</div>
                  <div id="energy-box" class="metric-pair"></div>
                </div>
                <div>
                  <div class="section-title">下级构成</div>
                  <div id="children-list" class="children-list"></div>
                </div>
              </div>
              <div class="detail-grid table-section">
                <div class="table-panel">
                  <div class="section-title">时序明细</div>
                  <div class="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>时段</th>
                          <th>功率下限/kW</th>
                          <th>功率上限/kW</th>
                          <th>基准/kW</th>
                        </tr>
                      </thead>
                      <tbody id="detail-body"></tbody>
                    </table>
                  </div>
                </div>
              </div>
            </section>
          </section>

          <div class="blackbox-section">
            <div class="blackbox-header">
              <h2>黑箱用户能力估计</h2>
              <p class="muted">基于电表历史功率曲线的分位数包络估计</p>
            </div>
            <div id="blackbox-cards" class="blackbox-cards"></div>
          </div>
        </section>

        <!-- BM4-3 聚合分析 -->
        <section id="page-bm4-3" class="page-content" style="display:none">
          <section class="workspace">
            <aside class="sidebar">
              <div class="section-title tree-title">
                <span>拓扑层级</span>
                <span class="tree-actions">
                  <button id="expand-all-btn-3" type="button">全部展开</button>
                  <button id="collapse-all-btn-3" type="button">全部折叠</button>
                </span>
              </div>
              <div id="topology-tree-3" class="topology-tree"></div>
              <div class="supply-area-divider"></div>
              <div id="supply-area-tree" class="topology-tree"></div>
              <div class="section-title compact">当前对象</div>
              <div id="object-summary-3" class="object-summary"></div>
            </aside>

            <section class="panel">
              <div class="panel-head">
                <div>
                  <h2 id="chart-title-3">-</h2>
                  <p id="chart-subtitle-3">-</p>
                </div>
                <div class="legend">
                  <span><i class="line up"></i>功率上限</span>
                  <span><i class="line down"></i>功率下限</span>
                  <span id="baseline-legend-3"><i class="line base"></i>基准负荷</span>
                </div>
              </div>
              <section class="kpi-grid object-kpi-grid" id="object-kpi-grid-3"></section>
              <div class="chart-wrap">
                <canvas id="bounds-chart-3" width="960" height="420"></canvas>
              </div>
              <div class="detail-grid">
                <div>
                  <div class="section-title">能量边界</div>
                  <div id="energy-box-3" class="metric-pair"></div>
                </div>
                <div>
                  <div class="section-title">下级构成</div>
                  <div id="children-list-3" class="children-list"></div>
                </div>
              </div>
              <div class="detail-grid table-section">
                <div class="table-panel">
                  <div class="section-title">时序明细</div>
                  <div class="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>时段</th>
                          <th>功率下限/kW</th>
                          <th>功率上限/kW</th>
                          <th>基准/kW</th>
                        </tr>
                      </thead>
                      <tbody id="detail-body-3"></tbody>
                    </table>
                  </div>
                </div>
              </div>
            </section>
          </section>
        </section>
      </main>
    </div>

    <div id="toast" class="toast" role="status"></div>
    <script src="/static/app.js"></script>
  </body>
</html>
```

关键变化：
- 新增 `#module-tabs`（BM4-1/2/3 切换）
- 三个 `page-content` section，默认都隐藏
- BM4-2 page 复用原有 workspace 结构 + 新增 `blackbox-section`
- BM4-3 page 有独立的 sidebar（含 `supply-area-divider` 和 `supply-area-tree`）
- 图表图例已改为中文：功率上限/功率下限
- 表头已改为中文：功率下限/kW、功率上限/kW

- [ ] **Step 2: Commit**

```bash
git add web/static/index.html
git commit -m "feat: 重构 HTML 支持 BM4-1/2/3 三 Tab 页面"
```

---

### Task 6: 前端 — CSS 样式新增

**Files:**
- Modify: `web/static/styles.css`

- [ ] **Step 1: 在文件末尾（`@media (max-width: 560px)` 块之前）添加新样式**

在 `web/static/styles.css` 中，找到 `@media (max-width: 560px)` 这一行，在其之前插入：

```css
/* === BM4 Tab 与页面 === */

.page-content {
  animation: fadeIn 0.2s ease;
}

@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

/* BM4-1 参数辨识 */

.bm41-toolbar {
  margin-bottom: 16px;
}

.bm41-cards {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 18px;
}

.bm41-card {
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel);
  text-align: center;
  cursor: pointer;
  transition: border-color 0.15s;
}

.bm41-card:hover {
  border-color: var(--blue);
}

.bm41-card-type {
  color: var(--blue);
  font-size: 13px;
  font-weight: 700;
}

.bm41-card-count {
  margin: 6px 0 4px;
  font-size: 24px;
  font-weight: 800;
  line-height: 1.2;
}

.bm41-card-range {
  color: var(--muted);
  font-size: 12px;
}

.bm41-panels {
  display: grid;
  gap: 8px;
}

.bm41-group {
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel);
  overflow: hidden;
}

.bm41-group-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px;
  background: #f5f7fa;
  cursor: pointer;
  user-select: none;
}

.bm41-group-header:hover {
  background: #eef4fa;
}

.bm41-group-toggle {
  font-weight: 700;
  color: #36536f;
  width: 16px;
}

.bm41-group-title {
  font-weight: 600;
  flex: 1;
}

.bm41-group-meta {
  color: var(--muted);
  font-size: 12px;
}

.bm41-group-body {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px 16px;
}

.bm41-device {
  min-width: 140px;
  flex: 1;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: #fbfcfe;
}

.bm41-device-name {
  font-weight: 600;
  font-size: 13px;
  margin-bottom: 4px;
}

.bm41-device-param {
  color: var(--muted);
  font-size: 12px;
}

/* BM4-2 黑箱用户 */

.blackbox-section {
  margin-top: 24px;
  padding-top: 20px;
  border-top: 2px dashed var(--line);
}

.blackbox-header {
  margin-bottom: 14px;
}

.blackbox-header h2 {
  margin-bottom: 4px;
}

.blackbox-cards {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.blackbox-card {
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel);
  cursor: pointer;
  transition: border-color 0.15s;
}

.blackbox-card:hover,
.blackbox-card.active {
  border-color: var(--blue);
}

.blackbox-card.active {
  background: var(--blue-soft);
}

.blackbox-card-title {
  font-weight: 600;
  margin-bottom: 8px;
}

.blackbox-card-stats {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
}

.blackbox-card-stat {
  font-size: 12px;
}

.blackbox-card-stat span {
  color: var(--muted);
}

.blackbox-card-stat strong {
  display: block;
  font-size: 14px;
  margin-top: 2px;
}

/* BM4-3 供电区分隔 */

.supply-area-divider {
  margin: 12px 0;
  border-top: 2px dashed var(--line);
  position: relative;
}

.supply-area-divider::after {
  content: "无拓扑场景";
  position: absolute;
  top: -8px;
  left: 8px;
  padding: 0 6px;
  background: var(--panel);
  color: var(--muted);
  font-size: 10px;
  font-weight: 700;
}
```

- [ ] **Step 2: 更新响应式断点**

在 `@media (max-width: 980px)` 块中的 `.status-band, .kpi-grid, .object-kpi-grid, .workspace, .detail-grid` 规则里，追加 `.bm41-cards, .blackbox-cards`：

```css
  .status-band,
  .kpi-grid,
  .object-kpi-grid,
  .workspace,
  .detail-grid,
  .bm41-cards,
  .blackbox-cards {
    grid-template-columns: 1fr;
  }
```

- [ ] **Step 3: Commit**

```bash
git add web/static/styles.css
git commit -m "feat: 新增 BM4-1 卡片/面板、黑箱用户区、供电区分隔样式"
```

---

### Task 7: 前端 JS — 完全重写 app.js

**Files:**
- Modify: `web/static/app.js`

由于改动量大（Tab 切换、三个页面各自的状态管理和渲染函数、拓扑树重构），直接重写 `app.js`。保留所有现有的工具函数（`formatNumber`、`showToast`、`fetchJson`、`drawChart`、`drawLine`），重构状态管理和渲染逻辑。

- [ ] **Step 1: 重写 app.js 全文**

将 `web/static/app.js` 替换为以下完整内容：

```javascript
const state = {
  activeTab: "bm4-3",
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
  single: "单体资源",
  supplyArea: "供电区",
  blackBoxUser: "黑箱用户",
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
    { key: "bm4-2", label: "BM4-2 单体能力" },
    { key: "bm4-3", label: "BM4-3 聚合分析" },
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
  $("#run-btn").style.display = hideForBm41 ? "none" : "";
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
    renderScaleTabs();
    renderStatusBand();
  } catch (err) {
    showToast(err.message);
    renderScaleTabs();
  }
}

function renderStatusBand() {
  const scale = currentScaleMeta();
  $("#scale-title").textContent = `${scale.name || "-"} · ${scale.key || state.timeScale}`;
  $("#scale-horizon").textContent = `${scale.horizon || "-"} · ${scale.step || "-"} · dim ${scale.dim || "-"}`;
  $("#current-path").textContent = "-";
  $("#summary-source").textContent = "-";
}

/* ─── BM4-1 参数辨识 ─── */

function renderBm41() {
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

/* ─── BM4-2 单体能力 ─── */

function bm42Tree() {
  const data = state.bm42.data;
  if (!data) return [];
  const singles = sortByResource(data.single || []);
  const groups = {};
  singles.forEach((s) => {
    if (!groups[s.resourceType]) groups[s.resourceType] = [];
    groups[s.resourceType].push(s);
  });

  return RESOURCE_ORDER.filter((t) => groups[t]).map((type) => ({
    id: `resource:${type}`,
    kind: "transformer",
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
  const tree = bm42Tree();
  const selected = getSelected(tree, state.bm42);

  renderTreeNodes($("#topology-tree"), tree, state.bm42, renderBm42);
  $("#object-summary").innerHTML = selected?.series
    ? `<strong>${selected.title}</strong><span>${topologyLabels[selected.kind] || ""} · ${selected.series.resourceLabel || ""}</span>`
    : '<div class="muted">暂无对象</div>';
  $("#children-list").innerHTML = "";

  renderPanel("", selected?.series);
  renderBm42BlackBox();
}

function renderBm42BlackBox() {
  const users = state.bm42.data?.blackBoxUsers || [];
  const wrap = $("#blackbox-cards");
  wrap.innerHTML = "";
  users.forEach((u) => {
    const stats = u.stats || {};
    const card = document.createElement("div");
    card.className = `blackbox-card ${state.bm42.selectedId === `bb:${u.id}` ? "active" : ""}`;
    card.innerHTML = `
      <div class="blackbox-card-title">${u.title}</div>
      <div class="blackbox-card-stats">
        <div class="blackbox-card-stat"><span>功率上限峰值</span><strong>${formatNumber(stats.maxPUp)} kW</strong></div>
        <div class="blackbox-card-stat"><span>功率下限谷值</span><strong>${formatNumber(stats.minPDown)} kW</strong></div>
        <div class="blackbox-card-stat"><span>总能量上限</span><strong>${formatNumber(stats.eUp, 3)} kWh</strong></div>
        <div class="blackbox-card-stat"><span>总能量下限</span><strong>${formatNumber(stats.eDown, 3)} kWh</strong></div>
      </div>
    `;
    card.addEventListener("click", () => {
      state.bm42.selectedId = `bb:${u.id}`;
      renderPanel("", u);
      renderBm42BlackBox();
    });
    wrap.appendChild(card);
  });
}

/* ─── BM4-3 聚合分析 ─── */

function bm43Tree() {
  const data = state.bm43.data;
  if (!data) return { topo: [], supply: [] };
  const mapping = data.nodeResourceMapping || {};
  const transformerSeries = sortByResource(data.transformer || []);
  const nodeSeries = data.nodeHeterogeneous || [];
  const substation = data.substation;

  const nodeNodes = Object.entries(mapping).map(([nodeName, types]) => {
    const nodeData = nodeSeries.find((n) => n.title === nodeName || n.id.includes(nodeName.replace("node_", "node_")));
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
      title: `${nodeName} [${types.join(",")}]`,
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
  btn.disabled = true;
  btn.textContent = "运行中";
  try {
    await fetchJson("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ timeScale: state.timeScale }),
    });
    state.bm41.data = null;
    await loadCurrentTabData();
    showToast("算法运行完成");
  } catch (err) {
    showToast(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "运行算法";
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

  $("#expand-all-btn").addEventListener("click", () => { expandAll(bm42Tree(), state.bm42); renderBm42(); });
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
      const sel = getSelected(bm42Tree(), state.bm42);
      drawChart($("#bounds-chart"), sel?.series);
    } else if (state.activeTab === "bm4-3") {
      const { topo, supply } = bm43Tree();
      const all = [...flatTree(topo), ...flatTree(supply)];
      const sel = all.find((n) => n.id === state.bm43.selectedId);
      drawChart($("#bounds-chart-3"), sel?.series);
    }
  });

  const data = await fetchJson("/api/time-scales");
  state.timeScales = data.items || [];
  if (!state.timeScales.some((s) => s.key === state.timeScale)) state.timeScale = state.timeScales[0]?.key || "fast";

  switchTab();
}

init().catch((err) => showToast(err.message));
```

- [ ] **Step 2: 在 styles.css 中补充折叠面板的 collapsed 状态样式**

在 `.bm41-group-body` 规则之后添加：

```css
.bm41-group.collapsed .bm41-group-body {
  display: none;
}

.bm41-group.collapsed .bm41-group-toggle {
  transform: rotate(-90deg);
}
```

- [ ] **Step 3: Commit**

```bash
git add web/static/app.js web/static/styles.css
git commit -m "feat: 重写前端JS支持BM4-1/2/3三Tab页面、拓扑树重构、中文字段"
```

---

### Task 8: 集成验证

**Files:** 无新改动，验证所有功能

- [ ] **Step 1: 启动服务**

Run: `cd /Users/zhenghongli/dev/power/m4_alg && .venv12/bin/uvicorn web.app:app --host 0.0.0.0 --port 8000`

在浏览器打开 http://localhost:8000

- [ ] **Step 2: 验证 BM4-3 聚合分析页面（默认 Tab）**

检查项：
- 顶部出现 `[BM4-1 参数辨识] [BM4-2 单体能力] [BM4-3 聚合分析]` Tab，BM4-3 高亮
- 时间尺度切换器正常显示
- 左侧拓扑树显示：变电站 → node_7[TCL] / node_8[EV] / node_9[ES,PV,RL] → 各自的同类聚合
- 虚线分隔后显示供电区1
- 点击任意节点，右侧显示对应图表和指标
- 所有字段使用中文：功率上限、功率下限、总能量上限、总能量下限

- [ ] **Step 3: 验证 BM4-2 单体能力页面**

检查项：
- 切换到 BM4-2 Tab
- 左侧树按资源类型分组：ES 储能 / EV 电动汽车 / ...
- 点击单体设备显示图表
- 下方黑箱用户区显示 2 个用户卡片
- 点击黑箱用户卡片，右侧面板更新为该用户的曲线

- [ ] **Step 4: 验证 BM4-1 参数辨识页面**

检查项：
- 切换到 BM4-1 Tab
- 时间尺度选择器和运行算法按钮隐藏
- 默认"按资源类型"视图：5 张概览卡片 + 折叠面板
- 切换到"按节点"视图：按 node_7/8/9 分组
- 折叠面板可展开/折叠

- [ ] **Step 5: 验证时间尺度切换**

检查项：
- 在 BM4-2 或 BM4-3 页面切换时间尺度（实时/快速/日内/日前）
- 数据和图表正确更新

- [ ] **Step 6: 停止服务，最终提交**

确认所有功能正常后，如有任何小修复，提交修复。
