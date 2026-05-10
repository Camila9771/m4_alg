from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parents[1]
ALGORITHM_DIR = ROOT / "bm4"
OUTPUT_DIR = ALGORITHM_DIR / "BM4Output"
PARAM_ID_OUTPUT_DIR = ALGORITHM_DIR / "ParamIdentificationOutput"
STATIC_DIR = Path(__file__).resolve().parent / "static"

TIME_SCALES: dict[str, dict[str, Any]] = {
    "realtime": {
        "key": "realtime",
        "name": "实时",
        "horizon": "未来1分钟",
        "step": "5秒",
        "dim": 12,
        "deltaT": 5 / 3600,
        "order": 1,
    },
    "fast": {
        "key": "fast",
        "name": "快速",
        "horizon": "未来30分钟",
        "step": "5分钟",
        "dim": 6,
        "deltaT": 5 / 60,
        "order": 2,
    },
    "intraday": {
        "key": "intraday",
        "name": "日内",
        "horizon": "未来2小时",
        "step": "15分钟",
        "dim": 8,
        "deltaT": 0.25,
        "order": 3,
    },
    "dayahead": {
        "key": "dayahead",
        "name": "日前",
        "horizon": "未来24小时",
        "step": "1小时",
        "dim": 24,
        "deltaT": 1.0,
        "order": 4,
    },
}

RESOURCE_LABELS = {
    "ES": "储能",
    "EV": "充换电",
    "TCL": "温控负荷",
    "PV": "分布式光伏",
    "RL": "可中断负荷",
    "MIX": "异类聚合",
    "POWERFLOW_AGGREGATION": "潮流约束聚合",
}

RESULT_DESCRIPTIONS = {
    "single": "BM4-2 单体资源能力可行域",
    "blackBoxUser": "BM4-2 黑箱用户能力估计",
    "transformer": "BM4-3 台区级同类聚合能力",
    "nodeHeterogeneous": "BM4-3 节点级异类聚合能力",
    "supplyArea": "BM4-3 供电区级异类聚合能力",
    "substation": "BM4-3 变电站级拓扑/潮流约束能力",
}

NODE_RESOURCE_MAPPING: dict[str, list[str]] = {
    "node_7": ["TCL"],
    "node_8": ["EV"],
    "node_9": ["ES", "PV", "RL"],
}

run_lock = threading.Lock()

