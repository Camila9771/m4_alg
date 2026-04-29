# BM4 全流程算法细节说明

本文档面向需要维护、集成或重构 BM4 算法的开发者。目标是把“历史数据如何构造、资源配置如何生成、参数如何辨识、单体设备如何计算不同时间尺度能力、同类/异类/潮流聚合如何串联”讲清楚。

文档尽量用工程语言解释；涉及电力专业概念时，会单独标注含义和业务背景。

## 1. 总览

BM4 当前实现的是“可调节潜力评估”流程。它把不同资源的历史运行数据转成模型参数，再在不同时间尺度上计算资源可调节能力，最后逐级汇总到台区、馈线和变电站层级。

当前主入口是：

```text
BM4Pipeline.py
```

核心流程如下：

```mermaid
flowchart TD
    A[mock 历史数据<br/>ParamIdentification/mock_data.py] --> B[BM4-1 参数辨识<br/>ParamIdentification/identifiers.py]
    B --> C[生成资源配置<br/>ParamIdentification/config_adapter.py]
    C --> D[同类聚合可行域<br/>HomogeneousAgg.py]
    D --> E1[BM4-2 单体设备能力<br/>单设备 F/H -> pUp/pDown]
    D --> E2[BM4-3 台区同类聚合<br/>同类资源 F/H -> pUp/pDown]
    E2 --> F[馈线异类聚合<br/>HeterogeneousAgg.py]
    F --> G[变电站潮流约束聚合<br/>PFAgg.py]
    E1 --> H[单体设备输出]
    E2 --> I[台区输出]
    F --> J[馈线输出]
    G --> K[变电站输出]
```

## 2. 专业术语速查

| 术语 | 面向开发者的解释 | 电力含义 |
| --- | --- | --- |
| 可调节能力 | 某资源在未来若干时段内功率可以上下调的范围 | 调度可调用的有功功率边界 |
| pUp | 每个时段的功率上界 | 当前约定下，正值通常表示从电网吸收有功功率 |
| pDown | 每个时段的功率下界 | 可为负，表示向电网反送有功功率 |
| eUp/eDown | 功率曲线积分后的能量上下界 | `sum(P) * deltaT`，单位通常为 kWh |
| dim | 时段数量 | 优化变量维度 |
| deltaT | 单个时段长度，单位小时 | 用于功率积分成能量 |
| F/H 可行域 | 线性不等式 `F * U <= H` | 资源运行约束的矩阵表达 |
| 虚拟电池 | 把储能、EV、TCL 等有状态资源统一成状态-功率约束模型 | 可调负荷建模方法 |
| 虚拟发电机 | 把 PV、RL、MT 等无复杂状态或用功率上下界描述的资源统一成功率约束模型 | 分布式资源聚合建模方法 |
| 同类聚合 | 同一类资源聚合，例如所有 ES 聚合成一个 ES 可行域 | 台区内同类型资源能力汇总 |
| 异类聚合 | 多类资源聚合，例如 ES、EV、TCL、PV、RL 汇总 | 馈线级综合可调能力 |
| 潮流约束 | 网络电压、线路电流、线路功率平衡约束 | 配电网安全边界 |
| SOCP | 二阶锥规划 | 用凸优化近似/表达潮流和形状约束 |

## 3. 目录和模块职责

```text
bm4/
  BM4Pipeline.py                     # 离线批处理主流程
  ParamIdentification/
    mock_data.py                     # 构造 mock 历史数据
    identifiers.py                   # 参数辨识
    config_adapter.py                # 把辨识参数转为原算法 JSON 配置
    online.py                        # 在线单设备扩展入口
  HomogeneousAgg.py                  # 同类聚合，输出 F/H 可行域
  HeterogeneousAgg.py                # 异类聚合，把 F/H 转成 pUp/pDown/eUp/eDown
  PFAgg.py                           # 考虑潮流约束的聚合
  Ref/
    VB.py                            # 虚拟电池基础类
    VG.py                            # 虚拟发电机基础类
    ESCluster.py / EVCluster.py / ...# 各资源模型
  input/                             # 兼容旧入口的最后一次资源配置快照
  BM4Output/<time-scale>/            # 当前主流程真正的时间尺度输出目录
```

