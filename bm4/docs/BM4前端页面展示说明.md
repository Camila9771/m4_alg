# BM4 前端页面展示说明

本文档用于指导前端实现 BM4 参数辨识、单体能力计算、台区聚合、节点异类聚合、变电站潮流约束聚合等页面展示。

## 1. 总体展示逻辑

BM4 前端建议按“时间尺度 + 算法层级”组织页面。

时间尺度包括：

| 时间尺度 | 说明 |
| --- | --- |
| `realtime` | 实时 |
| `fast` | 快速 |
| `intraday` | 日内 |
| `dayahead` | 日前 |

算法层级包括：

| 层级 | 页面名称建议 | 展示重点 |
| --- | --- | --- |
| BM4-1 | 参数辨识 | 资源概览、设备核心辨识参数 |
| BM4-2 | 单体资源能力 | 每台设备的功率上下限、总能量上下限 |
| BM4-2-黑箱用户 | 黑箱用户能力估计 | 2 个黑箱用户的功率上下限、总能量上下限 |
| BM4-3-1 | 台区级同类聚合 | 同类资源聚合能力 |
| BM4-3-2 | 台区级异类聚合 | 节点/台区内多类型资源聚合能力 |
| BM4-3-供电区 | 供电区1聚合 | 无拓扑场景下的供电区整体聚合能力 |
| BM4-3-3 | 变电站级潮流约束聚合 | 考虑网络约束后的根节点调节能力 |

推荐用户阅读顺序：

1. BM4-1：看“有哪些资源、辨识出了什么核心参数”。
2. BM4-2：看“每台设备自身能调多少”，以及黑箱用户的经验能力边界。
3. BM4-3：看“同类聚合、异类聚合、潮流约束后逐级还能调多少”。

## 2. 统一业务口径

所有能力结果中的核心字段建议统一按以下中文名称展示。

| 字段 | 前端中文名称 | 单位 | 说明 |
| --- | --- | --- | --- |
| `pUp` | 功率上限 | kW | 每个时段可达到的功率上边界 |
| `pDown` | 功率下限 | kW | 每个时段可达到的功率下边界 |
| `eUp` | 总能量上限 | kWh | 当前时间窗口内的总能量上边界 |
| `eDown` | 总能量下限 | kWh | 当前时间窗口内的总能量下边界 |
| `location` | 所属位置 | 无 | 设备、节点、台区或变电站侧位置 |
| `description` | 结果说明 | 无 | 算法输出对该结果的文字描述 |

功率正负号约定：

| 符号 | 含义 |
| --- | --- |
| 正值 | 资源从电网吸收有功功率 |
| 负值 | 资源向电网注入有功功率 |

前端不建议把 `pUp` 翻译为“上调功率”，也不建议把 `pDown` 翻译为“下调功率”。本项目中应统一展示为：

- `pUp`：功率上限
- `pDown`：功率下限
- `eUp`：总能量上限
- `eDown`：总能量下限

## 3. 数据入口

### 3.1 时间尺度 summary

每个时间尺度都有一个 summary 文件：

```text
bm4/BM4Output/<time_scale>/module4_summary.json
```

示例：

```text
bm4/BM4Output/fast/module4_summary.json
bm4/BM4Output/realtime/module4_summary.json
bm4/BM4Output/intraday/module4_summary.json
bm4/BM4Output/dayahead/module4_summary.json
```

该文件可用于：

| 用途 | 字段 |
| --- | --- |
| 时间尺度信息 | `timeScale` |
| BM4-1 输出路径 | `BM4-1` |
| BM4-2 输出目录 | `BM4-2` |
| BM4-3 输出目录和说明 | `BM4-3` |
| 业务字段解释 | `businessCaliber` |
| 资源中文映射 | `resourceMapping` |

### 3.2 BM4-1 参数辨识展示数据

BM4-1 前端展示推荐读取：

```text
bm4/ParamIdentificationOutput/identified_core_params.json
```

这个文件只包含前端展示需要的核心辨识参数。

完整算法运行参数仍保留在：

```text
bm4/ParamIdentificationOutput/identified_params.json
```

前端做参数辨识页面时，默认使用 `identified_core_params.json` 即可。

注意：BM4-1 页面不展示历史曲线，不需要读取 `mock_histories.json`。

