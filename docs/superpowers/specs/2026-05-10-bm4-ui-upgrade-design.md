# BM4 前端 UI 改造设计文档

## 背景

算法团队对 BM4 进行了修改增强，主要变化：

1. 异类聚合从馈线级（1 个 feeder）改为节点级（node_7/8/9），使潮流计算更准确
2. 新增黑箱用户能力估计（2 个用户，仅 BM4-2 展示）
3. 新增供电区聚合（无拓扑场景的整体聚合）
4. 统一业务字段中文命名（功率上限/下限、总能量上限/下限）

前端需要适配新的算法输出结构，同时改善页面组织方式。

### 算法代码演变分析

通过 git 历史对比三个版本（843ec2d → 14cbdb7 → baa3815），确认了算法的实际变化：

| 版本 | 提交 | 关键变化 |
|-----|------|---------|
| v1 | 843ec2d | 馈线级异类聚合：把 5 类同类聚合结果合并为 1 个 feeder 结果，全部挂在 bus 9 做潮流 |
| v2 | 14cbdb7 | 节点级异类聚合：新增 `NODE_RESOURCE_TYPES` 映射，按 node_7/8/9 分别聚合各自资源，潮流输入从 1 个节点变为 3 个节点 |
| v3 | baa3815 | 在 v2 基础上新增黑箱用户 + 供电区聚合，拓扑处理不变 |

**"去掉馈线"的原因**：旧代码的"馈线"是一个简化处理——把所有资源不分节点合并后挂在单一 bus 上，物理建模不准确。新代码用"节点"替代"馈线"，按实际电气拓扑将资源分配到对应 bus，是更通用、更正确的处理方式。核心拓扑结构（变电站→节点→设备）未改变。

## 设计讨论与决定

以下记录每个关键设计问题的候选方案和最终选择。

### Q1: 前端页面组织方式

| 方案 | 描述 |
|-----|------|
| A. 分页面 | BM4-1/BM4-2/BM4-3 各自独立页面/Tab，与规格文档一一对应 |
| B. 保持单页面 | 维持当前拓扑树结构，在树中添加新节点（黑箱用户、节点异类、供电区），改动最小 |
| **C. 混合方式 ✓** | **顶部 Tab 切换 BM4-1/BM4-2/BM4-3 三个层级，BM4-3 内部保留拓扑树导航** |

选择理由：兼顾结构清晰和导航效率，BM4-1 参数辨识是纯展示页面不需要拓扑树，BM4-3 的多层级聚合适合树状导航。

### Q2: BM4-1 参数辨识页面在设备量大时如何组织

| 方案 | 描述 |
|-----|------|
| A. 拓扑优先 | 按 节点/台区 → 资源类型 → 设备 的层级组织，复用 BM4-3 拓扑树思路 |
| B. 资源类型优先 + 筛选 | 主维度按资源类型分组，增加节点/台区筛选器过滤设备 |
| **C. 双维度切换 ✓** | **提供两种视图的切换按钮：按资源类型 / 按节点。用户可自由选择浏览方式** |

选择理由：demo 场景设备少时按资源类型直观，生产环境设备多时按节点更实用，双维度都支持最灵活。

### Q3: BM4-2 黑箱用户如何与普通单体设备共存

| 方案 | 描述 |
|-----|------|
| **A. 独立区域 ✓** | **页面分上下两区：上方 5 类单体资源（树导航），下方黑箱用户专区，明确标注估计方法** |
| B. 混合列表 | 黑箱用户作为特殊资源类型混入导航树，用标签标记"黑箱" |
| C. 独立 Tab | BM4-2 内部再加子 Tab："单体资源"和"黑箱用户"完全分开 |

选择理由：黑箱用户数据来源不同（电表历史分位数包络 vs 参数辨识模型），视觉分离能让用户明确区分两类数据的可信度和用途。

### Q4: BM4-3 拓扑树如何调整

经过分析确认：算法的核心拓扑未改变（变电站→节点→设备），只是异类聚合粒度从馈线级细化为节点级，加上新增供电区。因此采用最小改动策略：