需要特别注意：

- `bm4/input/*.json` 不是稳定源配置，而是 pipeline 为兼容旧入口写出的“最后一次运行快照”。
- 真正按时间尺度生成的配置在 `BM4Output/<time-scale>/input/*.json`。
- `BM4Pipeline.py` 每次运行会覆盖 `BM4Output/<time-scale>/`，也会更新 `bm4/input/*.json`。

## 4. 时间尺度

BM4-2/BM4-3 当前支持四类能力计算时间尺度：

| key | 业务名称 | 预测范围 | 计算步长 | dim | deltaT |
| --- | --- | --- | --- | --- | --- |
| realtime | 实时 | 未来 1 分钟 | 5 秒 | 12 | 5/3600 |
| fast | 快速 | 未来 30 分钟 | 5 分钟 | 6 | 5/60 |
| intraday | 日内 | 未来 2 小时 | 15 分钟 | 8 | 15/60 |
| dayahead | 日前 | 未来 24 小时 | 1 小时 | 24 | 1.0 |

专业说明：

- `deltaT` 统一使用“小时”。如果功率单位是 kW，则 `sum(P) * deltaT` 的单位是 kWh。
- 当前 BM4-1 mock 历史数据仍固定为 30 分钟间隔，这和 BM4-2/BM4-3 的输出时间尺度是两件事。详见 `BM4历史数据时间尺度问题分析与改造方案.md`。

## 5. 历史数据构造

历史数据由 `ParamIdentification/mock_data.py` 生成。

入口：

```python
build_mock_histories(seed=42, n=48, delta_t=0.5)
```

含义：

- `delta_t=0.5`：历史采样间隔 0.5 小时，即 30 分钟。
- `n=48`：一天 48 个历史点。
- 所有资源共享同一套 `meta.times`。

输出结构：

```json
{
  "meta": {
    "deltaT": 0.5,
    "times": ["2024-03-28T00:00:00", "..."]
  },
  "ES": [],
  "EV": [],
  "TCL": [],
  "PV": [],
  "RL": []
}
```

### 5.1 ES 历史

ES 是储能资源。

生成逻辑：

```text
随机功率 power
  -> 根据充放电效率和容量积分得到 SOC
  -> 叠加小噪声
```

核心公式：

```text
充电:   SOC[t+1] = SOC[t] + eta_charge * P[t] * deltaT / capacity
放电:   SOC[t+1] = SOC[t] + P[t] * deltaT / (eta_discharge * capacity)
```

专业说明：

- SOC 是 state of charge，表示储能荷电状态。
- 当前符号约定中，正功率通常表示吸收电网功率，即充电；负功率表示向电网放电。

### 5.2 EV 历史

EV 和 ES 类似，也生成功率和 SOC。额外包含：

- `tArrive`：车辆到达或接入时间。
- `tLeave`：车辆离开时间。
- `xExp`：期望离站 SOC。

专业说明：

- EV 的关键约束不是只有电池容量，还包括“是否接入电网”和“离站前必须达到目标电量”。
- EV 在 `tNow` 之后如果已经离开，则能力应为 0。

### 5.3 TCL 历史

TCL 是温控负荷，例如空调、热泵、冷库等。

生成逻辑：

```text
室外温度 = 正弦日变化
设备功率 = 开/关随机序列
室内温度 = 一阶近似热动态 + 噪声
```

专业说明：

- TCL 的可调能力来自热惯性：短时间关闭或开启设备，室温不会立即越界。
- 控制目标是让室温保持在舒适或工艺边界内，例如 24 到 28 摄氏度。

### 5.4 PV 历史

PV 是分布式光伏。

生成逻辑：

```text
日照形状 = max(0, sin((hour - 6) / 12 * pi))
PV功率 = 装机容量 * 日照形状 * 随机折减
```

专业说明：

- PV 能力由太阳辐照、天气、逆变器容量和限发状态共同决定。
- 当前 mock 是演示用曲线，不是真实气象预测。

