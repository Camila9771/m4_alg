# BM4 算法工程化重构建议

## 1. 文档目的

本文从高级软件工程和工程化交付角度，给 BM4 算法团队提出一套重构建议。

核心目标不是重写现有数学算法，而是解决当前算法工程形态与真实业务运行环境之间的差距：

```text
保留现有批处理 pipeline；
把核心算法能力独立成稳定算法库；
让批处理流程和业务工程服务共同调用同一套核心算法；
逐步支持有状态、可缓存、可增量、可按需调用的工程运行模式。
```

本文建议作为算法团队后续改造的参考，不要求一次性全部完成。

## 2. 当前工程形态判断

当前 BM4 更接近一个端到端演示型批处理流程：

```text
生成 mock 历史数据
  -> 参数辨识
  -> 生成算法输入配置
  -> 同类聚合（含单体能力计算，单体是 N=1 的特例）
  -> 台区异类聚合
  -> 馈线异类聚合
  -> 变电站潮流约束聚合
  -> 输出 JSON 文件
```

这种模式适合：

- 算法演示。
- 离线验证。
- 样例数据生成。
- 端到端联调。
- 回归测试。

但真实工程环境中，系统通常不会每次查询或每次数据更新都完整跑一遍全流程。

原因包括：

- 设备数量可能很大。
- 采集频率可能达到秒级。
- 参数辨识不需要高频重做。
- 站、线、台区、资源层级需要按需计算。
- 不同时间尺度和不同预测场景会并存。
- UI 查询结果时不应触发全量重算。

因此，需要从"完整管道批处理"逐步演进到"核心算法库 + 编排服务 + 批处理入口"的结构。

## 3. 建议的总体架构

推荐目标结构：

```mermaid
flowchart TD
    A[工程业务数据<br/>采集/档案/拓扑/预测/计划] --> B[数据适配层]
    B --> C[状态/参数/场景/结果缓存]
    C --> D[算法编排服务]
    D --> E[核心算法库]
    F[批处理 Pipeline] --> D
    G[业务 API/UI/调度系统] --> D
    E --> H[标准化算法结果]
    H --> C
```

更具体地说：

```text
核心算法库
  ↑
  ├─ 批处理 pipeline 调用
  └─ 业务工程服务按需调用
```

这样可以同时满足两类需求：

1. 算法团队保留一键跑通全流程的能力。
2. 工程系统可以按资源、台区、馈线、变电站、时间尺度、场景按需调用算法。

## 4. 分层职责建议

### 4.1 核心算法层

核心算法层只负责数学计算和可行域构造，不负责业务系统状态、目录结构、UI 展示、任务调度。

建议能力：

| 能力 | 说明 |
| --- | --- |
| 参数辨识 | 输入历史数据和设备先验，输出资源模型参数 |
| 同类聚合（含单体） | 输入同类型资源原始参数列表，经 MIA 聚合输出 F/H 约束矩阵；单体能力是 N=1 的特例，使用相同代码路径 |
| 异类聚合 | 输入多类型资源的 F/H 结果，构建联合优化问题，输出混合资源 pUp/pDown 功率边界 |
| 潮流约束聚合 | 输入网络拓扑和节点资源能力，通过 SOCP 松弛求解网络安全约束下的能力 |

注意：当前代码中**不存在独立的"单体能力计算"步骤**。`BM4Pipeline.py` 中的单体能力计算实际上是通过 `_single_device_config()` 把单个设备包成一个 N=1 的分组配置，然后调用与同类聚合完全相同的 `run_homogeneous_aggregation()` 函数，再经过 `run_heterogeneous_aggregation()` 转换为功率边界。核心接口设计必须反映这一事实。

核心算法接口应尽量满足：

```text
dict in / dict out
纯计算优先
可选文件落盘
不依赖固定全局目录
不依赖固定文件名
```

### 4.2 数据适配层

数据适配层负责把工程系统数据转换为算法输入。

输入来源包括：

- 设备档案。
- 设备铭牌。
- 合同能力。
- 实时遥测。
- 历史运行数据。
- 资源拓扑归属。
- 负荷预测。
- 光伏预测。
- 温度预测。
- EV 到离站计划。
- 配网拓扑和运行方式。

适配层输出给算法核心的统一结构，例如：

```text
ResourceParams
ResourceState
TimeContext
ScenarioContext
NetworkContext
AggregationScope
```

### 4.3 编排服务层

编排服务层负责决定"何时调用哪个算法能力"。

典型调用包括：

```text
identify(resource_id)
aggregate_homogeneous(transformer_id, resource_type, time_scale, scenario_id)
aggregate_single(resource_id, time_scale, scenario_id)            ← 同类聚合 N=1 的快捷方式
aggregate_transformer(transformer_id, time_scale, scenario_id)
aggregate_feeder(feeder_id, time_scale, scenario_id)
aggregate_substation(substation_id, time_scale, scenario_id)
query_result(scope_id, level, time_scale, scenario_id)
```

其中 `aggregate_single` 在编排层是 `aggregate_homogeneous` 的便捷封装（内部把单设备包成 N=1 的分组），而非独立的算法调用。

编排层应支持：

- 全量运行。
- 按需运行。
- 增量运行（详见第 16 节边界条件）。
- 事件触发运行。
- 读取缓存结果。
- 判断结果是否过期。
- 重算受影响的上游层级。
- 多场景并行计算（详见第 15 节）。

### 4.4 批处理入口层

现有 `BM4Pipeline.py` 可以保留，但建议逐步改成调用核心算法库和编排服务，而不是自己承载所有流程逻辑。

推荐定位：

```text
BM4Pipeline.py = 演示/离线/回归测试入口
```

它仍可以：

- 生成 mock 数据。
- 跑完整流程。
- 输出完整目录。
- 生成示例结果。

但其内部应调用与工程服务相同的核心算法接口，避免形成两套逻辑。

## 5. 为什么不建议直接废弃批处理

批处理方式仍然有价值：

1. **算法验证方便**
   算法团队可以快速跑完整链路，验证结果是否合理。

2. **回归测试方便**
   每次修改核心算法后，可以用固定 mock 数据比较输出差异。

3. **演示交付方便**
   面向评审或电科院演示时，一键生成完整结果更直接。

4. **工程过渡风险低**
   可以先把核心函数抽出来，再让批处理调用这些函数，不需要一步到位重构成复杂服务。

5. **计划态批量计算的天然载体**
   日前计划编制需要一次性算出未来 24 个时段所有设备在多个场景下的可调能力，全量批处理恰好适合这个场景（详见第 15.4 节）。