## 4. BM4-1 参数辨识页面

### 4.1 页面目标

BM4-1 页面做成“资源概览”形式，重点展示：

| 展示块 | 内容 |
| --- | --- |
| 资源类型概览 | ES、EV、TCL、PV、RL 五类资源数量 |
| 设备概览表 | 设备名称、资源类型、核心辨识参数、单位 |
| 资源卡片 | 每类资源一张卡，展示设备数量和核心参数范围 |
| 参数明细 | 每台设备的核心辨识参数 |


### 4.2 核心参数

| 资源 | 中文名称 | 核心辨识参数 | 单位 | 展示建议 |
| --- | --- | --- | --- | --- |
| ES | 储能 | `capacity` 电池容量 | kWh | 参数卡、设备表 |
| EV | 电动汽车 | `capacity` 电池容量 | kWh | 参数卡、设备表 |
| TCL | 温控负荷 | `yita` 制冷性能系数 | 无 | 参数卡、设备表 |
| PV | 分布式光伏 | `pMax` 最大出力 | kW | 参数卡、设备表 |
| RL | 可调负荷 | `pDown` 功率下限、`pUp` 功率上限 | kW | 参数卡、设备表 |

### 4.3 `identified_core_params.json` 推荐解析方式

文件结构按资源类型分组：

```json
{
  "meta": {},
  "ES": [],
  "EV": [],
  "TCL": [],
  "PV": [],
  "RL": []
}
```

每个设备对象结构：

```json
{
  "resourceType": "ES",
  "resourceTypeName": "储能",
  "id": 1,
  "name": "ES_01",
  "parameters": [
    {
      "key": "capacity",
      "label": "电池容量",
      "value": 160.0,
      "unit": "kWh",
      "displayValue": "160.00 kWh"
    }
  ]
}
```

前端可以直接遍历 `ES / EV / TCL / PV / RL` 五个数组，使用 `parameters` 渲染参数列表。

## 5. BM4-2 单体资源能力页面

### 5.1 页面目标

展示每一台单体设备在当前时间尺度下的调节能力。

### 5.2 数据来源

五类资源单体能力：

```text
bm4/BM4Output/<time_scale>/BM4-2-single_resource_bounds/<resource_type>/<device>_bounds.json
```

示例：

```text
bm4/BM4Output/fast/BM4-2-single_resource_bounds/es/es_01_bounds.json
bm4/BM4Output/fast/BM4-2-single_resource_bounds/ev/ev_01_bounds.json
bm4/BM4Output/fast/BM4-2-single_resource_bounds/tcl/tcl_01_bounds.json
```

黑箱用户单体能力：

```text
bm4/BM4Output/<time_scale>/BM4-2-black_box_user_bounds/black_box_user_01_bounds.json
bm4/BM4Output/<time_scale>/BM4-2-black_box_user_bounds/black_box_user_02_bounds.json
```

### 5.3 展示建议

| 展示内容 | 展示方式 |
| --- | --- |
| 单体设备列表 | 左侧列表、表格、筛选器 |
| `pUp / pDown` | 折线图或上下边界带状图 |
| `eUp / eDown` | 指标卡 |

### 5.4 黑箱用户展示口径

黑箱用户只在 BM4-2 页面展示，不属于 BM4-1 参数辨识结果，也不参与 BM4-3 聚合。

| 展示内容 | 展示方式 |
| --- | --- |
| 黑箱用户列表 | `black_box_user_01`、`black_box_user_02` |
| 黑箱用户 `pUp / pDown` | 折线图或上下边界带状图 |
| 黑箱用户 `eUp / eDown` | 指标卡 |
| 估计方法说明 | “基于电表历史功率曲线的分位数包络估计” |


## 6. BM4-3 台区级同类聚合页面

### 6.1 页面目标

展示同一类资源聚合后的能力，例如储能聚合能力、光伏聚合能力、温控负荷聚合能力。

### 6.2 数据来源

```text
bm4/BM4Output/<time_scale>/BM4-3-transformer_homogeneous_bounds/*.json
```

示例：