### 5.5 RL 历史

RL 是可中断负荷。

生成逻辑：

```text
基准负荷 + 噪声
  -> 在特定时段人为制造负荷下降
  -> 截断为非负
```

专业说明：

- 可中断负荷的真实能力不应只由历史功率决定，还应包含合同容量、最大中断时长、恢复时间、用户响应状态等。

## 6. 参数辨识

参数辨识由 `ParamIdentification/identifiers.py` 完成。

```mermaid
flowchart LR
    A[mock histories] --> B[identify_all]
    B --> C[ES 参数]
    B --> D[EV 参数]
    B --> E[TCL 热参数]
    B --> F[PV 出力边界]
    B --> G[RL 中断边界]
    C --> H[identified_params.json]
    D --> H
    E --> H
    F --> H
    G --> H
```

### 6.1 ES/EV：基于 SOC 方程的最小二乘

代码入口：

```python
identify_storage_like(item, delta_t)
```

算法思想：

历史数据中有功率 `power` 和 SOC。代码计算：

```text
dsoc[t] = soc[t+1] - soc[t]
```

然后拟合：

```text
dsoc ≈ alpha * max(P, 0) + beta * min(P, 0) + bias
```

拟合后反推出：

```text
eta_charge    = alpha * capacity / delta_t
eta_discharge = delta_t / (beta * capacity)
```

并用历史功率分位数估计功率边界：

- `pChargeUpBound`：正功率 95 分位。
- `pChargeDownBound`：负功率 5 分位。
- `x0`：最后一个历史 SOC。

专业说明：

- 最小二乘是一种拟合参数的方法，目标是让模型预测的 SOC 变化尽量接近历史观测。
- 这里把 ES 和 EV 共用同一套“类储能”辨识逻辑。

工程风险：

- 当前历史采样 30 分钟，对实时和快速能力估计偏粗。
- `pDischargeUpBound` 当前固定为 0，意味着放电能力主要由负的充电下界表达，符号口径需要长期统一。

### 6.2 TCL：基于热动态的最小二乘

代码入口：

```python
identify_tcl(item, delta_t)
```

拟合形式：

```text
indoor[t+1] ≈ a * indoor[t] + b * outdoor[t] + c * power[t] + d
```

然后把回归系数转换为：

- `Ra`：空气侧热阻。
- `Ca`：空气侧热容。
- `Rm`：建筑围护/蓄热侧热阻。
- `Cm`：建筑蓄热侧热容。
- `yita`：功率影响系数。
- `Ta0/Tm0`：当前室温/热状态初值。

专业说明：

- 热阻热容模型类似电路里的 RC 模型，用来描述温度变化惯性。
- 温控负荷的调节能力来自“温度允许区间”和“热惯性”。

### 6.3 PV：功率上界和爬坡估计

代码入口：

```python
identify_pv(item, dim)
```

算法：

- 使用历史功率 95 分位作为 `pMax`。
- 取最近 `dim` 个点，并至少保留 `0.75 * pMax` 作为上界。
- `pDown` 设为 0。
- 通过相邻历史点差估计 ramp。

后续 `config_adapter.py` 不直接使用最近 `dim` 作为最终 PV 预测，而是用 `pMax` 生成随时间变化的 PV 曲线。

工程风险：

- 当前 PV 夜间会保留 `0.05 * pMax` 的最小上界，用于避免完全为 0，但物理上夜间 PV 上界应接近 0。
- 真正工程场景应使用辐照度/天气预测。

### 6.4 RL：分位数边界

代码入口：

```python
identify_rl(item)
```

算法：

- `pDown`：历史功率 10 分位。
- `pUp`：历史功率 90 分位。
- `interruptibleCapacity = pUp - pDown`。

专业说明：

- 可中断负荷不是简单“历史高低分位”问题。真实业务应考虑合同、持续时长、恢复时间和用户响应状态。

## 7. 资源配置生成

参数辨识结果只是设备参数，还不能直接进入原聚合算法。`config_adapter.py` 会把 `identified_params` 转成 `HomogeneousAgg.py` 可读取的 JSON。