| 方案 | 描述 |
|-----|------|
| **A. 最小改动 ✓** | **保持现有树框架，馈线层替换为 3 个节点（node_7/8/9），供电区作为树外独立区域展示** |
| B. 供电区也放树里 | 供电区作为树的另一个根节点，与变电站并列 |

选择理由：供电区是"无拓扑场景"的独立聚合链条，与拓扑树的含义不同，视觉分离更符合业务语义。

### Q5: 后端 API 改造范围

| 方案 | 描述 |
|-----|------|
| A. 扩展现有 API | 保持 `/api/results/{time_scale}` 模式，返回中添加新字段 |
| **B. 拆分为多个 API ✓** | **每个层级独立接口：`/api/bm4-1/params`、`/api/bm4-2/{ts}`、`/api/bm4-3/{ts}`，按需加载** |

选择理由：各 Tab 独立加载数据，减少不必要的数据传输，API 职责更清晰。

### Q6: 前端实现方案

| 方案 | 描述 |
|-----|------|
| **A. 渐进改造 ✓** | **在现有纯 HTML/CSS/JS 架构上迭代，复用现有图表和拓扑树组件** |
| B. 框架重写 | 引入 Vue/React 重写前端，组件化设计 |

选择理由：当前是算法团队 demo，核心价值是快速展示算法输出。纯 JS 架构足够胜任，引入框架会增加构建工具链复杂度和 3-5 倍工作量。

| 决策项 | 选择 |
|-------|------|
| 页面组织 | 混合方式：顶部 Tab 切换 BM4-1/BM4-2/BM4-3，BM4-3 内部保留拓扑树 |
| BM4-1 布局 | 双维度切换：按资源类型 / 按拓扑节点 |
| BM4-2 黑箱用户 | 独立区域：页面分上下两区，下方为黑箱用户专区 |
| BM4-3 拓扑树 | 保持现有树结构，馈线层替换为 3 个节点，供电区作为树外独立区域 |
| 后端 API | 按层级拆分为 3 个独立端点 |
| 实现方式 | 渐进改造现有纯 JS 架构，不引入框架 |
| 中文字段 | 全面统一：pUp→功率上限、pDown→功率下限、eUp→总能量上限、eDown→总能量下限 |

## 1. 后端 API 设计

### 1.1 新增端点

保留现有 `/api/time-scales` 和 `/api/run`。新增 3 个端点，移除旧的 `/api/results/{time_scale}`。

#### `GET /api/bm4-1/params`

数据源：`bm4/ParamIdentificationOutput/identified_core_params.json`

返回结构：

```json
{
  "meta": { "description": "...", "displayLevel": "device" },
  "ES": [{ "resourceType": "ES", "resourceTypeName": "储能", "id": 1, "name": "ES_01", "parameters": [...] }],
  "EV": [...],
  "TCL": [...],
  "PV": [...],
  "RL": [...],
  "nodeResourceMapping": { "node_7": ["TCL"], "node_8": ["EV"], "node_9": ["ES", "PV", "RL"] }
}
```

不依赖时间尺度。`nodeResourceMapping` 来自 `BM4Pipeline.NODE_RESOURCE_TYPES`，供 BM4-1 节点视图使用。

#### `GET /api/bm4-2/{time_scale}`

数据源：
- `BM4Output/{ts}/BM4-2-single_resource_bounds/**/*_bounds.json`
- `BM4Output/{ts}/BM4-2-black_box_user_bounds/*_bounds.json`

返回结构：

```json
{
  "timeScale": { "key": "fast", "name": "快速", ... },
  "single": [
    { "id": "es_01_bounds", "level": "single", "title": "ES_01", "resourceType": "ES", "resourceLabel": "储能", "stats": {...}, "points": [...] }
  ],
  "blackBoxUsers": [
    { "id": "black_box_user_01_bounds", "level": "blackBoxUser", "title": "黑箱用户01", "estimationMethod": "meter_history_quantile_envelope", "stats": {...}, "points": [...] }
  ]
}
```

每项复用现有 `normalize_series()` 处理，黑箱用户使用 `mixResults` 作为 result_key。

#### `GET /api/bm4-3/{time_scale}`

