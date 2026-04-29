# BM4 算法服务集成改造方案

本文档说明模块 4 当前为算法服务集成所做的最小兼容改造，以及后续支持真实在线参数辨识的建议方案。

改造目标分为两部分：

1. 将原先主要依赖 JSON 文件路径进行输入输出的算法入口，扩展为同时兼容 JSON 数据对象传参。
2. 支持真实环境中按单设备维护历史数据滑动窗口，基于实时采样更新参数，再按不同时间尺度计算单设备可调节能力并聚合。

## 1. 当前文件式流程

当前主流程入口仍然是：

```bash
python BM4Pipeline.py --time-scale all
```

原流程没有被移除，也没有改变调用方式：

```text
mock 历史数据
  -> 参数识别
  -> 生成 input/*.json
  -> 同质聚合
  -> 单设备边界计算
  -> 台区同类聚合
  -> 馈线异类聚合
  -> 变电站潮流约束聚合
  -> 写入 BM4Output/*
```

当前文件式流程仍然读写以下目录：

- `ParamIdentificationOutput/mock_histories.json`
- `ParamIdentificationOutput/identified_params.json`
- `input/*.json`
- `HomoAggOutput/*.json`
- `HeterAggOutput/*.json`
- `PFinput/*.json`
- `PFoutput/*.json`
- `BM4Output/*`

本次兼容改造后，原有入口继续可用：

- `HomogeneousAgg.run_homogeneous_aggregation(inputFilePath, outputFilePath)`
- `HeterogeneousAgg.run_heterogeneous_aggregation(config_path)`
- `PFAgg.main_with_config(config_file)`
- `BM4Pipeline.run_bm4_minimal_loop(time_scale)`

因此，算法团队原来的运行方式和文件交付方式不受影响。

## 2. JSON 数据兼容改造

### 2.1 改造原则

本次改造采用“旁路兼容”方式：

- 不删除原有文件路径入口。
- 不改变原有输出 JSON 格式。
- 新增纯数据入口，输入是 Python `dict` 或由 JSON 反序列化得到的数据对象。
- 纯数据入口直接返回 JSON 可序列化的结果对象。
- 测试代码或算法服务负责从 JSON 文件、HTTP 请求体、消息队列或数据库读取数据，再调用纯数据入口。

这样可以避免算法服务集成时必须通过临时文件交换数据。

### 2.2 新增入口

#### 同质聚合

文件：

```text
HomogeneousAgg.py
```

新增入口：

```python
run_homogeneous_aggregation_data(config)
```

输入：

```python
{
    "description": "...",
    "resource_type": "ES" | "EV" | "TCL" | "PV" | "RL",
    "location": "node_7",
    "global": {...},
    "es_list": [...]
}
```

输出：

```python
{
    "description": "HomogeneousAggregationResult",
    "resource_type": "ES",
    "location": "node_7",
    "global": {...},
    "FHResults": {
        "F": [...],
        "H": [...]
    }
}
```

EV 类型仍然输出 `EVResults`，与原文件输出保持一致。

#### 异质聚合

文件：

```text
HeterogeneousAgg.py
```

新增入口：

```python
run_heterogeneous_aggregation_data(config, resource_results)
```

输入：

```python
config = {
    "output": {
        "location": "feeder_1",
        "description": "..."
    },
    "soc_constraint": {
        "flag": false,
        "epsilon": 0.0065,
        "lcdl_file": null
    },
    "solver": {
        "name": "ECOS_BB",
        "verbose": false
    }
}

resource_results = [
    homogeneous_result_1,
    homogeneous_result_2
]
```

输出：

```python
{
    "description": "...",
    "resource_type": "mix",
    "location": "feeder_1",
    "global": {...},
    "mixResults": {
        "pUp": [...],
        "pDown": [...],
        "eUp": 0.0,
        "eDown": 0.0,
        "containedResources": [...]
    }
}
```

#### 潮流约束聚合

文件：

```text
PFAgg.py
```

新增入口：

```python
run_powerflow_aggregation_data(config, network_data, node_resource_results=None)
```

输入：