```mermaid
flowchart LR
    A[identified_params.json] --> B[build_existing_algorithm_configs]
    C[time_context<br/>dim/deltaT/tNow] --> B
    B --> D[es_config.json]
    B --> E[ev_config.json]
    B --> F[tcl_config.json]
    B --> G[pv_config.json]
    B --> H[rl_config.json]
```

每类配置都有共同结构：

```json
{
  "description": "...",
  "resource_type": "ES",
  "location": "node_7",
  "global": {
    "dim": 6,
    "deltaT": 0.08333333333333333,
    "tNow": 10
  },
  "..._list": []
}
```

### 7.1 global 字段

| 字段 | 含义 |
| --- | --- |
| `dim` | 优化时段数 |
| `deltaT` | 能力计算步长，单位小时 |
| `tNow` | 当前时刻 |
| `ESNum/EVNum/...` | 参与聚合的设备数量 |
| `p0` | 初始功率 |

### 7.2 为什么同一批参数能生成不同时间尺度配置

BM4-1 参数辨识只估计设备模型参数，例如容量、效率、热参数、功率边界。BM4-2/BM4-3 计算时再根据 `time_context` 设定不同的 `dim / deltaT`。

例如：

- 快速：`dim=6, deltaT=5/60`。
- 日前：`dim=24, deltaT=1.0`。

同一台储能设备，在 5 分钟网格和 1 小时网格下会形成不同长度的可行域。

## 8. 同类聚合算法

同类聚合由 `HomogeneousAgg.py` 负责。

输入：

```text
BM4Output/<time-scale>/input/es_config.json
BM4Output/<time-scale>/input/ev_config.json
...
```

输出：

```text
BM4Output/<time-scale>/HomoAggOutput/homogeneous_aggregation_result_es.json
```

核心输出不是 pUp/pDown，而是可行域矩阵：

```text
F * U <= H
```

### 8.1 虚拟电池资源：ES、EV、TCL

ES、EV、TCL 都进入虚拟电池模型。虚拟电池的优化变量是：

```text
U = [p_charge[0:dim], p_discharge[0:dim]]
```

它是 `2 * dim` 维变量。

净功率由矩阵映射：

```text
P = PM * U = p_charge - p_discharge
```

可行域包含：

- 充电功率上下界。
- 放电功率上下界。
- 爬坡约束。
- 状态上下界，例如 SOC 或室温。
- 初始状态约束。

专业说明：

- 对 ES/EV，状态是电量或 SOC。
- 对 TCL，状态是室温和等效热状态。
- 这些都可以被统一写成线性状态方程和线性不等式，因此使用虚拟电池模型。

### 8.2 虚拟发电机资源：PV、RL

PV、RL 在当前实现中走虚拟发电机/功率边界模型。变量是：

```text
P[0:dim]
```

可行域包含：

- 每时段功率上界 `pUp`。
- 每时段功率下界 `pDown`。
- 简化爬坡约束。

### 8.3 同类设备如何聚合

代码中的关键思想是：

1. 为每台设备构造自己的 `F_i * U_i <= H_i`。
2. 求一组公共参考可行域 `F0/H0`。
3. 通过 MIA（最大内接仿射/缩放近似）为每台设备求 `beta_i` 和 `t_i`。
4. 聚合后得到：

```text
F = F0
H = sum(beta_i) * H0 + F0 * sum(t_i)
```

面向开发者理解：

- 这不是简单把每台设备的 pUp/pDown 相加。
- 它先用矩阵约束描述每台设备的“可行功率轨迹集合”，再用凸集缩放和平移近似把多个集合加起来。

专业说明：

- 可行域聚合属于“聚合灵活性建模”问题。
- F/H 表达的不是单点功率，而是一整条未来功率轨迹的可行集合。

### 8.4 EV 特殊处理

EV 有到达和离开时间。`EVCluster.py` 会根据：

- `tNow`
- `tArrive`
- `tLeave`
- `xExp`
- `deltaT`

判断哪些时段车辆不可用，并把不可用时段的充放电能力置为 0。聚合输出中会保留 `deleteColumnsGroups`，供后续异类聚合时正确处理 EV 的低维可行域。