app = FastAPI(title="BM4 可调节潜力评估可视化服务", version="0.1.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class RunRequest(BaseModel):
    time_scale: str = Field(default="fast", alias="timeScale")


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(path)
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def rel(path: Path) -> str:
    return str(path.relative_to(ROOT)).replace("\\", "/")


def validate_time_scale(time_scale: str) -> str:
    if time_scale not in TIME_SCALES:
        raise HTTPException(status_code=400, detail=f"不支持的时间尺度: {time_scale}")
    return time_scale


def parse_t_now(value: Any) -> datetime:
    if value is None:
        return datetime(2024, 1, 1, 0, 0, 0)
    try:
        numeric = float(value)
        hours = int(numeric)
        minutes = int(round((numeric - hours) * 60))
        return datetime(2024, 1, 1, hours % 24, minutes % 60, 0)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return datetime(2024, 1, 1, 0, 0, 0)


def time_axis(global_cfg: dict[str, Any]) -> list[dict[str, Any]]:
    dim = int(global_cfg.get("dim") or 0)
    delta_t = float(global_cfg.get("deltaT") or 0)
    start = parse_t_now(global_cfg.get("tNow"))
    points = []
    for index in range(dim):
        moment = start + timedelta(hours=delta_t * index)
        points.append(
            {
                "index": index,
                "hour": round(moment.hour + moment.minute / 60 + moment.second / 3600, 4),
                "label": moment.strftime("%H:%M:%S") if delta_t < 1 / 60 else moment.strftime("%H:%M"),
            }
        )
    return points


def safe_float(value: Any) -> float | None:
    try:
        return round(float(value), 6)
    except (TypeError, ValueError):
        return None


def stats_for_bounds(bounds: dict[str, Any]) -> dict[str, float | None]:
    p_up = [float(v) for v in bounds.get("pUp", [])]
    p_down = [float(v) for v in bounds.get("pDown", [])]
    return {
        "maxPUp": round(max(p_up), 6) if p_up else None,
        "minPDown": round(min(p_down), 6) if p_down else None,
        "avgPUp": round(sum(p_up) / len(p_up), 6) if p_up else None,
        "avgPDown": round(sum(p_down) / len(p_down), 6) if p_down else None,
        "eUp": safe_float(bounds.get("eUp")),
        "eDown": safe_float(bounds.get("eDown")),
    }


def normalize_series(
    data: dict[str, Any],
    result_key: str,
    level: str,
    source: Path,
    fallback_resource_type: str | None = None,
) -> dict[str, Any]:
    bounds = data.get(result_key) or {}
    contained = bounds.get("containedResources") or []
    raw_resource_type = str(data.get("resource_type") or "").upper()
    if raw_resource_type in {"", "MIX"} and len(contained) == 1:
        resource_type = str(contained[0]).upper()
    else:
        resource_type = (raw_resource_type or fallback_resource_type or (contained[0] if contained else "mix")).upper()
    points = time_axis(data.get("global") or {})
    p_up = [safe_float(v) for v in bounds.get("pUp", [])]
    p_down = [safe_float(v) for v in bounds.get("pDown", [])]
    baseline = data.get("baseline", {}).get("p_load", [])
    series_points = []
    for index, point in enumerate(points):
        series_points.append(
            {
                **point,
                "pUp": p_up[index] if index < len(p_up) else None,
                "pDown": p_down[index] if index < len(p_down) else None,
                "baseline": safe_float(baseline[index]) if index < len(baseline) else None,
            }
        )

    if level == "substation" and data.get("pwscId"):
        title = f"变电站 {data['pwscId']}"
    else:
        title = data.get("location") or source.stem

    return {
        "id": source.stem,
        "level": level,
        "title": title,
        "description": data.get("description") or RESULT_DESCRIPTIONS.get(level),
        "resourceType": resource_type,
        "resourceLabel": RESOURCE_LABELS.get(resource_type, resource_type),
        "source": rel(source),
        "global": data.get("global") or {},
        "networkId": data.get("pwscId"),
        "containedResources": contained,
        "stats": stats_for_bounds(bounds),
        "points": series_points,
    }


def load_single_resource_results(scale_dir: Path) -> list[dict[str, Any]]:
    root = scale_dir / "BM4-2-single_resource_bounds"
    results = []
    for path in sorted(root.glob("*/*_bounds.json")):
        fallback_resource_type = path.parent.name.upper()
        results.append(normalize_series(read_json(path), "mixResults", "single", path, fallback_resource_type))
    return results


def load_transformer_results(scale_dir: Path) -> list[dict[str, Any]]:
    root = scale_dir / "BM4-3-transformer_homogeneous_bounds"
    results = []
    for path in sorted(root.glob("*_transformer_bounds.json")):
        fallback_resource_type = path.stem.split("_")[0].upper()
        results.append(normalize_series(read_json(path), "mixResults", "transformer", path, fallback_resource_type))
    return results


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


def load_optional_series(path: Path, result_key: str, level: str, fallback_resource_type: str) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return normalize_series(read_json(path), result_key, level, path, fallback_resource_type)


def aggregate_kpis(series: list[dict[str, Any]]) -> dict[str, Any]:
    if not series:
        return {"count": 0, "maxPUp": None, "minPDown": None, "totalEUp": None, "totalEDown": None}
    max_values = [item["stats"]["maxPUp"] for item in series if item["stats"]["maxPUp"] is not None]
    min_values = [item["stats"]["minPDown"] for item in series if item["stats"]["minPDown"] is not None]
    e_up = [item["stats"]["eUp"] for item in series if item["stats"]["eUp"] is not None]
    e_down = [item["stats"]["eDown"] for item in series if item["stats"]["eDown"] is not None]
    return {
        "count": len(series),
        "maxPUp": round(max(max_values), 6) if max_values else None,
        "minPDown": round(min(min_values), 6) if min_values else None,
        "totalEUp": round(sum(e_up), 6) if e_up else None,
        "totalEDown": round(sum(e_down), 6) if e_down else None,
    }


def load_result_payload(time_scale: str) -> dict[str, Any]:
    validate_time_scale(time_scale)
    scale_dir = OUTPUT_DIR / time_scale
    if not scale_dir.exists():
        raise HTTPException(status_code=404, detail=f"尚未生成 {time_scale} 时间尺度结果，请先运行算法")

    summary_path = scale_dir / "module4_summary.json"
    summary = read_json(summary_path) if summary_path.exists() else {"timeScale": TIME_SCALES[time_scale]}
    single = load_single_resource_results(scale_dir)
    transformer = load_transformer_results(scale_dir)
    feeder = load_optional_series(
        scale_dir / "BM4-3-feeder_heterogeneous" / "feeder_aggregation_result.json",
        "mixResults",
        "feeder",
        "mix",
    )
    substation = load_optional_series(
        scale_dir / "BM4-3-substation_powerflow" / "substation_powerflow_result.json",
        "aggregationResults",
        "substation",
        "powerflow_aggregation",
    )

    return {
        "timeScale": summary.get("timeScale") or TIME_SCALES[time_scale],
        "businessCaliber": summary.get("businessCaliber") or {},
        "resourceMapping": summary.get("resourceMapping") or RESOURCE_LABELS,
        "summarySource": rel(summary_path) if summary_path.exists() else None,
        "updatedAt": datetime.now().isoformat(timespec="seconds"),
        "kpis": {
            "single": aggregate_kpis(single),
            "transformer": aggregate_kpis(transformer),
            "feeder": feeder["stats"] if feeder else None,
            "substation": substation["stats"] if substation else None,
        },
        "results": {
            "single": single,
            "transformer": transformer,
            "feeder": feeder,
            "substation": substation,
        },
    }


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
        return load_result_payload(time_scale)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "algorithmDir": rel(ALGORITHM_DIR), "algorithmPython": os.environ.get("BM4_PYTHON", sys.executable)}


@app.get("/api/bm4-1/params")
def bm4_1_params() -> dict[str, Any]:
    core_params_path = PARAM_ID_OUTPUT_DIR / "identified_core_params.json"
    if not core_params_path.exists():
        raise HTTPException(status_code=404, detail="尚未生成参数辨识结果，请先运行算法")
    data = read_json(core_params_path)
    data["nodeResourceMapping"] = NODE_RESOURCE_MAPPING
    return data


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


@app.get("/api/time-scales")
def time_scales() -> dict[str, Any]:
    scales = []
    for item in sorted(TIME_SCALES.values(), key=lambda row: row["order"]):
        result_dir = OUTPUT_DIR / item["key"]
        scales.append({**item, "available": result_dir.exists()})
    return {"items": scales}


@app.get("/api/results/{time_scale}")
def results(time_scale: str) -> dict[str, Any]:
    return load_result_payload(time_scale)


@app.post("/api/run")
async def run_algorithm(request: RunRequest) -> dict[str, Any]:
    return await asyncio.to_thread(run_algorithm_sync, validate_time_scale(request.time_scale))