数据源：
- `BM4Output/{ts}/BM4-3-transformer_homogeneous_bounds/*.json`
- `BM4Output/{ts}/BM4-3-node_heterogeneous/node_*_aggregation_result.json`
- `BM4Output/{ts}/BM4-3-supply_area/supply_area_1_aggregation_result.json`
- `BM4Output/{ts}/BM4-3-substation_powerflow/substation_powerflow_result.json`

返回结构：

```json
{
  "timeScale": { ... },
  "transformer": [
    { "id": "es_transformer_bounds", "level": "transformer", "resourceType": "ES", ... }
  ],
  "nodeHeterogeneous": [
    { "id": "node_7_aggregation_result", "level": "nodeHeterogeneous", "title": "node_7", "containedResources": ["TCL"], ... }
  ],
  "supplyArea": { "id": "supply_area_1_aggregation_result", "level": "supplyArea", "title": "供电区1", "containedResources": ["ES","EV","TCL","PV","RL"], ... },
  "substation": { "id": "substation_powerflow_result", "level": "substation", "title": "变电站 1000010095185", ... },
  "nodeResourceMapping": { "node_7": ["TCL"], "node_8": ["EV"], "node_9": ["ES","PV","RL"] }
}
```

`nodeHeterogeneous` 使用 `mixResults` 作为 result_key；`substation` 使用 `aggregationResults`。

### 1.2 后端实现要点

- 在 `web/app.py` 中新增 3 个路由函数
- 复用现有的 `normalize_series()`、`stats_for_bounds()`、`time_axis()` 等工具函数
- 新增 `load_black_box_user_results(scale_dir)` 和 `load_node_heterogeneous_results(scale_dir)` 函数
- BM4-1 的 `identified_core_params.json` 直接 `read_json()` 返回，无需 normalize

## 2. 前端页面设计

### 2.1 顶层 Tab 导航

在 `header.topbar` 中增加一级 Tab：

```
[ BM4-1 参数辨识 ] [ BM4-2 单体能力 ] [ BM4-3 聚合分析 ]
```

实现方式：
- 在 `state` 中新增 `activeTab`（值为 `"bm4-1"` / `"bm4-2"` / `"bm4-3"`），默认 `"bm4-3"`
- `main` 区域根据 `activeTab` 调用不同的渲染函数
- BM4-1 无时间尺度依赖，切换到 BM4-1 时隐藏时间尺度选择器和运行算法按钮
- BM4-2 / BM4-3 共享时间尺度选择器

### 2.2 BM4-1 参数辨识页面

#### 视图切换

顶部切换按钮：`[按资源类型]` / `[按节点]`

#### 资源类型视图

- **概览卡片行**：5 张卡片（ES/EV/TCL/PV/RL），每张显示：
  - 中文资源名称
  - 设备数量
  - 核心参数范围（如"容量 160~200 kWh"）
- **折叠面板**：每类资源一个可折叠面板
  - 面板头：资源类型 + 数量 + 参数范围摘要
  - 展开内容：设备卡片列表，每张卡片显示设备名称 + `parameters` 数组中各项的 `displayValue`

#### 节点视图

- 从 `/api/bm4-1/params` 返回的 `nodeResourceMapping` 获取节点-资源映射
- 折叠面板：每个节点一个（node_7 / node_8 / node_9）
  - 面板头：节点名 + 包含的资源类型标签
  - 展开内容：该节点下所有资源类型的设备卡片

### 2.3 BM4-2 单体能力页面

#### 上区：单体资源

复用现有的左侧树 + 右侧面板布局。

**左侧树结构**（简化，去掉变电站/馈线层级）：

```
▼ ES 储能
  ├ ES_01
  ├ ES_02
  └ ES_03
▼ EV 电动汽车
  ├ EV_01
  ...
▼ TCL 温控负荷
  ...
▼ PV 分布式光伏
  ...
▼ RL 可调负荷
  ...
```

**右侧面板**：复用现有功能
- Canvas 图表：pUp/pDown 曲线 + 填充带
- 指标卡：功率上限峰值 / 功率下限谷值 / 总能量上限 / 总能量下限
- 时序明细表

#### 下区：黑箱用户