## 9. BM4-2 单体设备可调节能力

BM4-2 的目标是回答：

```text
单台设备在所选时间尺度下，每个时段最多/最少能调多少功率？
```

流程在 `BM4Pipeline.run_bm4_for_time_scale()` 中：

```mermaid
flowchart TD
    A[资源配置 configs] --> B[逐个设备拆出 single_config]
    B --> C[run_homogeneous_aggregation]
    C --> D[单设备 homogeneous_result]
    D --> E[run_heterogeneous_aggregation]
    E --> F[单设备 pUp/pDown/eUp/eDown]
```

为什么单体设备也要走 `HeterogeneousAgg.py`？

- `HomogeneousAgg.py` 输出的是 F/H 矩阵，不直接输出 pUp/pDown。
- `HeterogeneousAgg.py` 可以对任意一个或多个 F/H 结果求最大/最小功率曲线。
- 所以单设备能力计算复用了异类聚合求上下界的逻辑，只是输入资源只有一台设备。

优化形式可以简化理解为：

```text
max sum(P)     subject to 设备可行域约束
min sum(P)     subject to 设备可行域约束
```

输出位置：

```text
BM4Output/<time-scale>/BM4-2-single_resource_bounds/<resource>/<device>_bounds.json
```

输出核心字段：

```json
{
  "mixResults": {
    "pUp": [],
    "pDown": [],
    "eUp": 0.0,
    "eDown": 0.0
  }
}
```

注意：

- `pUp/pDown` 是一个长度为 `dim` 的数组。
- `eUp/eDown = sum(pUp/pDown) * deltaT`。
- 该结果不考虑配网潮流、电压和线路安全约束。

## 10. BM4-3 台区级同类聚合

台区级同类聚合回答：

```text
同一台区内，同类型资源合在一起，能力边界是多少？
```

流程：

```mermaid
flowchart TD
    A[同类配置 es/ev/tcl/pv/rl] --> B[HomogeneousAgg]
    B --> C[每类资源 F/H]
    C --> D[HeterogeneousAgg 单资源求边界]
    D --> E[台区级同类 pUp/pDown]
```

输出分两类：

1. 同类 F/H 可行域：

```text
BM4Output/<time-scale>/BM4-3-transformer_homogeneous/
```

2. 从 F/H 转换出的功率上下界：

```text
BM4Output/<time-scale>/BM4-3-transformer_homogeneous_bounds/
```

专业说明：

- 台区级同类聚合通常用于把同一低压台区内同类型设备先汇总，降低后续馈线/变电站级优化维度。
- 当前实现没有明确读取真实台区拓扑映射，默认示例里每类资源各自聚合。

## 11. BM4-3 馈线级异类聚合

馈线级异类聚合回答：

```text
不同类型资源合在一起，不考虑网络安全约束时，总可调能力是多少？
```

输入：

```text
BM4Output/<time-scale>/BM4-3-transformer_homogeneous/homogeneous_aggregation_result_*.json
```

算法在 `HeterogeneousAgg.py` 中。

### 11.1 资源功率符号

`RESOURCE_CONFIG` 定义了不同资源的符号：

| 资源 | sign | 含义 |
| --- | --- | --- |
| ES | +1 | 作为用电侧调节资源 |
| EV | +1 | 作为用电侧调节资源 |
| TCL | +1 | 作为用电侧调节资源 |
| RL | +1 | 作为用电侧调节资源 |
| PV | -1 | 发电资源，出力增加会降低净负荷 |
| MT | -1 | 发电资源 |

总功率表达：

```text
P_total = sum(sign_i * P_i)
```

专业说明：

- 用电资源功率增加，通常表示负荷增加。
- 发电资源出力增加，对电网净负荷来说方向相反，因此取负号。

### 11.2 优化目标

构造每类资源变量 `U_i` 或 `P_i`，添加各自 F/H 约束，然后定义总功率：

```text
P = Σ sign_i * P_i
e = sum(P) * deltaT
```

分别求：