因此推荐策略不是"批处理改服务"，而是：

```text
批处理保留；
核心算法下沉；
服务编排新增；
两者共用同一套核心算法。
```

## 6. 核心算法机制说明

在设计接口之前，必须理解 BM4 的核心聚合机制。本节是后续接口设计和增量计算分析的基础。

### 6.1 资源分类

BM4 中资源分为两大类，约束结构不同：

| 分类 | 资源类型 | 基类 | 变量维度 | 功率符号 |
| --- | --- | --- | --- | --- |
| 虚拟电池类 | ES（储能）、EV（电动汽车）、TCL（温控负荷） | VirtualBattery | 2dim（充放电分离） | +1（负荷侧） |
| 虚拟发电机类 | PV（光伏）、MT（微型燃机） | VirtualGenerator | dim（单功率） | -1（电源侧） |
| 虚拟发电机类 | TL（传统负荷）、RL（响应负荷） | VirtualGenerator | dim（单功率） | +1（负荷侧） |

功率符号的含义：异类聚合时，`P_total = Σ sign_i × P_i`。PV 和 MT 的 sign=-1 表示发电注入，其余 sign=+1 表示从电网消耗。此符号约定在核心 schema 和对外接口中必须显式体现。

### 6.2 MIA 聚合机制

所有资源类型的同类聚合都使用 MIA（Minkowski Inner Approximation）算法，流程如下：

```text
输入：N 个同类设备的原始参数
  ↓
步骤 1：实例化 N 个 VirtualBattery/VirtualGenerator 对象，每个对象内部构造自身的 F_i, H_i 约束矩阵
  ↓
步骤 2：计算组平均基线 F0 = Σ F_i / N,  H0 = Σ H_i / N
  ↓
步骤 3：对每个设备 i，求解 MIA 优化问题得到 β_i（缩放因子）和 t_i（平移向量）
         MIA 求解目标：找到最小的 s，使得 G·F0 = F_i 且 G·H0 ≤ s·H_i + F0·r
         其中 β_i = 1/s,  t_i = -r/s
  ↓
步骤 4：聚合 F = F0,  H = Σβ_i × H0 + F0 × Σt_i
```

**关键特性**：

- 步骤 3 中每个设备的 β_i 和 t_i 依赖于步骤 2 的组平均 F0/H0。因此**增删任何一个设备都会改变 F0/H0，从而使所有设备的 β/t 全部失效**。这意味着同类聚合不支持单设备级别的增量更新——所有资源类型都需要整组重算。
- MIA 产生的是可行域的**内近似**（inner approximation），不是精确的 Minkowski 和。聚合后的可行域是安全的（真实可行域包含近似可行域），但在某些方向上可能偏保守。
- 单体能力计算是 N=1 的特例：F0 = F_1/1 = F_1，β_1 = 1，t_1 = 0，即不做聚合变换。

**MIA 偏移项参数**：步骤 3 中的约束 `G·H0 ≤ s·H_i + F0·r` 包含偏移项 `F0·r`（对应 t_i = -r/s）。此偏移项是否启用取决于资源类型：

- ES 使用 `t=1`（启用偏移）：不同储能的初始 SOC 不同，需要仿射平移来对齐可行域。
- TCL、PV、TL、MT 使用 `t=0`（纯缩放，不含偏移）：初始状态差异主要通过 H 矩阵本身体现。
- EV 使用 `lowDim=True` 模式：在裁剪后的降维空间中求解 MIA。

此参数选择对工程化接口透明（封装在核心算法实现内部），但算法团队在调整 MIA 行为时需要了解。

### 6.3 EV 资源的特殊处理

EV 与其他 VirtualBattery 类资源的区别在于存在到站/离站时间窗口约束：

- EV 在未到站或已离站的时段，充放电功率为零。
- 对应的 F/H 矩阵行列需要裁剪（`deleteColumns`）。
- 同一台区内不同 EV 的到离站时间不同，按到离站组合分组后产生 `deleteColumnsGroups`，每组有独立的裁剪后约束矩阵。

因此 EV 的同类聚合输出结构与其他资源不同：

```text
非 EV 资源：输出聚合后的 F, H
EV 资源：输出 F0, H0（未聚合的基线）+ SumBeta, SumT（变换矩阵）+ deleteColumnsGroups
```

异类聚合（`HeterogeneousAgg`）在构建优化问题时，对 EV 的约束分两步：先用 `F0·U0 ≤ H0` 约束基础变量，再用 `U = SumBeta·U0 + SumT` 做变换，最后逐组添加 `deleteColumnsGroups` 中的裁剪约束。

### 6.4 异类聚合机制

异类聚合使用 cvxpy 构建联合优化问题：

```text
maximize/minimize  e = Σ P_total × ΔT
subject to:
  对每种资源类型 i:
    F_i · U_i ≤ H_i          （同类聚合输出的约束）
  P_total = Σ sign_i × PM_i · U_i    （功率符号叠加）
```

其中：
- 2dim 资源（ES/TCL/EV）：`PM = [I, -I]`，`P = pCharge - pDischarge`
- dim 资源（PV/TL/MT）：`P = p`

求解两次（一次 maximize，一次 minimize）得到 eUp/eDown 能量边界，以及各时段的 pUp/pDown 功率分量。

**关于 pUp/pDown 的含义**：代码中只求解两次优化（最大化总能量和最小化总能量），pUp[t] 和 pDown[t] 是这两次求解中各时段功率变量的取值，**不是**各时段独立最大化/最小化的结果。两者在可行域凸且单调时一致，但在有 LCDL 形状约束或 EV 时间窗约束等情况下可能存在差异。如果业务需要各时段独立的功率上下界，需要求解 2×dim 次优化，计算代价显著增大。

**所有资源类型的约束在同一个优化问题中耦合**，因此无法局部替换某种资源的 F/H 后复用上次的解，必须重建并重新求解整个优化问题。

### 6.5 LCDL 形状约束

异类聚合可选地施加 LCDL（Load Curve Demand Line）形状约束：

```text
||A · P|| ≤ ε × e
```

其中 A 是由 LCDL 权重向量构造的偏差矩阵（`A = I - lcdl · 1^T`），ε 是允许偏差系数（默认 0.0065）。

物理含义：限制实际功率曲线偏离目标曲线（默认为平均功率）的程度。ε 越小，功率曲线越平滑但可调范围越窄。此约束通过二阶锥（SOC）实现，直接影响可调能力的计算结果。

