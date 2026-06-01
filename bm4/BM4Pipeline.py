import argparse
from copy import deepcopy
from datetime import datetime, timedelta
import math
from pathlib import Path
import shutil

from BlackBoxUserCapability import build_black_box_user_bounds
from HomogeneousAgg import run_homogeneous_aggregation
from HeterogeneousAgg import derive_feasible_lcdl_from_file, run_heterogeneous_aggregation
from PFAgg import main_with_config
from ParamIdentification.common import read_json, write_json
from ParamIdentification.config_adapter import build_existing_algorithm_configs
from ParamIdentification.identifiers import identify_all
from ParamIdentification.mock_data import build_mock_histories


ROOT = Path(__file__).resolve().parent

NODE_RESOURCE_TYPES = {
    7: ["TCL"],
    8: ["EV"],
    9: ["ES", "PV", "RL"],
}

SOC_EPSILON = 0.0065
SOC_ABSOLUTE_TOLERANCE = 1e-5

TIME_SCALES = {
    "realtime": {
        "name": "实时",
        "horizon": "未来1分钟",
        "horizonSeconds": 60,
        "step": "5秒",
        "stepSeconds": 5,
        "dim": 12,
        "deltaT": 5 / 3600,
    },
    "fast": {
        "name": "快速",
        "horizon": "未来30分钟",
        "horizonSeconds": 30 * 60,
        "step": "5分钟",
        "stepSeconds": 5 * 60,
        "dim": 6,
        "deltaT": 5 / 60,
    },
    "intraday": {
        "name": "日内",
        "horizon": "未来2小时",
        "horizonSeconds": 2 * 3600,
        "step": "15分钟",
        "stepSeconds": 15 * 60,
        "dim": 8,
        "deltaT": 15 / 60,
    },
    "dayahead": {
        "name": "日前",
        "horizon": "未来24小时",
        "horizonSeconds": 24 * 3600,
        "step": "1小时",
        "stepSeconds": 3600,
        "dim": 24,
        "deltaT": 1.0,
    },
}


def _rel(path):
    return str(path.relative_to(ROOT)).replace("\\", "/")


def _single_device_config(config, item):
    resource_type = config["resource_type"]
    single_config = {
        "description": f"SingleDeviceFeasibleDomain from BM4-1 identification: {item.get('name', item.get('id'))}",
        "resource_type": resource_type,
        "location": config.get("location", "node_1"),
        "global": dict(config["global"]),
    }

    if resource_type == "ES":
        single_config["global"]["ESNum"] = 1
        single_config["es_list"] = [item]
    elif resource_type == "EV":
        single_config["global"]["EVNum"] = 1
        single_config["ev_list"] = [item]
    elif resource_type == "TCL":
        single_config["global"]["TCLNum"] = 1
        single_config["tcl_list"] = [item]
    elif resource_type == "PV":
        single_config["global"]["PVNum"] = 1
        single_config["pv_list"] = [item]
    elif resource_type == "RL":
        single_config["global"]["RLNum"] = 1
        single_config["rl_list"] = [item]
    else:
        raise ValueError(f"Unsupported single-device resource type: {resource_type}")

    return single_config


def _resource_items(config):
    resource_type = config["resource_type"]
    key_by_type = {
        "ES": "es_list",
        "EV": "ev_list",
        "TCL": "tcl_list",
        "PV": "pv_list",
        "RL": "rl_list",
    }
    return config[key_by_type[resource_type]]


def _time_context(time_scale_key):
    scale = TIME_SCALES[time_scale_key]
    return {
        **scale,
        "key": time_scale_key,
        "deltaTUnit": "hour",
        "tNow": 10,
        "tNowHour": 10.0,
        "evTNow": "2024-03-28T10:00:00",
    }


def _scale_dir(time_scale_key):
    return ROOT / "BM4Output" / time_scale_key


def _copy_selected_configs_to_legacy_input(configs):
    for filename, data in configs.items():
        write_json(ROOT / "input" / filename, data)


def _horizontal_lcdl(dim):
    return [1.0 / dim] * dim


