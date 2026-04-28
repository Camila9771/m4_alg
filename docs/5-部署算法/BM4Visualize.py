import argparse
import json
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parent
TIME_SCALES = ("realtime", "fast", "intraday", "dayahead")
RESOURCE_COLORS = {
    "ES": "#4C78A8",
    "EV": "#F58518",
    "TCL": "#54A24B",
    "PV": "#E45756",
    "RL": "#72B7B2",
    "mix": "#4C78A8",
    "powerflow_aggregation": "#F58518",
}


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def configure_matplotlib():
    plt.rcParams["font.sans-serif"] = [
        "Microsoft YaHei",
        "SimHei",
        "Arial Unicode MS",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.dpi"] = 120


def time_axis(global_cfg):
    dim = int(global_cfg["dim"])
    delta_t = float(global_cfg["deltaT"])
    raw_t_now = global_cfg.get("tNow", 0)
    try:
        t_now = float(raw_t_now)
    except (TypeError, ValueError):
        dt = datetime.fromisoformat(str(raw_t_now))
        t_now = dt.hour + dt.minute / 60 + dt.second / 3600
    return np.array([t_now + i * delta_t for i in range(dim)], dtype=float)


def bounds_from_mix(data, result_key):
    result = data[result_key]
    return {
        "pUp": np.asarray(result["pUp"], dtype=float),
        "pDown": np.asarray(result["pDown"], dtype=float),
        "eUp": float(result["eUp"]),
        "eDown": float(result["eDown"]),
    }


def plot_interval(ax, x, p_down, p_up, color, label):
    ax.fill_between(x, p_down, p_up, color=color, alpha=0.16)
    ax.plot(x, p_up, color=color, linewidth=1.8, label=f"{label} pUp")
    ax.plot(x, p_down, color=color, linewidth=1.8, linestyle="--", label=f"{label} pDown")


def grouped_bounds_files(scale_dir):
    root = scale_dir / "BM4-2-single_resource_bounds"
    groups = {}
    for filepath in sorted(root.glob("*/*_bounds.json")):
        data = read_json(filepath)
        contained = data.get("mixResults", {}).get("containedResources", [])
        resource_type = contained[0] if contained else filepath.parent.name.upper()
        groups.setdefault(resource_type, []).append((filepath, data))
    return groups


def save_bm42_single_resource_plot(scale_dir, output_dir):
    groups = grouped_bounds_files(scale_dir)
    resource_types = [r for r in ("ES", "EV", "TCL", "PV", "RL") if r in groups]
    fig, axes = plt.subplots(len(resource_types), 1, figsize=(11, max(3, 2.4 * len(resource_types))), sharex=False)
    if len(resource_types) == 1:
        axes = [axes]

    for ax, resource_type in zip(axes, resource_types):
        for filepath, data in groups[resource_type]:
            bounds = bounds_from_mix(data, "mixResults")
            x = time_axis(data["global"])
            label = data.get("location") or filepath.stem.replace("_bounds", "").upper()
            color = RESOURCE_COLORS.get(resource_type, "#4C78A8")
            plot_interval(ax, x, bounds["pDown"], bounds["pUp"], color, label)
        ax.set_title(f"BM4-2 单体设备功率上下界 - {resource_type}")
        ax.set_ylabel("kW")
        ax.grid(True, alpha=0.25)
        ax.legend(ncol=3, fontsize=8)

    axes[-1].set_xlabel("时间/h")
    fig.tight_layout()
    path = output_dir / "bm42_single_resource_power_bounds.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def save_bm43_transformer_plot(scale_dir, output_dir):
    transformer_bounds_dir = scale_dir / "BM4-3-transformer_homogeneous_bounds"
    transformer_files = sorted(transformer_bounds_dir.glob("*_transformer_bounds.json"))
    bounds_list = []
    for file in transformer_files:
        data = read_json(file)
        contained = data.get("mixResults", {}).get("containedResources", [])
        resource_type = contained[0] if contained else file.stem.split("_")[0].upper()
        bounds = bounds_from_mix(data, "mixResults")
        bounds_list.append({
            "resource_type": resource_type,
            "global": data["global"],
            **bounds,
        })

    fig, axes = plt.subplots(len(bounds_list), 1, figsize=(11, max(3, 2.4 * len(bounds_list))), sharex=False)
    if len(bounds_list) == 1:
        axes = [axes]

    for ax, bounds in zip(axes, bounds_list):
        resource_type = bounds["resource_type"]
        x = time_axis(bounds["global"])
        color = RESOURCE_COLORS.get(resource_type, "#4C78A8")
        plot_interval(ax, x, bounds["pDown"], bounds["pUp"], color, resource_type)
        ax.set_title(f"BM4-3 台区级同类聚合功率上下界 - {resource_type}")
        ax.set_ylabel("kW")
        ax.grid(True, alpha=0.25)
        ax.legend(ncol=2, fontsize=8)

    axes[-1].set_xlabel("时间/h")
    fig.tight_layout()
    path = output_dir / "bm43_transformer_power_bounds.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def save_bm43_feeder_plot(scale_dir, output_dir):
    data = read_json(scale_dir / "BM4-3-feeder_heterogeneous" / "feeder_aggregation_result.json")
    bounds = bounds_from_mix(data, "mixResults")
    x = time_axis(data["global"])

    fig, ax = plt.subplots(figsize=(10, 5))
    plot_interval(ax, x, bounds["pDown"], bounds["pUp"], "#4C78A8", "馈线")
    ax.set_title("BM4-3 馈线级异类聚合功率上下界")
    ax.set_xlabel("时间/h")
    ax.set_ylabel("kW")
    ax.grid(True, alpha=0.25)
    ax.legend(fontsize=9)
    fig.tight_layout()

    path = output_dir / "bm43_feeder_power_bounds.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def save_bm43_substation_plot(scale_dir, output_dir):
    data = read_json(scale_dir / "BM4-3-substation_powerflow" / "substation_powerflow_result.json")
    bounds = bounds_from_mix(data, "aggregationResults")
    baseline = np.asarray(data.get("baseline", {}).get("p_load", []), dtype=float)
    x = time_axis(data["global"])

    fig, ax = plt.subplots(figsize=(10, 5))
    plot_interval(ax, x, bounds["pDown"], bounds["pUp"], "#F58518", "变电站")
    if baseline.size == x.size:
        ax.plot(x, baseline, color="#54A24B", linewidth=1.8, alpha=0.85, label="基准负荷")
    ax.set_title("BM4-3 变电站级拓扑/潮流约束聚合功率上下界")
    ax.set_xlabel("时间/h")
    ax.set_ylabel("kW")
    ax.grid(True, alpha=0.25)
    ax.legend(fontsize=9)
    fig.tight_layout()

    path = output_dir / "bm43_substation_power_bounds.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def cleanup_old_visualizations(output_dir):
    keep = {
        "bm42_single_resource_power_bounds.png",
        "bm43_transformer_power_bounds.png",
        "bm43_feeder_power_bounds.png",
        "bm43_substation_power_bounds.png",
        "bm_power_bounds_visualization_summary.json",
    }
    for filepath in output_dir.glob("*.png"):
        if filepath.name not in keep:
            filepath.unlink()
    old_summary = output_dir / "bm43_visualization_summary.json"
    if old_summary.exists():
        old_summary.unlink()


def visualize_time_scale(time_scale, output_root=None):
    if time_scale not in TIME_SCALES:
        raise ValueError(f"Unsupported time scale: {time_scale}")

    scale_dir = ROOT / "BM4Output" / time_scale
    if not scale_dir.exists():
        raise FileNotFoundError(f"{scale_dir} does not exist. Run BM4Pipeline.py --time-scale {time_scale} first.")

    output_dir = Path(output_root) if output_root else scale_dir / "visualization"
    output_dir.mkdir(parents=True, exist_ok=True)
    cleanup_old_visualizations(output_dir)

    image_paths = [
        save_bm42_single_resource_plot(scale_dir, output_dir),
        save_bm43_transformer_plot(scale_dir, output_dir),
        save_bm43_feeder_plot(scale_dir, output_dir),
        save_bm43_substation_plot(scale_dir, output_dir),
    ]

    summary = {
        "timeScale": time_scale,
        "images": [str(path.relative_to(ROOT)).replace("\\", "/") for path in image_paths],
        "notes": {
            "BM4-2": "单体设备功率上下界来自 BM4Output/<time-scale>/BM4-2-single_resource_bounds。",
            "BM4-3台区": "台区级当前是同类聚合，功率上下界来自 BM4-3-transformer_homogeneous_bounds。",
            "BM4-3馈线": "馈线级来自异类聚合结果，不考虑拓扑。",
            "BM4-3变电站": "变电站级来自拓扑/潮流约束聚合结果。",
        },
    }
    write_json(output_dir / "bm_power_bounds_visualization_summary.json", summary)
    return summary


def parse_args():
    parser = argparse.ArgumentParser(description="Visualize BM4-2/BM4-3 power bound intervals.")
    parser.add_argument(
        "--time-scale",
        choices=[*TIME_SCALES, "all"],
        default="fast",
        help="BM4 时间尺度：realtime、fast、intraday、dayahead，或 all。",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="自定义图片输出目录。默认输出到 BM4Output/<time-scale>/visualization。",
    )
    return parser.parse_args()


def main():
    configure_matplotlib()
    args = parse_args()

    if args.time_scale == "all":
        summaries = {}
        for scale in TIME_SCALES:
            summaries[scale] = visualize_time_scale(scale)
        write_json(ROOT / "BM4Output" / "bm_power_bounds_visualization_all_summary.json", summaries)
        return summaries

    return visualize_time_scale(args.time_scale, output_root=args.output_dir)


if __name__ == "__main__":
    main()