在电力调度业务中，LCDL 约束影响调节策略的平滑性，应在对外接口中暴露 ε 参数和自定义 LCDL 权重的能力。

### 6.6 潮流约束聚合机制

潮流约束聚合使用 SOCP（Second-Order Cone Programming）松弛：

```text
对每条线路 b（从节点 f 到节点 t）:
  V_t² = V_f² - 2(r·P_b + x·Q_b) + (r²+x²)·I_b²     （电压降落方程）
  P_b² + Q_b² ≤ V_f² · I_b²                             （SOCP 松弛约束）
  I_b² ≤ I_max²                                          （线路电流限制）

对每个节点 j:
  V_min² ≤ V_j² ≤ V_max²                                （节点电压约束，默认 0.9-1.1 pu）
  P_j = P_load_j + P_res_j                              （节点功率平衡）
```

SOCP 松弛将非凸的潮流方程转化为凸优化问题。潮流约束通过网络拓扑把所有节点关联在一起，一个节点的资源能力变化会通过线路约束传递到其他节点。

## 7. 建议的核心接口

以下接口设计基于第 6 节的算法机制，确保与代码实际工作方式一致。

### 7.1 参数辨识

```python
def identify_resource(
    resource_type: str,
    history: dict,
    profile: dict | None = None,
    options: dict | None = None,
) -> dict:
    ...
```

输出应区分：

```text
长期参数：capacity、efficiency、thermal params、contract bounds
当前状态：soc、temperature、online、lastPower
质量指标：fitError、sampleCount、lastIdentifiedAt
```

### 7.2 同类聚合（含单体能力计算）

```python
def aggregate_homogeneous(
    resource_type: str,
    device_params_list: list[dict],
    global_context: dict,
    options: dict | None = None,
) -> dict:
    ...
```

**输入说明**：

- `device_params_list` 是**原始设备参数列表**，不是预计算的结果。聚合函数内部完成模型实例化、F0/H0 平均、MIA β/t 计算和 F/H 聚合的完整流程。
- 当 `len(device_params_list) == 1` 时退化为单体能力计算（N=1 特例，β=1，t=0）。
- 不提供独立的"单体能力计算"函数，因为算法代码路径完全相同。编排层可提供 `aggregate_single()` 便捷方法封装 N=1 调用。

**输出**：

非 EV 资源：

```python
{
    "resource_type": str,
    "location": str,
    "global": {"dim": int, "deltaT": float, "tNow": str},
    "FHResults": {
        "F": list[list[float]],     # 约束矩阵
        "H": list[list[float]],     # 约束右端
    },
}
```

EV 资源：

```python
{
    "resource_type": "EV",
    "location": str,
    "global": {"dim": int, "deltaT": float, "tNow": str},
    "EVResults": {
        "F0": list[list[float]],
        "H0": list[list[float]],
        "SumBeta": list[list[float]],
        "SumT": list[list[float]],
        "EVNum": int,
        "deleteColumnsGroups": [
            {
                "deleteColumns": list[int],
                "F0_filtered": list[list[float]],
                "H0_filtered": list[list[float]],
            }
        ],
    },
}
```

### 7.3 台区/馈线异类聚合

```python
def aggregate_heterogeneous(
    scope: dict,
    homogeneous_results: list[dict],
    global_context: dict,
    options: dict | None = None,
) -> dict:
    ...
```

**输入说明**：

- `homogeneous_results` 是同类聚合的输出列表（含 FHResults 或 EVResults）。
- `options` 可包含 `soc_constraint`（LCDL 形状约束配置）和 `solver`（求解器选择）。

**输出**：

```python
{
    "resource_type": "mix",
    "location": str,
    "global": {"dim": int, "deltaT": float, "tNow": str},
    "mixResults": {
        "pUp": list[float],       # 总能量最大化解中各时段功率（非逐时段独立最优，见 6.4 节说明）
        "pDown": list[float],     # 总能量最小化解中各时段功率
        "eUp": float,             # 总上调能量上界
        "eDown": float,           # 总下调能量下界
        "containedResources": list[str],
    },
    "soc_constraint": {
        "enabled": bool,
        "epsilon": float,
        "lcdl_type": str | None,
    },
}
```

### 7.4 变电站潮流约束聚合

```python
def aggregate_powerflow(
    scope: dict,
    network_context: dict,
    node_resource_results: dict,
    global_context: dict,
    options: dict | None = None,
) -> dict:
    ...
```

**输入说明**：

- `network_context` 包含配网拓扑（LineData、NodeData）和基准参数（Ub、Sb）。
- `node_resource_results` 按节点 ID 索引。每个节点的结果可以是以下任意一种格式，PFAgg 通过 `resource_type` 字段自动判断：
  - `resource_type == "mix"`：异类聚合结果（pUp/pDown），PFAgg 直接使用功率边界约束。
  - `resource_type == "EV"`：EV 同类聚合结果（F0/H0/SumBeta/SumT），PFAgg 在 SOCP 中构建 EV 专用约束。
  - 其他 2dim 类型（ES/TCL）：同类聚合结果（F/H），PFAgg 在 SOCP 中构建充放电约束。
  - dim 类型（PV/TL/MT/RL）：同类聚合结果（F/H），PFAgg 在 SOCP 中构建单功率约束。

  这意味着同一个变电站的不同节点可以传入不同层级的聚合结果——例如只有单类型资源的节点可以跳过异类聚合，直接将同类聚合的 F/H 传给潮流约束。

**输出**：

```python
{
    "resource_type": "mix",
    "location": str,
    "global": {"dim": int, "deltaT": float, "tNow": str},
    "aggregationResults": {
        "pUp": list[float],
        "pDown": list[float],
        "eUp": float,
        "eDown": float,
    },
    "baseline": {
        "p_load": list[float],
    },
    "networkContext": {
        "pwscId": str,
        "Ub": float,
        "Sb": float,
        "nodeCount": int,
        "lineCount": int,
    },
}
```

## 8. 核心数据结构定义

### 8.1 资源模型参数

各资源类型的参数差异较大，按资源类型分别定义：