def _pv_lcdl(time_context):
    dim = int(time_context["dim"])
    delta_t = float(time_context["deltaT"])
    t_now_hour = float(time_context.get("tNowHour", time_context["tNow"]))
    profile = []
    for i in range(dim):
        hour = (t_now_hour + i * delta_t) % 24.0
        profile.append(max(0.0, math.sin((hour - 6.0) / 12.0 * math.pi)))
    if sum(profile) <= 1e-9:
        return _horizontal_lcdl(dim)
    total = sum(profile)
    return [float(value / total) for value in profile]


def _ev_lcdl(time_context, items):
    dim = int(time_context["dim"])
    delta_t = float(time_context["deltaT"])
    t_now = datetime.fromisoformat(time_context["evTNow"])
    profile = [0.0] * dim
    for item in items or []:
        arrive = datetime.fromisoformat(item["tArrive"])
        leave = datetime.fromisoformat(item["tLeave"])
        for i in range(dim):
            moment = t_now + timedelta(hours=i * delta_t)
            if arrive <= moment < leave:
                profile[i] += 1.0
    if sum(profile) <= 1e-9:
        return _horizontal_lcdl(dim)
    total = sum(profile)
    return [float(value / total) for value in profile]


def _lcdl_for_resource(time_scale_key, time_context, resource_type=None, items=None):
    dim = int(time_context["dim"])
    if time_scale_key != "dayahead":
        return _horizontal_lcdl(dim), "horizontal"
    if resource_type == "PV":
        return _pv_lcdl(time_context), "pv_dayahead"
    if resource_type == "EV":
        return _ev_lcdl(time_context, items), "ev_dayahead"
    return _horizontal_lcdl(dim), "horizontal"


def _soc_constraint(
    time_scale_key,
    time_context,
    resource_type=None,
    items=None,
    lcdl_override=None,
    lcdl_type_override=None,
):
    if lcdl_override is None:
        lcdl, lcdl_type = _lcdl_for_resource(time_scale_key, time_context, resource_type, items)
    else:
        lcdl = lcdl_override
        lcdl_type = lcdl_type_override or "derived"
    return {
        "flag": True,
        "epsilon": SOC_EPSILON,
        "absolute_tolerance": SOC_ABSOLUTE_TOLERANCE,
        "lcdl": lcdl,
        "lcdl_type": lcdl_type,
        "rhs": "epsilon * abs(e) + absolute_tolerance",
    }


def _fit_node_data_to_time_scale(base_network, time_context):
    network = deepcopy(base_network)
    dim = int(time_context["dim"])
    delta_t = float(time_context["deltaT"])
    t_now = float(time_context["tNow"])
    source_moments = base_network["NodeData"]
    node_data = []

    for i in range(dim):
        source = deepcopy(source_moments[min(i, len(source_moments) - 1)])
        source["t"] = t_now + i * delta_t
        node_data.append(source)

    network["dim"] = dim
    network["deltaT"] = delta_t
    network["tNow"] = t_now
    network["NodeData"] = node_data
    return network


def _write_time_scale_powerflow_input(time_scale_key, time_context):
    base_network = read_json(ROOT / "PFinput" / "powerflow.json")
    network = _fit_node_data_to_time_scale(base_network, time_context)
    network_file = _scale_dir(time_scale_key) / "PFinput" / "powerflow.json"
    write_json(network_file, network)
    return network_file