```text
bm4/BM4Output/fast/BM4-3-transformer_homogeneous_bounds/es_transformer_bounds.json
bm4/BM4Output/fast/BM4-3-transformer_homogeneous_bounds/ev_transformer_bounds.json
bm4/BM4Output/fast/BM4-3-transformer_homogeneous_bounds/tcl_transformer_bounds.json
bm4/BM4Output/fast/BM4-3-transformer_homogeneous_bounds/pv_transformer_bounds.json
bm4/BM4Output/fast/BM4-3-transformer_homogeneous_bounds/rl_transformer_bounds.json
```

### 6.3 展示建议

| 展示内容 | 展示方式 |
| --- | --- |
| 资源类型标签 | ES、EV、TCL、PV、RL |
| 同类聚合 `pUp / pDown` | 折线图或边界带状图 |
| 同类聚合 `eUp / eDown` | 指标卡 |

## 7. BM4-3 台区级异类聚合页面

### 7.1 页面目标

展示同一节点/台区下，不同类型资源合并后的调节能力。

当前节点资源归属为：

| 节点 | 资源类型 |
| --- | --- |
| `node_7` | TCL |
| `node_8` | EV |
| `node_9` | ES、PV、RL |

### 7.2 数据来源

```text
bm4/BM4Output/<time_scale>/BM4-3-node_heterogeneous/node_7_aggregation_result.json
bm4/BM4Output/<time_scale>/BM4-3-node_heterogeneous/node_8_aggregation_result.json
bm4/BM4Output/<time_scale>/BM4-3-node_heterogeneous/node_9_aggregation_result.json
```

### 7.3 展示建议

| 展示内容 | 展示方式 |
| --- | --- |
| 节点卡片 | `node_7 / node_8 / node_9` |
| 节点资源组成 | 标签或小表格 |
| 节点 `pUp / pDown` | 折线图或边界带状图 |
| 节点 `eUp / eDown` | 指标卡 |

### 7.4 供电区1独立聚合

供电区1聚合用于无详细拓扑场景：只知道 ES、EV、TCL、PV、RL 五类资源属于同一供电区，不考虑潮流、电压和线路约束。

数据来源：

```text
bm4/BM4Output/<time_scale>/BM4-3-supply_area/supply_area_1_aggregation_result.json
```

展示建议：

| 展示内容 | 展示方式 |
| --- | --- |
| 供电区名称 | 供电区1 |
| 资源组成 | ES、EV、TCL、PV、RL |
| 供电区 `pUp / pDown` | 折线图或边界带状图 |
| 供电区 `eUp / eDown` | 指标卡 |
| 业务说明 | “面对无拓扑信息的供电区的聚合” |


## 8. BM4-3 变电站级潮流约束聚合页面

### 8.1 页面目标

展示考虑配电网拓扑、潮流、电压、线路约束后的最终调节能力。

该结果表示节点 1 根节点/变电站侧可观测调节能力。

### 8.2 数据来源

```text
bm4/BM4Output/<time_scale>/BM4-3-substation_powerflow/substation_powerflow_result.json
```

### 8.3 展示建议

| 展示内容 | 展示方式 |
| --- | --- |
| 最终 `pUp / pDown` | 主折线图或边界带状图 |
| 最终 `eUp / eDown` | 重点指标卡 |
| 根节点说明 | 文案说明“节点 1 根节点/变电站侧可观测调节能力” |



## 9. 前端实现注意事项

1. BM4-1 默认读取 `identified_core_params.json`。
2. 黑箱用户只在 BM4-2 展示，不进入 BM4-1 和 BM4-3。
3. 供电区1聚合是 BM4-3 的无拓扑独立链条，不进入变电站潮流聚合。
4. 能力类结果统一展示 `pUp / pDown / eUp / eDown` 四个字段。
5. `pUp` 必须展示为“功率上限”，`pDown` 必须展示为“功率下限”。
6. `eUp` 必须展示为“总能量上限”，`eDown` 必须展示为“总能量下限”。
7. 功率曲线建议根据时间尺度生成横轴标签。
8. 若字段数值有极小浮点误差，例如 `1e-13`，前端展示时可以按阈值处理为 `0`。
9. 前端页面不需要理解优化内部的 `F/H` 约束矩阵，只需要展示算法输出的边界结果。
10. 主页面应使用中文业务字段，尽量不出现英文变量名。