```python
# 储能参数
ESParams = {
    "capacity": float,             # 额定容量 (kWh)
    "pChargeUpBound": float,       # 最大充电功率 (kW)
    "pDischargeUpBound": float,    # 最大放电功率 (kW)
    "yitaCharge": float,           # 充电效率 (0-1)
    "yitaDischarge": float,        # 放电效率 (0-1)
    "xUp": float,                  # SOC 上限 (0-1)
    "xDown": float,                # SOC 下限 (0-1)
    "a": float,                    # 自放电系数 (0-1, 每步)
    "x0": float,                   # 初始 SOC (0-1)
    "p0": float,                   # 初始功率 (kW)
}

# EV 参数
EVParams = {
    "batteryCapacity": float,      # 电池容量 (kWh)
    "pChargeUpBound": float,       # 最大充电功率 (kW)
    "pDischargeUpBound": float,    # 最大放电功率 (kW)
    "xUp": float,                  # SOC 上限 (0-1)
    "xDown": float,                # SOC 下限 (0-1)
    "xExp": float,                 # 离站期望 SOC (0-1)
    "tArrive": str,                # 到站时间 (ISO 格式)
    "tLeave": str,                 # 离站时间 (ISO 格式)
    "yitaCharge": float,
    "yitaDischarge": float,
    "a": float,
    "x0": float,
}

# TCL 参数（二阶等效热参数模型）
TCLParams = {
    "Ca": float,                   # 空气热容 (kJ/°C)
    "Cm": float,                   # 墙体热容 (kJ/°C)
    "Ra": float,                   # 空气热阻 (°C/kW)
    "Rm": float,                   # 墙体热阻 (°C/kW)
    "yita": float,                 # 加热效率
    "pUp": float | list[float],   # 功率上限 (kW)
    "pDown": float | list[float], # 功率下限 (kW)
    "xUp": float,                  # 温度上限 (°C)
    "xDown": float,                # 温度下限 (°C)
    "EnvTemp": list[float],        # 环境温度序列 (°C)
    "Ta0": float,                  # 初始室温 (°C)
    "Tm0": float,                  # 初始墙温 (°C)
}

# PV 参数
PVParams = {
    "pUp": list[float],           # 各时段可用出力上界（预测值, kW）
    "pDown": list[float],         # 各时段出力下界（通常为 0）
    "rampRate": float,            # 爬坡率 (0-1, 占功率范围比例)
    "p0": float,                  # 初始出力 (kW)
}
```

### 8.2 资源状态结构

按资源类型使用不同的状态子结构：

```python
ResourceState = {
    "resourceId": str,
    "resourceType": str,
    "timestamp": str,              # ISO 格式
    "online": bool,
    # 以下按 resourceType 选填
    "battery": {                   # ES/EV 适用
        "soc": float,             # 当前 SOC (0-1)
        "currentPower": float,    # 当前功率 (kW)
    } | None,
    "ev": {                        # EV 专用
        "connected": bool,        # 是否在站
    } | None,
    "thermal": {                   # TCL 适用
        "Ta": float,              # 当前室温 (°C)
        "Tm": float,              # 当前墙温 (°C)
    } | None,
    "generator": {                 # PV/MT 适用
        "currentOutput": float,   # 当前出力 (kW)
    } | None,
}
```

### 8.3 全局上下文

```python
GlobalContext = {
    "dim": int,                    # 时间步数
    "deltaT": float,               # 步长（小时）
    "tNow": str,                   # 计算起始时刻 ISO 格式
    "tNowHour": float,            # 起始时刻小时数（用于 EV 到离站计算）
}
```

### 8.4 结果元数据

建议每个结果都带：

```json
{
  "scopeLevel": "transformer",
  "scopeId": "transformer_1",
  "parentScopeId": "feeder_1",
  "timeScale": "fast",
  "scenarioId": "forecast_20260429_1000",
  "parameterVersion": "param_v12",
  "stateVersion": "state_v394",
  "generatedAt": "2026-04-29T10:00:00",
  "resultType": "capacity_bounds"
}
```

### 8.5 异类聚合资源配置表

异类聚合需要知道每种资源的变量维度和功率符号。此配置必须在 schema 中显式定义，不应硬编码在聚合代码中：

```python
RESOURCE_CONFIG = {
    "TCL": {"variable_type": "2dim", "sign": +1},
    "ES":  {"variable_type": "2dim", "sign": +1},
    "EV":  {"variable_type": "2dim", "sign": +1, "has_delete_columns": True},
    "TL":  {"variable_type": "dim",  "sign": +1},
    "PV":  {"variable_type": "dim",  "sign": -1},   # 发电注入为负
    "MT":  {"variable_type": "dim",  "sign": -1},   # 发电注入为负
    "RL":  {"variable_type": "dim",  "sign": +1},
}
```

## 9. 状态、参数、场景和结果的分离

工程化后必须明确区分四类数据。

### 9.1 参数

参数是低频辨识或事件触发更新的资源模型数据。

示例：

- 储能容量、效率、SOC 边界。
- TCL 热参数（Ca、Cm、Ra、Rm）。
- PV 装机可用容量。
- RL 合同容量和响应能力。

### 9.2 状态

状态是高频刷新的当前运行信息。

示例：

- 当前 SOC。
- 当前室温/墙温。
- 当前功率。
- 在线/离线状态。
- EV 是否在站。
- 告警和限功率状态。

### 9.3 场景

场景是未来能力计算输入。

示例：

- PV 出力预测。
- 外温预测。
- 节点负荷预测。
- EV 到离站计划。
- 网络运行方式。

### 9.4 结果

结果是某个层级、某个时间尺度、某个场景、某个版本下的能力输出（结构见第 7 节各接口的输出定义）。

## 10. 刷新频率建议

工程中需要避免"高频采集等于高频全量聚合"的误区。

推荐策略：

| 数据/能力 | 推荐刷新方式 |
| --- | --- |
| 实时采集状态 | 秒级或 10 秒级 |
| 单体状态估计 | 高频，随采集刷新 |
| 参数辨识 | 低频周期 + 事件触发 |
| 同类聚合（含单体能力） | 按状态变化或资源变动触发，整组重算 |
| 台区异类聚合 | 中频或所含资源聚合结果变化触发 |
| 馈线聚合 | 中频或台区结果变化触发 |
| 变电站潮流约束聚合 | 降频、按需或关键事件触发 |
| 日内/日前能力 | 随预测数据和计划更新 |

建议口径：

```text
高频采集用于刷新状态；
能力计算根据状态变化、预测更新和业务请求按需触发；
复杂潮流约束聚合不建议秒级全量重算。
```

## 11. 并发和文件副作用问题

当前批处理流程较多依赖固定输入输出目录。

在工程化服务中，这会带来问题：

- 多个请求同时运行会写同一目录。
- 不同时间尺度结果可能互相覆盖。
- UI 查询时可能读到半写入结果。
- 任务失败后可能留下脏数据。