```python
config = {
    "description": "...",
    "q_ratio": 0.1,
    "soc_constraint": {
        "flag": false
    },
    "node_resources": [
        {
            "bus": 9,
            "resource": feeder_result,
            "is_generator": false
        }
    ]
}

network_data = {
    "pwscId": "...",
    "Ub": 10.0,
    "Sb": 10.0,
    "dim": 24,
    "deltaT": 1.0,
    "LineData": [...],
    "NodeData": [...]
}
```

输出：

```python
{
    "description": "...",
    "resource_type": "powerflow_aggregation",
    "global": {...},
    "aggregationResults": {
        "pUp": [...],
        "pDown": [...],
        "eUp": 0.0,
        "eDown": 0.0
    },
    "baseline": {
        "p_load": [...]
    }
}
```

潮流聚合要求 `network_data.global/dim` 对应的 `dim` 与资源聚合结果中的 `global.dim` 一致，否则优化变量维度不匹配。

### 2.3 统一 JSON 适配器

文件：

```text
BM4JsonAdapter.py
```

新增统一入口：

```python
run_bm4_json(payload)
```

也支持命令行测试：

```bash
python BM4JsonAdapter.py --input input_payload.json --output output_result.json
```

同质聚合 payload：

```json
{
  "algorithm": "homogeneous",
  "config": {
    "description": "HomogeneousAggregation from BM4-1 identification",
    "resource_type": "RL",
    "location": "node_9",
    "global": {
      "dim": 24,
      "deltaT": 1.0,
      "tNow": 10,
      "RLNum": 1
    },
    "rl_list": []
  }
}
```

异质聚合 payload：

```json
{
  "algorithm": "heterogeneous",
  "config": {
    "output": {
      "location": "feeder_1",
      "description": "feeder aggregation"
    },
    "soc_constraint": {
      "flag": false
    },
    "solver": {
      "name": "ECOS_BB",
      "verbose": false
    }
  },
  "resources": []
}
```

潮流聚合 payload：

```json
{
  "algorithm": "powerflow",
  "config": {
    "description": "powerflow aggregation",
    "q_ratio": 0.1,
    "soc_constraint": {
      "flag": false
    },
    "node_resources": [
      {
        "bus": 9,
        "resource": {},
        "is_generator": false
      }
    ]
  },
  "network": {}
}
```

### 2.4 已验证内容

已执行以下验证：

```bash
python3 -m py_compile HomogeneousAgg.py HeterogeneousAgg.py PFAgg.py BM4JsonAdapter.py
```

并用临时 JSON payload 验证：

- 同质聚合 JSON 数据输入、JSON 文件输出正常。
- 异质聚合 JSON 数据输入、JSON 文件输出正常。
- 潮流约束聚合 JSON 数据输入、JSON 文件输出正常。
- 原始 `python BM4Pipeline.py --time-scale all` 流程仍可正常运行。

运行中如出现以下提示：

```text
GUROBI unavailable, fallback to open-source solver: The solver GUROBI is not installed.
```

表示当前环境未安装 GUROBI，代码已回退到开源求解器。只要后续状态为 `optimal` 或结果文件正常生成，该提示不影响流程。

## 3. 当前参数识别历史数据

当前参数识别历史数据来自 mock 生成器：

```text
ParamIdentification/mock_data.py
```

入口：

```python
build_mock_histories(seed=42, n=48, delta_t=0.5)
```

其中：

- `n=48` 表示 48 个历史点。
- `delta_t=0.5` 表示 0.5 小时，即 30 分钟粒度。
- 当前 mock 中 `ES`、`EV`、`TCL`、`PV`、`RL` 都使用同一套时间粒度。

流水线中调用位置：

```python
histories = build_mock_histories()
identified = identify_all(histories, dim=3)
```

输出：

```text
ParamIdentificationOutput/mock_histories.json
ParamIdentificationOutput/identified_params.json
```

当前 mock 只用于演示端到端流程，不代表真实系统必须使用 30 分钟粒度。

## 4. 在线辨识扩展方案

### 4.1 兼容原则

在线辨识能力应作为增量扩展层实现，不替换当前离线批处理链路。

需要同时保留两条链路：

```text
离线批处理链路：
build_mock_histories
  -> identify_all
  -> build_existing_algorithm_configs
  -> BM4Pipeline
  -> BM4Output
```

