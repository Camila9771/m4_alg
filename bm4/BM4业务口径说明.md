# BM4 可调节潜力评估业务口径说明

本文档用于固化模块 4“可调节潜力评估”的业务边界、结果字段含义和当前实现对应关系。当前工程入口为 `BM4Pipeline.py`，输出索引为 `BM4Output/module4_summary.json`。

## 1. 总体流程

BM4 当前形成三段流程：

1. BM4-1 参数在线辨识：从历史运行数据和设备档案中识别资源模型参数。
2. BM4-2 资源能力可行域计算：计算单体资源/单个设备的有功功率上下界和给定时段内有功能量上下界。
3. BM4-3 资源能力评估：在台区、馈线、变电站等层级上做资源能力聚合与安全校核。

当前最小闭环为：

```text
历史数据 mock -> 参数辨识 -> 单体设备上下界 -> 台区同类聚合 -> 馈线异类聚合 -> 变电站拓扑/潮流约束聚合
```

## 2. 功率与能量符号约定

BM4 输出中的功率采用电网侧净有功功率约定：

- 正值：资源从电网消耗有功功率，表现为用电。
- 负值：资源向电网给出有功功率，表现为发电、放电或反送。

`pUp`、`pDown` 不再解释为“上调能力/下调能力”的业务方向，而是解释为逐时段有功功率边界：

- `pUp[t]`：第 `t` 个时段允许的有功功率上界，单位通常为 kW。
- `pDown[t]`：第 `t` 个时段允许的有功功率下界，单位通常为 kW。
- 对任一时段，应满足 `pDown[t] <= p[t] <= pUp[t]`。

`eUp`、`eDown` 表示给定时段内有功能量边界：

- `eUp`：给定时段内最大有功能量，单位通常为 kWh。
- `eDown`：给定时段内最小有功能量，单位通常为 kWh。
- 当 `pUp/pDown` 单位为 kW、`deltaT` 单位为小时，则 `eUp/eDown` 可理解为对应功率边界在时域上的积分或求和结果。

因此，一个结果中如果 `pDown` 或 `eDown` 为负，表示该资源或聚合对象在对应边界下可以向电网给出有功功率或有功能量。

## 3. 时间尺度口径

BM4-1 参数辨识不随用户选择的时间尺度重复运行。用户选择时间尺度后，BM4-2 和 BM4-3 使用对应的 `dim` 和 `deltaT` 重新计算单体边界、台区聚合、馈线聚合和变电站潮流约束聚合。

算法内部 `deltaT` 统一使用小时，保证 `kW * deltaT = kWh` 的能量口径不变。

| 时间尺度 | 预测范围 | 颗粒度 | dim | deltaT |
| --- | --- | --- | ---: | ---: |
| 实时 `realtime` | 未来 1 分钟 | 5 秒 | 12 | 5/3600 |
| 快速 `fast` | 未来 30 分钟 | 5 分钟 | 6 | 5/60 |
| 日内 `intraday` | 未来 2 小时 | 15 分钟 | 8 | 0.25 |
| 日前 `dayahead` | 未来 24 小时 | 1 小时 | 24 | 1.0 |

当前输出按时间尺度分目录保存：

```text
BM4Output/realtime/
BM4Output/fast/
BM4Output/intraday/
BM4Output/dayahead/
```

每个目录下均包含该时间尺度对应的 BM4-2、BM4-3 结果和 `module4_summary.json`。

## 4. BM4-1 参数在线辨识

BM4-1 的作用是参数辨识，不直接输出调节能力边界。

当前实现中，BM4-1 基于五类资源历史数据进行参数识别：

- 储能类资源 `ES`：识别容量、充放电效率、功率上下限等。
- 充换电负荷 `EV`：识别可用容量、充放电效率、功率上下限等。
- 温控负荷 `TCL`：识别等效热参数。
- 分布式光伏 `PV`：识别最大出力上限、爬坡能力等。
- 可中断负荷 `RL`：识别可中断容量、功率上下限、爬坡能力等。

BM4-1 当前输出：

- `ParamIdentificationOutput/mock_histories.json`：当前 mock 历史数据。
- `ParamIdentificationOutput/identified_params.json`：辨识后的资源参数。
- `input/es_config.json`、`input/ev_config.json`、`input/tcl_config.json`、`input/pv_config.json`、`input/rl_config.json`：适配原聚合算法的输入配置。

BM4-1 与后续模块的关系是：BM4-1 提供资源模型参数，BM4-2 和 BM4-3 使用这些参数计算能力边界和聚合结果。

## 5. BM4-2 单体资源能力可行域计算

BM4-2 的边界是单体资源/单个设备，不做多设备聚合评价。

当前实现中，每台设备单独计算一次能力边界，输出目录为：

```text
BM4Output/BM4-2-single_resource_bounds/
```

每个设备输出一份结果，例如：

```text
BM4Output/BM4-2-single_resource_bounds/es/es_01_bounds.json
```

核心字段为：

- `mixResults.pUp`：该单体设备逐时段有功功率上界。
- `mixResults.pDown`：该单体设备逐时段有功功率下界。
- `mixResults.eUp`：该单体设备给定时段内最大有功能量。
- `mixResults.eDown`：该单体设备给定时段内最小有功能量。

BM4-2 的业务含义是：回答“单台设备自身能到哪里”，不回答“台区、馈线、变电站整体能到哪里”。

## 6. BM4-3 资源能力评估

BM4-3 的边界是分层聚合能力评估。当前分为三层。

### 6.1 台区级能力评估：同类聚合