建议：

1. 核心算法优先使用内存结构输入输出。
2. 文件落盘放在 pipeline 或 repository 层。
3. 输出目录按任务隔离：

```text
BM4Output/
  task_<taskId>/
    <timeScale>/
      ...
```

或按业务对象隔离：

```text
BM4Output/
  substation_<id>/
    feeder_<id>/
      transformer_<id>/
```

4. 结果写入采用临时文件 + 原子替换。
5. 结果带版本号和生成时间。

## 12. 与现有代码的兼容改造路径

### 阶段一：统一 dict 输入输出

目标：

- 不改数学算法。
- 为所有核心算法模块提供 dict in/dict out 接口。

工作内容：

- **异类聚合和潮流约束聚合**：`BM4JsonAdapter.py` 已有 dict 接口（`run_heterogeneous_aggregation_data` 和 `run_powerflow_aggregation_data`），需验证和稳定。
- **同类聚合**：当前仅支持文件路径输入（`run_homogeneous_aggregation_data(inputFilePath)`），**需要新增 dict 输入接口**。这是阶段一最主要的开发工作。
- 包装 `identify_all`。
- 统一输出结构，补充元数据字段。

注意：同类聚合的 dict 接口开发不是简单的参数替换。当前代码中 `load_config()` 内部有路径拼接和目录依赖，需要将 I/O 逻辑从计算逻辑中剥离。建议将阶段一进一步拆为：

```text
阶段 1a：同类聚合支持 dict 输入（核心 I/O 改造）
阶段 1b：统一所有模块的输出结构和元数据
```

### 阶段二：批处理改为调用核心接口

目标：

- 保留现有 `BM4Pipeline.py` 行为。
- 内部逐步改为调用新核心接口。

验收标准：

- 批处理输出目录和 UI 仍然可用。
- 旧命令仍能运行。
- 核心计算逻辑只保留一份。

### 阶段三：支持业务按需调用

目标：

- 提供服务层接口。
- 支持按资源、台区、馈线、站调用。

验收标准：

- 不需要跑完整 pipeline 也能计算某个对象能力。
- UI 查询优先读取缓存。
- 业务侧可以指定时间尺度和场景。

### 阶段四：拓扑分组和增量计算

目标：

- 支持真实多站、多线、多台区。
- 支持资源拓扑归属。
- 支持局部重算。

验收标准：

- `resource -> transformer -> feeder -> substation` 映射明确。
- 每个层级都有独立结果。
- 资源变化只重算受影响的台区/馈线/站。

### 各阶段的团队分工建议

| 阶段 | 算法团队 | 工程团队 |
| --- | --- | --- |
| 阶段一 | 配合剥离 I/O 逻辑，审核 dict 接口的输入输出正确性 | 主导开发 dict 接口，处理路径依赖 |
| 阶段二 | 验证重构后的批处理输出与原输出一致 | 主导 Pipeline 改造 |
| 阶段三 | 定义各场景的调用参数和预期结果 | 主导编排服务和 API 开发 |
| 阶段四 | 定义拓扑映射规则和增量重算的业务触发条件 | 主导缓存、失效和增量编排实现 |

## 13. 对算法团队的最小改造建议

为了减少对算法团队的影响，建议优先做以下最小改造：

1. **支持 dict 输入输出**
   文件路径接口可以保留，但同类聚合的核心函数（`getTCLFH`、`getESFH` 等）应支持从 dict 接收设备参数列表，不强依赖 `load_config(filepath)`。

2. **输出补充元数据**
   每个结果带对象层级、对象 ID、时间尺度、场景 ID、参数版本。

3. **移除核心算法中的固定目录依赖**
   固定目录留给批处理入口，不留在核心算法中。

4. **保持现有批处理兼容**
   原有演示和验证流程继续可用。

这能在不大改核心算法的前提下，显著提升工程可集成性。

## 14. 推荐对外沟通口径

建议与算法团队沟通时使用如下表述：

```text
现有 BM4 批处理流程建议保留，用于演示、离线验证和回归测试。
同时建议将参数辨识、同类聚合、异类聚合、潮流约束聚合抽象为独立核心算法接口。
批处理 pipeline 和工程服务共同调用这些接口，避免形成两套算法逻辑。

注意：单体能力计算是同类聚合 N=1 的特例，不需要独立接口，
由编排层提供便捷方法封装即可。

工程化改造重点不在于重写数学算法，而在于：
1. 为同类聚合新增 dict 输入接口（异类和潮流已有）；
2. 统一输出 schema，补充元数据；
3. 剥离文件 I/O 到 pipeline 层；
4. 支持按资源、台区、馈线、变电站按需调用；
5. 后续支持缓存、增量和多场景并行。
```

## 15. 多场景并行计算

### 15.1 场景并行的业务需求

实际电力调度中，单一场景的能力计算往往不够。典型需求包括：

- **日前计划**：需要同时计算基准场景、高温场景、光伏低出力场景、极端负荷场景等，供调度员对比决策。
- **风险评估**：需要计算多个概率场景下的可调能力分布，为备用容量决策提供支撑。
- **实时校正**：当预测偏差较大时，需要快速切换到修正场景重新计算。

### 15.2 编排层的场景并行支持

建议编排服务层显式支持多场景并行计算：

```text
calculate_multi_scenario(
    scope_id,
    level,
    time_scale,
    scenario_ids: list[str],
    parallel: bool = True,
)
```

场景之间的计算是独立的（同一设备在不同场景下使用不同的预测输入，但参数和拓扑相同），天然适合并行。代码验证确认：每个时间尺度的计算独立运行，`tNow` 是上下文变量而非跨场景共享的状态。

### 15.3 场景结果对比

建议结果结构支持按场景 ID 索引，便于业务侧对比：

```json
{
  "scopeId": "feeder_1",
  "timeScale": "dayahead",
  "scenarios": {
    "baseline": {"pUp": [...], "pDown": [...], "eUp": 100, "eDown": -80},
    "high_temp": {"pUp": [...], "pDown": [...], "eUp": 85, "eDown": -60},
    "low_pv": {"pUp": [...], "pDown": [...], "eUp": 70, "eDown": -90}
  }
}
```

### 15.4 运行态与计划态的区别

需要区分两种计算模式：