```text
在线单设备链路：
单设备实时采样点
  -> 单设备历史窗口更新
  -> 单设备参数辨识
  -> 单设备算法配置生成
  -> 单设备可调节能力计算
  -> 聚合服务按台区/馈线/变电站汇总
```

因此，建议遵循以下原则：

- 不修改 `build_mock_histories()` 的默认行为。
- 不修改 `identify_all(histories, dim=3)` 的输入输出结构。
- 不修改 `BM4Pipeline.py --time-scale all` 的文件式批处理流程。
- 新增在线模块，例如 `ParamIdentification/online.py`，负责实时样本追加、窗口裁剪、单设备识别和单设备能力计算。
- 在线链路复用现有单设备识别函数和 JSON 数据聚合入口，避免重写核心算法。
- 离线链路继续用于算法团队本地验证、批量回放、基准结果生成和端到端回归测试。

### 4.2 方案判断

真实环境中，按设备独立维护历史数据并独立辨识参数是合理方案：

```text
当前采样点
  -> 校验时间戳、单位、物理范围
  -> 追加到该设备历史窗口
  -> 超过窗口长度后删除最旧样本
  -> 基于窗口重新辨识设备参数
  -> 对辨识参数做物理裁剪
  -> 结合当前状态和预测数据计算未来可调节能力
```

该方案属于滑动窗口在线辨识。但要满足物理约束，不能只是机械拼接数组，还需要数据校验、状态约束、参数裁剪和异常数据处理。

### 4.3 当前代码可复用能力

参数识别函数本身已经是单设备函数：

```python
identify_storage_like(item, delta_t)
identify_tcl(item, delta_t)
identify_pv(item, dim)
identify_rl(item)
```

批量入口 `identify_all(histories, dim=3)` 只是对设备列表循环调用这些单设备函数：

```python
"ES": [identify_storage_like(item, delta_t) for item in histories["ES"]]
"TCL": [identify_tcl(item, delta_t) for item in histories["TCL"]]
```

因此，在线方案不需要重写识别算法。建议新增单设备入口时，内部仍然调用这些现有函数。

当前 `BM4Pipeline.py` 中已经有单设备能力计算逻辑：

```python
single_config = _single_device_config(config, item)
run_homogeneous_aggregation(single_input, single_homo)
run_heterogeneous_aggregation(single_heter_config)
```

新增在线链路时，可以把这段文件式逻辑改造成纯数据函数复用：

```python
single_homo = run_homogeneous_aggregation_data(single_config)
single_bounds = run_heterogeneous_aggregation_data(heter_config, [single_homo])
```

这样在线链路不需要产生临时输入输出文件，离线链路仍然保留现有文件流程。

### 4.4 建议新增的数据结构

建议真实系统按设备维护历史窗口，不改变当前 `histories` 批量结构：

```json
{
  "resource_type": "ES",
  "device_id": "ES_01",
  "meta": {
    "max_points": 288,
    "sample_interval_seconds": 300
  },
  "samples": [
    {
      "ts": "2026-04-28T10:00:00+08:00",
      "power": 12.3,
      "soc": 0.52
    }
  ],
  "profile": {
    "capacity": 40.0,
    "p_charge_limit": 20.0,
    "p_discharge_limit": 20.0
  }
}
```

不同资源需要的样本字段不同：

| 资源 | 推荐历史字段 |
| --- | --- |
| ES | `ts`、`power`、`soc`、可选 `voltage/current/status` |
| EV | `ts`、`power`、`soc`、`tArrive`、`tLeave`、`xExp` |
| TCL | `ts`、`power`、`indoor_temp`、`outdoor_temp`、开关状态 |
| PV | `ts`、`power`、可选 `irradiance`、`temperature` |
| RL | `ts`、`power`、可选 `baseline`、`contract_limit` |

在线数据结构与当前 `ParamIdentificationOutput/mock_histories.json` 可以并存。离线批处理继续使用当前批量结构，在线服务使用单设备结构。

### 4.5 建议新增模块和函数

已新增独立模块：

```text
ParamIdentification/online.py
```

核心函数：

```python
append_device_sample(history, sample, max_points)
validate_device_sample(resource_type, sample, last_sample=None, profile=None)
identify_single_device(resource_type, history, time_context=None)
build_single_device_algorithm_config(resource_type, identified_param, time_context)
run_single_device_capability(resource_type, history, time_context)
```