def _summary_for_scale(
    time_scale_key,
    time_context,
    configs,
    single_resource_bounds,
    black_box_user_bounds,
    transformer_bounds,
    node_heterogeneous_results,
    supply_area_results,
    paths,
):
    return {
        "timeScale": {
            "key": time_scale_key,
            "name": time_context["name"],
            "horizon": time_context["horizon"],
            "horizonSeconds": time_context["horizonSeconds"],
            "step": time_context["step"],
            "stepSeconds": time_context["stepSeconds"],
            "dim": time_context["dim"],
            "deltaT": time_context["deltaT"],
            "deltaTUnit": "hour",
        },
        "BM4-1": {
            "role": "参数在线辨识：基于历史运行数据识别资源模型参数，不随 BM4-2/BM4-3 时间尺度重复辨识",
            "mockHistories": "ParamIdentificationOutput/mock_histories.json",
            "identifiedParams": "ParamIdentificationOutput/identified_params.json",
            "identifiedCoreParams": "ParamIdentificationOutput/identified_core_params.json",
            "generatedConfigs": [_rel(paths["input_dir"] / name) for name in configs],
        },
        "BM4-2": {
            "singleResourceBoundsDirectory": _rel(paths["bm42_dir"]),
            "blackBoxUserBoundsDirectory": _rel(paths["black_box_user_dir"]),
            "representation": "每个单体设备各输出一份 mixResults.pUp / pDown / eUp / eDown",
            "meaning": "单体资源/单个设备在所选时间尺度下的有功功率上下界和给定时段内有功能量上下界",
            "outputs": single_resource_bounds,
            "blackBoxUserOutputs": black_box_user_bounds,
            "blackBoxUserMeaning": "黑箱用户仅基于电表历史功率曲线估计单体功率/总能量上下界，只供 BM4-2 前端展示；不纳入 BM4-1 参数辨识，也不参与 BM4-3 聚合",
        },
        "businessCaliber": {
            "powerSignConvention": "正值表示资源从电网消耗有功功率；负值表示资源向电网给出有功功率",
            "pUp": "逐时段有功功率上界，单位通常为 kW",
            "pDown": "逐时段有功功率下界，单位通常为 kW",
            "powerBoundary": "任一时段满足 pDown[t] <= p[t] <= pUp[t]",
            "eUp": "总能量上限，单位通常为 kWh",
            "eDown": "总能量下限，单位通常为 kWh",
            "socConstraint": "LCDL/SOC 形状约束使用 ||A @ P|| <= epsilon * abs(e) + absolute_tolerance，避免PV等负功率资源因右端为负而无解，并处理零能量附近的数值残差",
            "document": "BM4业务口径说明.md",
        },
        "BM4-3": {
            "台区级同类聚合": {
                "outputDirectory": _rel(paths["transformer_dir"]),
                "powerBoundsDirectory": _rel(paths["transformer_bounds_dir"]),
                "representation": "每类资源输出 F/H 可行域约束矩阵，表达 F * U <= H",
                "powerBoundsRepresentation": "每类资源额外输出 mixResults.pUp / pDown / eUp / eDown",
                "meaning": "同一台区内同类型资源在所选时间尺度下的聚合可调节可行域；功率上下界结果由对应 F/H 结果转换得到，便于后续直接调用",
                "powerBoundsOutputs": transformer_bounds,
            },
            "台区级异类聚合": {
                "outputDirectory": _rel(paths["node_heter_dir"]),
                "representation": "mixResults.pUp / mixResults.pDown / eUp / eDown",
                "meaning": "按节点/台区归属做异类资源聚合，不跨节点合并；不考虑配网拓扑、电压、线路潮流等网络约束",
                "nodeResourceMapping": {f"node_{bus}": types for bus, types in NODE_RESOURCE_TYPES.items()},
                "outputs": node_heterogeneous_results,
            },
            "供电区级异类聚合": {
                "outputDirectory": _rel(paths["supply_area_dir"]),
                "representation": "mixResults.pUp / mixResults.pDown / eUp / eDown",
                "meaning": "在未知详细配网拓扑、只知道资源属于供电区1的情况下，将 ES、EV、TCL、PV、RL 五类资源做整体异类聚合；不考虑潮流、电压和线路约束，也不包含黑箱用户",
                "supplyAreaResourceMapping": {"supply_area_1": ["ES", "EV", "TCL", "PV", "RL"]},
                "outputs": supply_area_results,
            },
            "变电站级拓扑潮流聚合": {
                "output": _rel(paths["substation_result"]),
                "representation": "aggregationResults.pUp / pDown / eUp / eDown",
                "meaning": "在配电网拓扑、电压和线路潮流约束下，对各节点/台区异类聚合能力进行安全校核与边界裁剪，结果表示节点1（根节点/变电站侧）可观测调节能力",
            },
        },
        "resourceMapping": {
            "储能类资源": "ES",
            "充换电负荷": "EV",
            "温控负荷": "TCL",
            "分布式光伏": "PV",
            "可中断负荷": "RL",
        },
    }