| 模式 | 触发方式 | 场景数量 | 计算范围 | 时效要求 |
| --- | --- | --- | --- | --- |
| 运行态按需计算 | 状态变化/事件触发 | 单场景或少量场景 | 局部（受影响资源） | 秒级到分钟级 |
| 计划态批量计算 | 定时触发/人工触发 | 多场景并行 | 全量（全站全线） | 分钟级到小时级 |

计划态下的全量批处理是合理的——日前计划编制需要一次性算出未来 24 个时段所有设备在多个场景下的可调能力。现有 `BM4Pipeline.py` 的批处理模式恰好适合这个场景，不应废弃。

## 16. 增量计算建议

### 16.1 影响链

真实工程环境下，设备很多时，全量重算代价较高。建议建立影响链：

```text
设备状态/参数变化
  -> 单体能力失效
  -> 所属台区同类聚合失效
  -> 所属台区异类聚合失效
  -> 所属馈线聚合失效
  -> 所属变电站聚合可能失效
```

### 16.2 各环节的增量可行性

基于第 6 节的算法机制分析，各环节的增量能力如下：

| 环节 | 是否可局部替换 | 原因 |
| --- | --- | --- |
| 同类聚合（所有资源类型） | **否，必须整组重算** | MIA 的 β/t 计算依赖组平均 F0/H0。增删任何一个设备会改变 F0/H0，导致所有设备的 β/t 失效。VirtualGenerator（PV/TL/MT）同样如此，不存在"按设备独立叠加"的捷径 |
| EV 同类聚合 | **否，必须整组重算** | 除了 MIA 依赖外，`deleteColumnsGroups` 按到离站时间分组，增删一辆 EV 可能改变分组结构 |
| 异类聚合 | **否，必须重新求解** | cvxpy 联合优化问题中所有资源类型的约束耦合，任一资源的 F/H 变化都需要重建并重新求解整个优化问题 |
| 潮流约束聚合 | **否，全局耦合** | SOCP 潮流约束通过网络拓扑把所有节点关联在一起，一个节点的变化通过电压/线路约束传递到其他节点 |

### 16.3 实际可行的增量策略

虽然每个环节内部都不支持局部替换，但增量计算的核心收益在于**缩小重算范围**：

```text
设备状态变化
  -> 重算该设备所属台区的同类聚合     ← 整组重算，但范围缩小到单台区单类型
  -> 重建该台区的异类聚合优化问题     ← 必须重新求解，但范围缩小到单台区
  -> 标记所属馈线聚合结果过期         ← 不立即重算，等查询或定时触发
  -> 标记所属变电站潮流结果过期       ← 不立即重算，等查询或关键事件触发
```

核心收益不在于"局部替换矩阵"，而在于：只重算受影响的台区，而非全站全线所有台区。

### 16.4 增量编排建议

建议在编排服务层实现以下机制：

1. **脏标记传播**：设备变化时，沿拓扑链向上标记结果为过期。
2. **惰性重算**：过期结果不立即重算，等查询或定时触发时才重算。
3. **批量合并**：短时间内多个设备变化，合并为一次台区级重算。
4. **优先级队列**：运行态按需请求优先于定时巡检。

这部分逻辑放在编排服务层，不放进核心算法层。

## 17. 错误处理策略

当前代码几乎没有错误处理。工程化后必须明确各类异常的处理方式。

### 17.1 当前代码的错误处理现状

经过对代码的审查，发现以下问题：

| 模块 | 现状 |
| --- | --- |
| `HeterogeneousAgg.py` | cvxpy 求解后仅打印 `prob.status`，未检查是否 infeasible/unbounded。如果求解失败，访问 `.value` 会得到 `None`，导致后续崩溃 |
| `PFAgg.py` | 基准潮流计算有一处 status 检查和降级处理（唯一的异常处理），但主优化求解缺少检查 |
| `Ref/VB.py` | 个体资源 MIA 求解会抛出 `OptimiseError("infeasible")`，但上层 `HomogeneousAgg` 没有捕获 |
| `Ref/VG.py` | 实现了求解器回退链（GUROBI → CLARABEL → ECOS → SCS），但回退后未检查求解状态 |
| `HomogeneousAgg.py` | 文件加载有一处 try/except，其余无错误处理 |

### 17.2 建议的错误分类与处理策略

```text
核心算法层错误
  ├─ 求解不可行 (infeasible)
  │    原因：资源参数矛盾、约束冲突、数据错误
  │    处理：返回明确的错误码和诊断信息，不抛出裸异常
  │
  ├─ 求解超时 (solver timeout)
  │    原因：问题规模过大、SOCP 收敛困难
  │    处理：返回超时状态，编排层决定是否降级（如跳过潮流约束）
  │
  ├─ 数值异常 (numerical issues)
  │    原因：矩阵条件数差、浮点精度不足
  │    处理：尝试求解器回退链，回退后仍需检查状态
  │
  └─ 输入校验失败
       原因：缺少必要字段、维度不匹配、值越界
       处理：在算法入口校验，返回明确的参数错误信息

数据适配层错误
  ├─ 数据缺失（设备离线、采集中断）
  │    处理：标记该资源为不可用，不参与聚合
  │
  └─ 拓扑不一致（资源归属关系与配网拓扑矛盾）
       处理：记录告警，使用上次有效拓扑或跳过该资源

编排服务层错误
  ├─ 部分资源计算失败
  │    处理：降级聚合（仅用成功的资源结果），结果标记为 degraded
  │
  └─ 缓存过期且重算失败
       处理：返回过期结果 + 过期标记，而非空结果
```

### 17.3 核心算法层统一返回结构

```python
AlgorithmResult = {
    "status": "success" | "infeasible" | "timeout" | "numerical_error" | "input_error",
    "data": dict | None,            # 成功时的结果数据
    "diagnostics": {
        "solver": str,               # 实际使用的求解器
        "solveTime": float,          # 求解耗时（秒）
        "solverStatus": str,         # cvxpy 原始状态
        "message": str | None,       # 错误描述
        "affectedResources": list[str] | None,
    },
}
```

### 17.4 优先修复项

以下是当前代码中最需要立即修复的缺陷，建议在阶段一之前完成：

1. `HeterogeneousAgg.py` 的 `maximize_energy()` / `minimize_energy()` 在 `prob.solve()` 后必须检查 `prob.status`，在 infeasible 时返回错误而非让 `.value` 为 `None` 导致后续崩溃。

2. `HomogeneousAgg.py` 的聚合循环中必须捕获 `Ref/VB.py` 抛出的 `OptimiseError`，标记该设备 MIA 不可行并继续聚合其余设备，而非让整个聚合流程中断。