- 视觉分隔：水平分隔线 + 标题"黑箱用户能力估计"
- 说明文字："基于电表历史功率曲线的分位数包络估计"
- 2 个用户卡片（`black_box_user_01` / `black_box_user_02`），横向排列
- 点击卡片后在右侧面板展示该用户的 pUp/pDown 曲线和 eUp/eDown 指标（复用同一面板区域）

### 2.4 BM4-3 聚合分析页面

#### 左侧拓扑树

改造现有 `buildTopology()` 函数：

```
▼ 变电站 1000010095185        ← substation
  ▼ node_7 [TCL]              ← nodeHeterogeneous
    └ TCL 同类聚合             ← transformer
  ▼ node_8 [EV]               ← nodeHeterogeneous
    └ EV 同类聚合              ← transformer
  ▼ node_9 [ES,PV,RL]         ← nodeHeterogeneous
    ├ ES 同类聚合              ← transformer
    ├ PV 同类聚合              ← transformer
    └ RL 同类聚合              ← transformer
────────────────────
▶ 供电区1 [ES,EV,TCL,PV,RL]   ← supplyArea
  说明: 无拓扑场景下的聚合
```

实现要点：
- 变电站为根节点，其数据来自 `substation_powerflow_result.json`
- 节点层（node_7/8/9）数据来自 `node_*_aggregation_result.json`
- 同类聚合作为节点的子项，根据 `nodeResourceMapping` 将 `transformer` 数据分配到对应节点下
- 供电区用 CSS 分隔线与拓扑树隔开，标注"无拓扑场景"
- 供电区数据来自 `supply_area_1_aggregation_result.json`

#### 右侧面板

与现有完全一致：Canvas 图表 + 指标卡 + 下级构成 + 时序明细表。点击树中任意节点，右侧展示对应数据。

### 2.5 统一中文字段命名

全局替换，涉及以下位置：

| 位置 | 替换内容 |
|-----|---------|
| `renderEnergy()` | `eUp / kWh` → `总能量上限 / kWh`，`eDown / kWh` → `总能量下限 / kWh` |
| `renderEnergy()` | `pUp 峰值 / kW` → `功率上限峰值 / kW`，`pDown 谷值 / kW` → `功率下限谷值 / kW` |
| `objectKpiItems()` | `pUp 峰值` → `功率上限峰值`，`pDown 谷值` → `功率下限谷值` |
| 图表图例 | `pUp` → `功率上限`，`pDown` → `功率下限` |
| 时序明细表头 | `pDown/kW` → `功率下限/kW`，`pUp/kW` → `功率上限/kW` |
| `nodeMetaText()` | `pUp ${value} kW` → `功率上限 ${value} kW` |

### 2.6 浮点精度处理

算法输出中存在极小浮点误差（如 `329.99999578637363`、`1e-13`），前端展示时：
- 功率值保留 2 位小数
- 能量值保留 3 位小数
- 绝对值小于 `1e-6` 的数值显示为 `0`

## 3. 文件改动清单

| 文件 | 改动类型 | 说明 |
|-----|---------|------|
| `web/app.py` | 修改 | 新增 3 个 API 端点，新增数据加载函数 |
| `web/static/index.html` | 修改 | 新增顶层 Tab HTML 结构，BM4-1 页面容器 |
| `web/static/app.js` | 修改 | 新增 Tab 切换、BM4-1 渲染、BM4-2 黑箱用户渲染、BM4-3 拓扑树重构 |
| `web/static/styles.css` | 修改 | 新增顶层 Tab 样式、BM4-1 卡片/面板样式、黑箱用户区域样式、供电区分隔样式 |

## 4. 数据依赖关系

```
identified_core_params.json ─────────────► /api/bm4-1/params ──► BM4-1 页面

BM4-2-single_resource_bounds/**/*.json ──┐
BM4-2-black_box_user_bounds/*.json ──────┤► /api/bm4-2/{ts} ──► BM4-2 页面

BM4-3-transformer_homogeneous_bounds/ ───┐
BM4-3-node_heterogeneous/ ──────────────┤
BM4-3-supply_area/ ─────────────────────┤► /api/bm4-3/{ts} ──► BM4-3 页面
BM4-3-substation_powerflow/ ────────────┘
```