```text
最大化 sum(P) -> pUp
最小化 sum(P) -> pDown
```

输出：

```text
BM4Output/<time-scale>/BM4-3-feeder_heterogeneous/feeder_aggregation_result.json
```

这个结果仍然不考虑配电网潮流安全，只是资源能力本身的聚合。

## 12. BM4-3 变电站级潮流约束聚合

变电站级潮流约束聚合回答：

```text
在配电网电压、线路电流和潮流平衡约束下，馈线聚合能力还有多少可安全调用？
```

模块：

```text
PFAgg.py
```

输入包括：

- 网络拓扑和节点负荷：`PFinput/powerflow.json`
- 节点资源配置：`PFinput/node_resource_config.json`
- 馈线级聚合结果：`feeder_aggregation_result.json`

### 12.1 网络数据

`powerflow.json` 主要包含：

- `LineData`：线路首端、末端、电阻、电抗。
- `NodeData`：每个时段每个节点的负荷、发电、电压初值。
- `Ub`：电压基准。
- `Sb`：容量基准。
- `dim/deltaT/tNow`：时间网格。

`BM4Pipeline._fit_node_data_to_time_scale()` 会把基准 `NodeData` 改造成目标时间尺度长度。

工程注意：

- 当前做法是截取或复用已有节点数据，不是真正的负荷预测。
- 工程上应接入实时/短期/日内/日前负荷预测。

### 12.2 潮流模型

`PFAgg.py` 使用配电网 Branch Flow / DistFlow 风格的二阶锥约束。

主要变量：

| 变量 | 含义 |
| --- | --- |
| `vi` | 节点电压平方 |
| `lij` | 线路电流平方 |
| `Pij/Qij` | 线路有功/无功潮流 |
| `Pi/Qi` | 节点注入有功/无功 |
| `Pout` | 根节点输出功率 |

核心约束包括：

- 节点有功/无功平衡。
- 线路电压降方程。
- 节点电压上下限，当前为 0.9 到 1.1 p.u.。
- 线路电流上限。
- 二阶锥潮流约束：

```text
|| [2Pij, 2Qij, lij - vi] ||_2 <= lij + vi
```

专业说明：

- p.u. 是 per unit，标幺值。它把不同电压/容量等级下的电气量归一化，便于计算。
- SOCP 是凸优化形式，比完整非线性潮流更容易稳定求解。

### 12.3 基准潮流和调节能力

PFAgg 先计算不加资源调节时的基准根节点功率：

```text
p_baseline
```

然后加入资源变量，再分别优化：

```text
max e = sum(Pout) * deltaT
min e = sum(Pout) * deltaT
```

最后输出的是：

```text
p_adjustable = p_optimized - p_baseline
```

也就是说，变电站级结果是“相对基准负荷的可调节能力”，不是根节点总负荷本身。

输出位置：

```text
BM4Output/<time-scale>/BM4-3-substation_powerflow/substation_powerflow_result.json
```

## 13. 全流程数据落盘

以 `fast` 为例，运行后主要输出：

```text
BM4Output/fast/
  input/
    es_config.json
    ev_config.json
    tcl_config.json
    pv_config.json
    rl_config.json
  HomoAggOutput/
    homogeneous_aggregation_result_es.json
    ...
  BM4-2-single_resource_bounds/
    es/es_01_bounds.json
    ev/ev_01_bounds.json
    ...
  BM4-3-transformer_homogeneous/
    homogeneous_aggregation_result_es.json
    ...
  BM4-3-transformer_homogeneous_bounds/
    es_transformer_bounds.json
    ...
  BM4-3-feeder_heterogeneous/
    feeder_aggregation_result.json
  PFinput/
    powerflow.json
    node_resource_config.json
  PFoutput/
    PowerFlowAggResult.json
  BM4-3-substation_powerflow/
    substation_powerflow_result.json
  module4_summary.json
```

根目录也会保存：

```text
ParamIdentificationOutput/mock_histories.json
ParamIdentificationOutput/identified_params.json
BM4Output/module4_summary.json
```

如果运行 `--time-scale all`，会额外输出：