3. `PFAgg.py` 的主优化求解需要增加与基准潮流计算相同的 status 检查逻辑。

## 18. 测试策略

### 18.1 测试分层

```text
单元测试（核心算法层）
  ├─ 固定输入 → 固定输出
  ├─ 验证数学正确性
  └─ 不依赖文件系统

集成测试（编排服务层）
  ├─ 多模块协同调用
  ├─ 缓存命中与失效
  └─ 增量重算正确性

端到端测试（批处理入口层）
  ├─ 完整 pipeline 跑通
  ├─ 输出目录结构和文件格式正确
  └─ 结果与基线比较
```

### 18.2 核心算法层单元测试

每个核心算法能力应有独立测试，使用固定 mock 输入，验证输出的数学性质：

| 测试项 | 验证内容 |
| --- | --- |
| 参数辨识 | 辨识结果在物理合理范围内（效率 0-1、容量 > 0） |
| 同类聚合（N=1） | 单体 F/H 退化为设备自身约束（β=1, t=0） |
| 同类聚合（N>1） | 聚合 F/H 的可行域是所有单体可行域 Minkowski 和的内近似 |
| 异类聚合 | pUp ≥ 0、pDown ≤ 0、eUp ≥ eDown；潮流约束后可调范围 ≤ 无约束可调范围 |
| LCDL 约束 | 启用 LCDL 后可调范围 ≤ 无 LCDL 的可调范围（更平滑但更窄） |
| 求解失败 | infeasible 输入返回错误码而非崩溃 |

**关于聚合单调性的说明**：

BM4 的同类聚合使用 MIA 内近似算法，聚合结果不一定严格满足"聚合 ≥ 任意单体"的单调递增关系。原因：

- MIA 通过平均 F0/H0 构造参考可行域，再用 β/t 缩放平移，产生的是**内近似**而非精确 Minkowski 和。
- 对于 TCL 等具有对偶约束的资源（温度上限 vs 温度下限），不同设备的约束紧度差异可能导致平均后的参考域在某些方向偏保守。

因此，测试不应断言"聚合结果 ≥ 单体结果"，而应验证：
1. 聚合结果在物理合理范围内（pUp ≥ 0, pDown ≤ 0 等）。
2. 聚合结果是真实 Minkowski 和的**安全近似**（不超出真实可行域）。
3. N=1 时精确退化为单体结果。

**基线回归测试**：

建议为每个时间尺度维护一份固定 mock 数据和对应的期望输出，每次修改核心算法后比较：

```text
tests/
  fixtures/
    fast/
      input/                  # 固定 mock 配置
      expected_output/        # 期望结果（含容差）
    dayahead/
      input/
      expected_output/
```

比较策略：pUp/pDown/eUp/eDown 使用相对容差（如 1e-4），F/H 矩阵使用 `numpy.allclose`。

### 18.3 EV 特殊场景测试

EV 的到离站逻辑是最容易出错的部分，需要专门覆盖：

| 场景 | 说明 |
| --- | --- |
| 全部 EV 在站 | deleteColumnsGroups 为空 |
| 全部 EV 不在站 | 该时段 EV 对可调能力无贡献 |
| 不同 EV 到离站时间不同 | 多个 deleteColumnsGroups，验证分组正确 |
| EV 在计算窗口中途到站/离站 | 验证分段约束的边界正确 |
| 单辆 EV | 退化为 N=1 同类聚合 |

### 18.4 集成测试

编排服务层的集成测试重点验证调用链路和缓存机制：

```text
- 同类聚合 → 台区异类 → 馈线异类 → 变电站潮流 全链路正确
- 缓存命中时不重新计算
- 资源状态变化后缓存正确失效
- 部分资源计算失败时降级聚合正确
```

### 18.5 性能基线测试

每次改造后需要验证性能不退化，因此必须先建立当前的性能基线（见第 19 节）。

## 19. 性能基线

### 19.1 为什么需要性能基线

没有基线数据就无法判断：

- 哪个阶段是性能瓶颈，优先优化哪里。
- 增量计算的 ROI 多大——如果全量计算只需 2 秒，增量计算的工程复杂度可能不值得。
- 重构后性能是否退化。

### 19.2 建议采集的基线指标

建议在当前代码上采集以下指标，作为改造前的基线：

| 阶段 | 指标 | 采集方式 |
| --- | --- | --- |
| 参数辨识 | 单资源辨识耗时、全量辨识耗时 | 在 `identify_all` 入口和出口加计时 |
| 同类聚合 | 单类型聚合耗时（含模型实例化、MIA 求解和 F/H 聚合） | 在 `run_homogeneous_aggregation` 加计时 |
| 异类聚合 | 单台区异类聚合耗时（含 cvxpy 建模和求解） | 在 `run_heterogeneous_aggregation` 加计时 |
| 潮流约束聚合 | 单站 SOCP 求解耗时 | 在 `PFAgg.main_with_config` 加计时 |
| 全流程 | 单时间尺度端到端耗时 | 在 `run_bm4_for_time_scale` 加计时 |
| 文件 I/O | JSON 读写耗时占比 | 对比 dict 接口和文件接口耗时 |
| MIA 求解 | 单设备 MIA β/t 求解耗时 | 在 `getMIA` 加计时，关注设备数 × 单次耗时 |

注意：对于小规模问题，cvxpy 的 Python 层建模开销（构造变量、约束、Problem 对象）可能比求解器本身的求解时间还长。基线采集应区分建模时间和求解时间。

### 19.3 规模敏感性测试

当前 mock 数据的设备数量较少。建议额外测试以下规模：

| 规模 | 资源数 | 台区数 | 馈线数 | 预期瓶颈 |
| --- | --- | --- | --- | --- |
| 小（当前） | ~10 | 1 | 1 | 无明显瓶颈 |
| 中 | ~100 | 5-10 | 2-3 | 同类聚合 MIA 求解（N 次 LP/SOCP） |
| 大 | ~1000 | 50-100 | 10-20 | 异类聚合 cvxpy 建模、潮流 SOCP |
| 超大 | ~10000 | 500+ | 50+ | 全量重算不可接受，必须增量 |

这些数据可以帮助确定阶段四（增量计算）的优先级和 ROI。

### 19.4 性能目标建议

根据典型电力调度系统的时效要求：