def run_bm4_for_time_scale(time_scale_key, identified):
    time_context = _time_context(time_scale_key)
    output_root = _scale_dir(time_scale_key)
    if output_root.exists():
        shutil.rmtree(output_root)
    output_root.mkdir(parents=True)

    configs = build_existing_algorithm_configs(identified, time_context=time_context)
    configs_by_resource_type = {data["resource_type"]: data for data in configs.values()}
    input_dir = output_root / "input"
    for filename, data in configs.items():
        write_json(input_dir / filename, data)
    _copy_selected_configs_to_legacy_input(configs)

    homo_dir = output_root / "HomoAggOutput"
    resource_outputs = {}
    for filename, data in configs.items():
        resource_type = data["resource_type"].lower()
        output = homo_dir / f"homogeneous_aggregation_result_{resource_type}.json"
        run_homogeneous_aggregation(_rel(input_dir / filename), _rel(output))
        resource_outputs[data["resource_type"]] = output

    derived_lcdl_cache = {}

    def soc_constraint_for_output(resource_type, source, items=None):
        if time_scale_key == "dayahead" and resource_type in {"EV", "PV"}:
            cache_key = str(source)
            if cache_key not in derived_lcdl_cache:
                derived_lcdl_cache[cache_key] = derive_feasible_lcdl_from_file(cache_key)
            return _soc_constraint(
                time_scale_key,
                time_context,
                resource_type,
                items,
                lcdl_override=derived_lcdl_cache[cache_key],
                lcdl_type_override=f"{resource_type.lower()}_dayahead_feasible",
            )
        return _soc_constraint(time_scale_key, time_context, resource_type, items)

    transformer_dir = output_root / "BM4-3-transformer_homogeneous"
    transformer_dir.mkdir(parents=True)
    for source in resource_outputs.values():
        shutil.copy2(source, transformer_dir / source.name)

    transformer_bounds_dir = output_root / "BM4-3-transformer_homogeneous_bounds"
    transformer_bounds_dir.mkdir(parents=True)
    transformer_bounds = []
    for resource_type, source in resource_outputs.items():
        bound_output = transformer_bounds_dir / f"{resource_type.lower()}_transformer_bounds.json"
        heter_cfg = {
            "input": {"directory": _rel(transformer_dir), "pattern": source.name},
            "output": {
                "filepath": _rel(bound_output),
                "location": f"transformer_1_{resource_type}",
                "description": f"BM4-3 台区级同类资源功率上下界（{time_context['name']}尺度）: {resource_type}",
            },
            "global": {"dim": None, "deltaT": None, "tNow": None},
            "soc_constraint": soc_constraint_for_output(
                resource_type,
                source,
                _resource_items(configs_by_resource_type[resource_type]),
            ),
            "solver": {"name": "ECOS_BB", "verbose": False},
        }
        cfg_path = output_root / "HeterAggInput" / "transformer_bounds" / f"{resource_type.lower()}_bounds_config.json"
        write_json(cfg_path, heter_cfg)
        run_heterogeneous_aggregation(_rel(cfg_path))
        transformer_bounds.append(_rel(bound_output))

    bm42_dir = output_root / "BM4-2-single_resource_bounds"
    bm42_dir.mkdir(parents=True)
    bm42_homo_dir = output_root / "_bm42_single_homogeneous"
    single_resource_bounds = []

    for config in configs.values():
        resource_type = config["resource_type"]
        for item in _resource_items(config):
            device_name = item.get("name", f"{resource_type}_{item.get('id', 'unknown')}")
            safe_device_name = str(device_name).lower()
            single_config = _single_device_config(config, item)
            single_input = output_root / "_bm42_single_inputs" / resource_type.lower() / f"{safe_device_name}.json"
            single_homo = bm42_homo_dir / resource_type.lower() / f"homogeneous_aggregation_result_{safe_device_name}.json"
            write_json(single_input, single_config)
            run_homogeneous_aggregation(_rel(single_input), _rel(single_homo))

            single_dir = output_root / f"_bm42_single_{safe_device_name}"
            single_dir.mkdir(parents=True)
            shutil.copy2(single_homo, single_dir / single_homo.name)

            bound_output = bm42_dir / resource_type.lower() / f"{safe_device_name}_bounds.json"
            heter_cfg = {
                "input": {"directory": _rel(single_dir), "pattern": "*.json"},
                "output": {
                    "filepath": _rel(bound_output),
                    "location": device_name,
                    "description": f"BM4-2 单体资源调节能力计算（{time_context['name']}尺度）: {device_name}",
                },
                "global": {"dim": None, "deltaT": None, "tNow": None},
                "soc_constraint": soc_constraint_for_output(resource_type, single_homo, [item]),
                "solver": {"name": "ECOS_BB", "verbose": False},
            }
            cfg_path = output_root / "_bm42_single_heter_configs" / f"{safe_device_name}.json"
            write_json(cfg_path, heter_cfg)
            run_heterogeneous_aggregation(_rel(cfg_path))
            single_resource_bounds.append(_rel(bound_output))

    black_box_user_dir = output_root / "BM4-2-black_box_user_bounds"
    black_box_user_dir.mkdir(parents=True)
    black_box_user_bounds = []
    for result in build_black_box_user_bounds(time_context):
        user_id = result["blackBoxUser"]["id"]
        output = black_box_user_dir / f"{user_id}_bounds.json"
        write_json(output, result)
        black_box_user_bounds.append(_rel(output))

    supply_area_dir = output_root / "BM4-3-supply_area"
    supply_area_dir.mkdir(parents=True)
    supply_area_input_dir = output_root / "_supply_area_inputs" / "supply_area_1"
    supply_area_input_dir.mkdir(parents=True)
    supply_area_resource_types = ["ES", "EV", "TCL", "PV", "RL"]
    for resource_type in supply_area_resource_types:
        shutil.copy2(resource_outputs[resource_type], supply_area_input_dir / resource_outputs[resource_type].name)

    supply_area_result = supply_area_dir / "supply_area_1_aggregation_result.json"
    supply_area_cfg = {
        "input": {"directory": _rel(supply_area_input_dir), "pattern": "*.json"},
        "output": {
            "filepath": _rel(supply_area_result),
            "location": "supply_area_1",
            "description": f"BM4-3 供电区1异类资源聚合能力评估（{time_context['name']}尺度，不考虑潮流、电压和线路约束）",
        },
        "global": {"dim": None, "deltaT": None, "tNow": None},
        "soc_constraint": _soc_constraint(time_scale_key, time_context),
        "solver": {"name": "ECOS_BB", "verbose": False},
    }
    supply_area_cfg_path = output_root / "HeterAggInput" / "supply_area" / "supply_area_1_heter_config.json"
    write_json(supply_area_cfg_path, supply_area_cfg)
    run_heterogeneous_aggregation(_rel(supply_area_cfg_path))
    supply_area_results = [{
        "supplyArea": "supply_area_1",
        "resourceTypes": supply_area_resource_types,
        "output": _rel(supply_area_result),
    }]

    node_heter_dir = output_root / "BM4-3-node_heterogeneous"
    node_heter_dir.mkdir(parents=True)
    node_heterogeneous_results = []
    node_result_paths = {}
    for bus, resource_types in NODE_RESOURCE_TYPES.items():
        available_types = [resource_type for resource_type in resource_types if resource_type in resource_outputs]
        if not available_types:
            continue

        node_input_dir = output_root / "_node_heterogeneous_inputs" / f"node_{bus}"
        node_input_dir.mkdir(parents=True)
        for resource_type in available_types:
            source = resource_outputs[resource_type]
            shutil.copy2(source, node_input_dir / source.name)

        node_result = node_heter_dir / f"node_{bus}_aggregation_result.json"
        resource_type_for_lcdl = available_types[0] if len(available_types) == 1 else None
        items_for_lcdl = (
            _resource_items(configs_by_resource_type[resource_type_for_lcdl])
            if resource_type_for_lcdl else None
        )
        node_heter_cfg = {
            "input": {"directory": _rel(node_input_dir), "pattern": "*.json"},
            "output": {
                "filepath": _rel(node_result),
                "location": f"node_{bus}",
                "description": f"BM4-3 台区级异类资源聚合能力评估（{time_context['name']}尺度，node_{bus}）",
            },
            "global": {"dim": None, "deltaT": None, "tNow": None},
            "soc_constraint": (
                soc_constraint_for_output(
                    resource_type_for_lcdl,
                    resource_outputs[resource_type_for_lcdl],
                    items_for_lcdl,
                )
                if resource_type_for_lcdl
                else _soc_constraint(time_scale_key, time_context)
            ),
            "solver": {"name": "ECOS_BB", "verbose": False},
        }
        node_cfg_path = output_root / "HeterAggInput" / "node_heterogeneous" / f"node_{bus}_heter_config.json"
        write_json(node_cfg_path, node_heter_cfg)
        run_heterogeneous_aggregation(_rel(node_cfg_path))
        node_result_paths[bus] = node_result
        node_heterogeneous_results.append({
            "node": f"node_{bus}",
            "resourceTypes": available_types,
            "output": _rel(node_result),
        })

    network_file = _write_time_scale_powerflow_input(time_scale_key, time_context)
    pf_output = output_root / "PFoutput" / "PowerFlowAggResult.json"
    pf_cfg = {
        "description": f"BM4-3 变电站级拓扑/潮流约束聚合（{time_context['name']}尺度，考虑网络安全约束）",
        "network_file": _rel(network_file),
        "output_file": _rel(pf_output),
        "q_ratio": 0.1,
        "soc_constraint": _soc_constraint(time_scale_key, time_context),
        "node_resources": [
            {
                "bus": bus,
                "resource_file": _rel(result_path),
                "description": f"node_{bus} 台区级异类聚合结果",
                "is_generator": False,
            }
            for bus, result_path in sorted(node_result_paths.items())
        ],
    }
    pf_cfg_path = output_root / "PFinput" / "node_resource_config.json"
    write_json(pf_cfg_path, pf_cfg)
    main_with_config(_rel(pf_cfg_path))

    substation_dir = output_root / "BM4-3-substation_powerflow"
    substation_dir.mkdir(parents=True)
    substation_result = substation_dir / "substation_powerflow_result.json"
    shutil.copy2(pf_output, substation_result)

    paths = {
        "input_dir": input_dir,
        "bm42_dir": bm42_dir,
        "black_box_user_dir": black_box_user_dir,
        "transformer_dir": transformer_dir,
        "transformer_bounds_dir": transformer_bounds_dir,
        "node_heter_dir": node_heter_dir,
        "supply_area_dir": supply_area_dir,
        "substation_result": substation_result,
    }
    summary = _summary_for_scale(
        time_scale_key,
        time_context,
        configs,
        single_resource_bounds,
        black_box_user_bounds,
        transformer_bounds,
        node_heterogeneous_results,
        supply_area_results,
        paths,
    )
    write_json(output_root / "module4_summary.json", summary)
    write_json(ROOT / "BM4Output" / "module4_summary.json", summary)
    return summary


def run_bm4_minimal_loop(time_scale="fast"):
    histories = build_mock_histories()
    identified = identify_all(histories, dim=3)

    write_json(ROOT / "ParamIdentificationOutput/mock_histories.json", histories)
    write_json(ROOT / "ParamIdentificationOutput/identified_params.json", identified)
    write_json(ROOT / "ParamIdentificationOutput/identified_core_params.json", identified["identifiedCoreParams"])

    if time_scale == "all":
        summaries = {}
        for key in TIME_SCALES:
            summaries[key] = run_bm4_for_time_scale(key, identified)
        write_json(ROOT / "BM4Output" / "module4_all_time_scales_summary.json", summaries)
        return summaries

    return run_bm4_for_time_scale(time_scale, identified)


def _parse_args():
    parser = argparse.ArgumentParser(description="Run BM4 pipeline for a selected time scale.")
    parser.add_argument(
        "--time-scale",
        choices=[*TIME_SCALES.keys(), "all"],
        default="fast",
        help="BM4-2/BM4-3 时间尺度：realtime、fast、intraday、dayahead，或 all 全部运行。",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    run_bm4_minimal_loop(time_scale=args.time_scale)