职责划分：

- `validate_device_sample`：只做单点和相邻点校验，不改变历史数据。
- `append_device_sample`：调用校验函数，追加实时采样点，超出窗口长度后删除最旧样本。
- `identify_single_device`：把单设备历史窗口转换成现有识别函数需要的 `item` 格式，并调用现有单设备识别函数。
- `build_single_device_algorithm_config`：把单设备识别参数转换成现有同质聚合算法输入结构。
- `run_single_device_capability`：调用 `run_homogeneous_aggregation_data` 和 `run_heterogeneous_aggregation_data`，返回单设备 `mixResults`。

建议不要把这些函数塞进 `BM4Pipeline.py`。`BM4Pipeline.py` 保持离线批处理入口，在线链路由新模块和服务层调用。

### 4.6 与离线批处理的兼容方式

在线扩展后，离线批处理仍然按当前方式运行：

```python
histories = build_mock_histories()
identified = identify_all(histories, dim=3)
summary = run_bm4_for_time_scale(time_scale, identified)
```

在线服务不直接调用 `identify_all`，而是按单设备调用：

```python
history = append_device_sample(history, sample, max_points=288)
identified_param = identify_single_device(resource_type, history, time_context)
single_config = build_single_device_algorithm_config(resource_type, identified_param, time_context)
single_homo = run_homogeneous_aggregation_data(single_config)
single_bounds = run_heterogeneous_aggregation_data(heter_config, [single_homo])
```

两条链路共享底层识别函数和聚合算法，但入口、数据存储和运行节奏不同：

| 能力 | 离线批处理 | 在线单设备 |
| --- | --- | --- |
| 历史数据来源 | `build_mock_histories()` 或批量历史文件 | 实时采样点 + 单设备历史窗口 |
| 识别入口 | `identify_all()` | `identify_single_device()` |
| 能力计算入口 | `BM4Pipeline.py` | `run_single_device_capability()` |
| 数据交换 | 文件为主 | JSON 数据对象为主 |
| 运行目的 | 回归测试、批量计算、演示闭环 | 实时/准实时设备能力更新 |

### 4.7 物理约束与数据校验

实时拼接历史数据前必须做校验。

ES/EV：

- `0 <= soc <= 1`
- `power` 不超过设备额定充放电功率。
- SOC 变化方向应与功率符号大体一致。
- 充放电效率必须满足 `0 < eta <= 1`。
- `0 <= xDown < xUp <= 1`。

TCL：

- 室内温度和室外温度应在合理范围内。
- 热阻、热容必须为正。
- 舒适温度上下界必须满足 `xDown < xUp`。
- 温度不能出现明显不合理跳变。

PV：

- `0 <= power <= 装机容量或逆变器容量`。
- 夜间出力应接近 0。
- 未来能力计算应结合辐照度或功率预测。

RL：

- 负荷功率非负。
- 可中断能力不能超过当前负荷或合同容量。
- 下界不能低于安全生产或业务约束下限。

通用约束：

- 时间戳必须递增。
- 单位必须统一。
- 缺失值、重复点、异常跳变需要过滤或降权。
- 识别参数需要裁剪到物理合理范围。

在线模块建议采用“拒绝明显错误数据、标记可疑数据、保留原始样本”的策略：

- 明显违反物理约束的数据不进入识别窗口。
- 可疑但不确定的数据可以进入原始样本存储，但不参与本轮参数识别。
- 参数识别失败时，应保留上一轮有效参数，而不是输出空结果。
- 历史窗口不足最小样本数量时，应返回“数据不足”状态，或使用设备档案默认参数。

### 4.8 采样粒度建议

当前 mock 使用 30 分钟粒度，对演示日前/日内流程可以接受，但对实时和快速能力计算偏粗。

建议真实系统按业务尺度设置采样粒度：

| 场景 | 建议粒度 |
| --- | --- |
| 实时能力，未来 1 分钟 | 1 秒到 5 秒，或至少 10 秒级 |
| 快速能力，未来 30 分钟 | 1 分钟到 5 分钟 |
| 日内能力，未来 2 小时 | 5 分钟到 15 分钟 |
| 日前能力，未来 24 小时 | 15 分钟到 1 小时 |

