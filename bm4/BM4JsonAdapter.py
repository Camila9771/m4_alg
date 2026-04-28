import argparse
import json
from pathlib import Path

from HeterogeneousAgg import run_heterogeneous_aggregation_data
from HomogeneousAgg import run_homogeneous_aggregation_data
from PFAgg import run_powerflow_aggregation_data


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def run_bm4_json(payload):
    """
    JSON数据入口。

    payload格式:
    - {"algorithm": "homogeneous", "config": {...}}
    - {"algorithm": "heterogeneous", "config": {...}, "resources": [{...}]}
    - {"algorithm": "powerflow", "config": {...}, "network": {...}}
    """
    algorithm = payload["algorithm"]

    if algorithm == "homogeneous":
        return run_homogeneous_aggregation_data(payload["config"])

    if algorithm == "heterogeneous":
        return run_heterogeneous_aggregation_data(
            payload.get("config", {}),
            resource_results=payload.get("resources"),
        )

    if algorithm == "powerflow":
        return run_powerflow_aggregation_data(
            payload.get("config", {}),
            network_data=payload.get("network"),
            node_resource_results=payload.get("nodeResourceResults"),
        )

    raise ValueError(f"Unsupported algorithm: {algorithm}")


def main():
    parser = argparse.ArgumentParser(description="Run BM4 algorithm with JSON input/output.")
    parser.add_argument("--input", required=True, help="JSON payload file")
    parser.add_argument("--output", required=True, help="JSON result file")
    args = parser.parse_args()

    result = run_bm4_json(read_json(args.input))
    write_json(args.output, result)


if __name__ == "__main__":
    main()