| 场景 | 时效要求 | 说明 |
| --- | --- | --- |
| 日前计划 | 分钟级 | 全量多场景计算，总时间 < 10 分钟可接受 |
| 日内滚动 | 10-60 秒 | 局部重算，单馈线 < 30 秒 |
| 实时调控 | 1-5 秒 | 单台区单场景，从缓存或快速重算 |
| UI 查询 | < 1 秒 | 必须命中缓存，不触发重算 |

若实时调控场景的 1-5 秒目标包含 cvxpy 建模开销而难以满足，可考虑：缓存 cvxpy Problem 对象（参数化求解）、或改用更底层的求解器接口（如直接调用 ECOS C API）。

## 20. 部署形态建议

### 20.1 可选部署方式

| 部署形态 | 适用场景 | 优势 | 劣势 |
| --- | --- | --- | --- |
| Python 包 import | 与业务系统同进程 | 零网络开销、调试方便 | 与业务系统语言绑定、资源竞争 |
| REST API（FastAPI） | 通用 HTTP 调用 | 语言无关、易于集成、便于监控 | 网络延迟、序列化开销 |
| gRPC 服务 | 高频内部调用 | 高性能、强类型、流式支持 | 客户端生成复杂、调试门槛高 |
| 消息队列（异步） | 批量/离线计算 | 削峰填谷、天然异步 | 实时性差、链路复杂 |

### 20.2 推荐策略

建议分阶段选择部署形态，与第 12 节的改造阶段对应：

```text
阶段一、二（接口包裹、批处理改造）
  → Python 包 import
  → BM4JsonAdapter.py 已有异类/潮流的 dict 接口，同类接口需新增

阶段三（业务按需调用）
  → REST API（FastAPI）
  → 原因：与现有 web/ 目录下的前端自然对接，部署简单

阶段四（多站多线、增量计算）
  → 根据实际性能需求决定是否引入 gRPC 或消息队列
```

### 20.3 并发部署注意事项

cvxpy/numpy 的计算密集型操作会占用 Python 进程。需注意：

- **GIL 影响**：cvxpy 在建模阶段持有 GIL，求解阶段调用 C 扩展可能释放 GIL（取决于求解器）。如果一个聚合请求占用进程数秒，其他请求会被阻塞。
- **建议**：FastAPI 部署时使用多进程模式（如 gunicorn workers）而非单进程多协程。Worker 数量根据 CPU 核数和内存设定。
- **长时间任务**：潮流约束聚合等耗时操作建议走异步任务队列（如 Celery），避免阻塞 API 响应。

### 20.4 REST API 接口示例

如果阶段三选择 FastAPI，建议接口设计与第 4.3 节的编排服务接口对应：

```text
POST /api/v1/identify
  Body: {"resource_id": "es_001", "history": {...}}

POST /api/v1/aggregate/homogeneous
  Body: {"scope_id": "transformer_1", "resource_type": "ES",
         "device_params_list": [...], "global_context": {...}}

POST /api/v1/aggregate/heterogeneous
  Body: {"scope_id": "transformer_1", "homogeneous_results": [...],
         "global_context": {...}, "options": {"soc_constraint": {...}}}

GET  /api/v1/result
  Query: scope_id, level, time_scale, scenario_id

POST /api/v1/batch
  Body: {"time_scale": "dayahead", "scenarios": ["baseline", "high_temp"]}
```

### 20.5 容器化建议

当前 `requirements.txt` 依赖 cvxpy、numpy、scipy 等科学计算库，建议 Docker 镜像基于 `python:3.11-slim`，预装编译依赖：

```text
核心依赖：cvxpy, numpy, scipy, ecos
可选依赖：gurobipy（商业求解器，需 license）
运行时配置：求解器选择、超时时间、worker 数量
```

## 21. 推荐的目录结构

建议逐步演进为：

```text
bm4/
  core/
    identification.py           # 参数辨识
    homogeneous.py              # 同类聚合（含单体 N=1）
    heterogeneous.py            # 异类聚合
    powerflow.py                # 潮流约束聚合
    schemas.py                  # 数据结构定义（含 RESOURCE_CONFIG）
    errors.py                   # 统一错误类型

  adapters/
    mock_adapter.py             # Mock 数据生成
    resource_adapter.py         # 工程数据 → 算法输入
    scenario_adapter.py         # 场景数据适配
    network_adapter.py          # 配网拓扑适配
    result_adapter.py           # 算法输出 → 工程格式

  services/
    orchestrator.py             # 编排服务（含 aggregate_single 便捷方法）
    cache.py                    # 结果缓存
    invalidation.py             # 脏标记传播和过期判断

  pipelines/
    demo_pipeline.py            # 演示/回归测试
    batch_pipeline.py           # 批量计算（计划态）

  Ref/                          # 保留现有资源模型（VB/VG/ES/EV/TCL/PV/TL/MT）
  BM4Pipeline.py                # 保留兼容入口，逐步变薄
  BM4JsonAdapter.py             # 保留现有 dict 适配器，逐步迁移到 core/
```

说明：

| 目录 | 职责 |
| --- | --- |
| `core` | 算法核心能力，不关心业务系统和 UI |
| `Ref` | 保留现有资源模型类（VirtualBattery、VirtualGenerator 及子类） |
| `adapters` | 工程数据与算法输入输出之间的转换 |
| `services` | 编排、缓存、失效判断 |
| `pipelines` | 演示批处理、离线批处理、回归测试流程 |
| `BM4Pipeline.py` | 保留兼容入口，可逐步变薄 |

## 22. 总结

推荐的最佳演进路线是：

```text
现有批处理 pipeline 保留
  -> 核心算法 dict 接口化（重点：同类聚合 dict 输入）
  -> 批处理改为调用核心接口
  -> 新增编排服务支持按需调用
  -> 后续支持多站多线多台区和增量计算
```

关键技术认知：

- 单体能力计算是同类聚合 N=1 的特例，不需要独立接口。
- 所有资源类型的同类聚合都需要整组重算（MIA β/t 依赖组平均 F0/H0），不支持单设备级别增量。
- 增量计算的收益在于缩小重算范围到单台区，而非矩阵级别的局部替换。
- 异类聚合是耦合优化问题，潮流约束是全局耦合，两者都不支持局部替换。

这条路线的优势是：

- 对算法团队核心算法影响较小。
- 对当前演示流程兼容。
- 对业务工程方可集成。
- 对未来多站、多线、多台区扩展友好。
- 避免后续批处理逻辑和在线服务逻辑分叉。

最终目标不是把 BM4 变成一个只能批量运行的脚本，也不是一次性推翻现有算法，而是把 BM4 建成可复用、可组合、可按需调用的算法能力底座。