不同资源可以使用不同历史采样粒度，但进入同一次聚合计算时，最终输出的 `dim` 和 `deltaT` 必须统一到目标时间尺度。

建议在线服务不要强制所有设备使用同一个历史采样粒度，而是在单设备识别时根据样本时间戳或设备级 `sample_interval_seconds` 计算 `delta_t`。

### 4.9 在线流程建议

建议在线服务分成两层：

```text
设备在线辨识服务
  -> 维护单设备历史窗口
  -> 输出单设备识别参数和单设备能力

资源聚合服务
  -> 接收多个单设备能力结果
  -> 做台区、馈线、变电站聚合
```

单设备更新流程：

```text
接收实时采样点
  -> append_device_sample
  -> identify_single_device
  -> build_single_device_algorithm_config
  -> run_homogeneous_aggregation_data
  -> run_heterogeneous_aggregation_data
  -> 返回单设备 mixResults
```

聚合流程：

```text
收集同一台区/馈线/节点下的单设备结果
  -> run_heterogeneous_aggregation_data
  -> run_powerflow_aggregation_data
  -> 返回聚合后 pUp/pDown/eUp/eDown
```

为了不影响离线批处理，在线服务建议只读取当前算法模块，不写入 `input/`、`HomoAggOutput/`、`HeterAggOutput/`、`PFoutput/` 等离线输出目录。需要留痕时，应写入在线服务自己的结果表或在线输出目录。

## 5. 建议实施步骤

### 阶段 1：保持现状并使用 JSON 数据入口

目标：

- 算法服务不再依赖临时 JSON 文件交换。
- 原文件式流程继续保留，方便算法团队本地测试。

已完成：

- 新增 JSON 数据入口。
- 新增 `BM4JsonAdapter.py`。
- 原 `BM4Pipeline.py --time-scale all` 流程兼容。

### 阶段 2：新增在线单设备模块

目标：

- 在不修改 `identify_all()` 和 `BM4Pipeline.py` 的前提下，支持单设备独立识别和单设备能力计算。
- 在线模块作为新增入口存在，离线批处理继续使用原有入口。

建议新增：

```python
append_device_sample(history, sample, max_points)
validate_device_sample(resource_type, sample, last_sample, profile)
identify_single_device(resource_type, history, time_context)
run_single_device_capability(resource_type, history, time_context)
```

建议放置：

```text
ParamIdentification/online.py
```

不建议改动：

```text
ParamIdentification/mock_data.py
ParamIdentification/identifiers.py 的 identify_all()
BM4Pipeline.py 的离线批处理流程
```

### 阶段 3：新增在线历史窗口存储

目标：

- 支持实时采集数据追加。
- 支持最大样本数量控制。
- 支持异常数据过滤。
- 支持参数识别失败时回退到上一轮有效参数。

建议新增：

```python
load_device_history(resource_type, device_id)
save_device_history(resource_type, device_id, history)
load_last_valid_params(resource_type, device_id)
save_last_valid_params(resource_type, device_id, params)
```

这些存储函数由在线服务实现即可，不要求写入当前离线输出目录。

### 阶段 4：接入真实数据源

目标：

- 从接口、数据库、消息队列或实时采集系统获取单设备采样点。
- 用真实设备档案替代 mock 中的额定容量和边界假设。

需要明确：

- 每类设备的采样字段。
- 单位和符号约定。
- 采样频率。
- 历史窗口长度。
- 异常数据处理规则。
- 设备档案参数和在线识别参数的优先级。

## 6. 结论

当前已完成的 JSON 数据兼容改造可以满足算法服务集成时“不通过文件交换数据”的要求，同时不影响原有文件式算法流程。

后续如果要支持真实在线辨识，建议新增在线单设备模块、在线历史窗口存储和单设备能力计算入口。现有识别函数已经具备单设备基础，现有聚合流程也已经支持单设备能力计算，因此应在现有代码外层增加在线数据管理和适配层，而不是替换 `build_mock_histories()`、`identify_all()` 或 `BM4Pipeline.py`。

最终形态应是：

```text
离线批处理：继续服务算法验证、批量回放和端到端回归。
在线单设备：服务实时采样、滑动窗口辨识和单设备能力更新。
聚合计算：两条链路都复用同一套 JSON 数据聚合入口和核心优化算法。
```