台区级能力评估当前采用同类资源聚合。

业务含义：

- 同一台区内，同一类资源先聚合。
- 例如 ES 只和 ES 聚合，EV 只和 EV 聚合，TCL 只和 TCL 聚合。
- 输出不是 `pUp/pDown`，而是可行域矩阵 `F/H`。

输出目录：

```text
BM4Output/BM4-3-transformer_homogeneous/
```

核心字段：

- `F`、`H`：线性可行域约束矩阵，表达为 `F * U <= H`。

为便于后续直接调用台区级同类资源的功率能力，当前也将每类资源的 F/H 结果转换为功率和能量边界，输出到：

```text
BM4Output/<time-scale>/BM4-3-transformer_homogeneous_bounds/
```

核心字段：

- `mixResults.pUp`：该台区内某一类资源的逐时段有功功率上界。
- `mixResults.pDown`：该台区内某一类资源的逐时段有功功率下界。
- `mixResults.eUp`：该台区内某一类资源在给定时段内的最大有功能量。
- `mixResults.eDown`：该台区内某一类资源在给定时段内的最小有功能量。

### 6.2 馈线级能力评估：异类聚合，不考虑拓扑

馈线级能力评估当前采用异类资源聚合。

业务含义：

- 将台区级的 ES、EV、TCL、PV、RL 等不同类型资源能力合成为统一馈线级能力。
- 当前不考虑配网拓扑、电压、线路潮流等网络约束。
- 输出统一的 `pUp/pDown/eUp/eDown`。

输出文件：

```text
BM4Output/BM4-3-feeder_heterogeneous/feeder_aggregation_result.json
```

### 6.3 变电站级能力评估：考虑拓扑/潮流约束聚合

变电站级能力评估当前采用拓扑/潮流约束聚合。

业务含义：

- 输入馈线级异类聚合结果。
- 结合 `PFinput/powerflow.json` 中的配网拓扑和网络参数。
- 考虑电压、线路潮流等网络安全约束。
- 输出变电站侧可安全调用的功率和能量边界。

输出文件：

```text
BM4Output/BM4-3-substation_powerflow/substation_powerflow_result.json
```

核心字段：

- `aggregationResults.pUp`
- `aggregationResults.pDown`
- `aggregationResults.eUp`
- `aggregationResults.eDown`
- `baseline.p_load`

## 7. 当前资源类型映射

当前实现中的资源类型与 Excel 需求对应关系如下：

| Excel 需求资源 | 当前算法类型 |
| --- | --- |
| 储能类资源 | `ES` |
| 充换电负荷 | `EV` |
| 温控负荷 | `TCL` |
| 分布式光伏 | `PV` |
| 可中断负荷 | `RL` |

其中，可中断负荷当前先用 `RL` 表达。该模型已能表达功率上下限和削减能力，但还没有完整表达最小持续时间、恢复时间、调节速度等约束，后续可扩展 `RLCluster` 或新增 `ILCluster`。

## 8. 对外解释口径

对外说明时，建议采用如下表述：

```text
BM4-1 负责从历史数据中辨识资源参数，为能力计算提供模型输入；
BM4-2 负责计算单台设备的有功功率上下界和给定时段内有功能量上下界；
BM4-3 负责分层聚合评估，其中台区级为同类聚合，馈线级为异类聚合且不考虑拓扑，变电站级在馈线聚合结果基础上考虑拓扑、潮流、电压和线路约束，得到变电站侧安全可调用能力。
```

## 9. 结果查看与可视化

每个时间尺度的结果入口为：

```text
BM4Output/<time-scale>/module4_summary.json
```

其中 `<time-scale>` 可取：

```text
realtime
fast
intraday
dayahead
```

前端如果需要直接读取功率上下界，建议优先读取以下目录：

```text
BM4Output/<time-scale>/BM4-2-single_resource_bounds/
BM4Output/<time-scale>/BM4-3-transformer_homogeneous_bounds/
BM4Output/<time-scale>/BM4-3-feeder_heterogeneous/
BM4Output/<time-scale>/BM4-3-substation_powerflow/
```

其中：

- `BM4-2-single_resource_bounds/`：单体设备功率上下界。
- `BM4-3-transformer_homogeneous_bounds/`：台区级同类资源功率上下界。
- `BM4-3-feeder_heterogeneous/`：馈线级异类聚合功率上下界。
- `BM4-3-substation_powerflow/`：变电站级拓扑/潮流约束后的功率上下界。

如果需要生成可视化图片，可运行：

```powershell
python BM4Visualize.py --time-scale fast
```

也可以一次生成全部时间尺度：

```powershell
python BM4Visualize.py --time-scale all
```

可视化输出目录为：

```text
BM4Output/<time-scale>/visualization/
```

当前生成四张功率上下界区间图：

```text
bm42_single_resource_power_bounds.png
bm43_transformer_power_bounds.png
bm43_feeder_power_bounds.png
bm43_substation_power_bounds.png
```

含义分别为：

- `bm42_single_resource_power_bounds.png`：BM4-2 单体设备功率上下界。
- `bm43_transformer_power_bounds.png`：BM4-3 台区级同类资源功率上下界。
- `bm43_feeder_power_bounds.png`：BM4-3 馈线级异类聚合功率上下界。
- `bm43_substation_power_bounds.png`：BM4-3 变电站级拓扑/潮流约束后功率上下界。

可视化脚本只读取已有 JSON 结果并生成图片，不改变 BM4-1、BM4-2、BM4-3 的算法输出结构。