```text
BM4Output/module4_all_time_scales_summary.json
```

## 14. 端到端流程伪代码

下面是忽略文件细节后的主流程：

```python
histories = build_mock_histories()
identified = identify_all(histories)

for time_scale in selected_scales:
    time_context = TIME_SCALES[time_scale]

    configs = build_existing_algorithm_configs(identified, time_context)

    homo_results = {}
    for resource_type in ["ES", "EV", "TCL", "PV", "RL"]:
        homo_results[resource_type] = run_homogeneous_aggregation(configs[resource_type])

    for each_device in configs:
        single_homo = run_homogeneous_aggregation(single_device_config)
        single_bounds = run_heterogeneous_aggregation([single_homo])

    transformer_bounds = {}
    for resource_type, homo_result in homo_results:
        transformer_bounds[resource_type] = run_heterogeneous_aggregation([homo_result])

    feeder_result = run_heterogeneous_aggregation(homo_results.values())

    network = fit_powerflow_input_to_time_scale(time_context)
    substation_result = run_powerflow_aggregation(network, feeder_result)
```

## 15. 当前实现的算法特点

### 15.1 优点

- 流程完整：从历史数据到单体、台区、馈线、变电站结果都有覆盖。
- 不同资源统一到 F/H 可行域，便于聚合。
- 异类聚合复用统一优化器，单体和台区边界也能复用。
- 潮流约束使用 SOCP，工程上比纯资源聚合更接近配网安全调度。
- 已经支持文件式离线链路和 JSON 内存链路两种调用方式。

### 15.2 主要工程风险

| 问题 | 影响 |
| --- | --- |
| 历史 mock 固定 30 分钟 | 实时/快速能力辨识依据偏粗 |
| `bm4/input/*.json` 是运行快照 | 容易被误认为人工维护配置 |
| PV 夜间最小出力上界非零 | 物理含义不严格 |
| RL 只有 pUp/pDown | 缺少合同、持续时长和恢复约束 |
| 潮流输入不是预测曲线 | 变电站级能力可能不代表真实时段网络状态 |
| 台区/馈线映射较简化 | 真实拓扑分层能力需要更明确的资源归属 |
| 单次最大/最小 sum(P) | 得到的是一种整体能量方向边界，不一定等价于每个时刻独立最大/最小 |

## 16. 给开发者的实现建议

### 16.1 不要把 `bm4/input` 当作源数据

建议理解为：

```text
bm4/input = legacy compatibility output
```

真正应读取：

```text
BM4Output/<time-scale>/input
```

或者直接调用内存 JSON 接口：

```text
BM4JsonAdapter.py
```

### 16.2 明确区分两类 deltaT

建议未来字段命名：

```text
historyDeltaT      # 历史采样间隔，用于参数辨识
capabilityDeltaT   # 能力计算步长，用于 BM4-2/BM4-3
```

当前很多地方都叫 `deltaT`，开发时必须看上下文。

### 16.3 真实系统应替换 mock 数据

真实接入时，应从设备遥测、预测系统、用户合同和配网拓扑系统获得：

- 设备当前状态。
- 历史运行窗口。
- 未来负荷/PV/温度预测。
- 资源归属节点和馈线。
- 网络拓扑、电压边界、线路限额。

### 16.4 每层输出都应带清晰元数据

建议所有输出都包含：

```json
{
  "timeScale": "fast",
  "historyDeltaT": 0.5,
  "capabilityDeltaT": 0.08333333333333333,
  "dim": 6,
  "powerUnit": "kW",
  "energyUnit": "kWh",
  "signConvention": "positive means grid consumption"
}
```

## 17. 一句话总结

BM4 当前流程可以理解为：

```text
用历史数据辨识资源模型参数，
用时间尺度配置生成资源可行域，
用同类聚合压缩同类型设备能力，
用异类聚合得到馈线综合能力，
再用潮流约束裁剪出变电站侧安全可调用能力。
```

这套链路适合作为算法演示和工程原型。要进入真实生产系统，需要重点补强历史采样粒度、预测数据接入、资源拓扑映射和可中断负荷业务约束。
