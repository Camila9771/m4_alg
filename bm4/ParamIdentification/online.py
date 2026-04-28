from copy import deepcopy
from datetime import datetime
from statistics import median

import numpy as np

from .config_adapter import build_existing_algorithm_configs
from .identifiers import (
    identify_pv,
    identify_rl,
    identify_storage_like,
    identify_tcl,
)


RESOURCE_TYPES = {"ES", "EV", "TCL", "PV", "RL"}


def _parse_ts(value):
    if value is None:
        raise ValueError("sample.ts is required")
    if isinstance(value, datetime):
        return value
    text = str(value)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.fromisoformat(text)


def _require_number(sample, key):
    if key not in sample:
        raise ValueError(f"sample.{key} is required")
    value = float(sample[key])
    if not np.isfinite(value):
        raise ValueError(f"sample.{key} must be finite")
    return value


def _limit_from_profile(profile, *keys):
    profile = profile or {}
    for key in keys:
        if key in profile and profile[key] is not None:
            return abs(float(profile[key]))
    return None


def validate_device_sample(resource_type, sample, last_sample=None, profile=None):
    """Validate one realtime sample before it enters the online identification window."""
    resource_type = resource_type.upper()
    if resource_type not in RESOURCE_TYPES:
        raise ValueError(f"Unsupported resource_type: {resource_type}")

    ts = _parse_ts(sample.get("ts"))
    if last_sample is not None:
        last_ts = _parse_ts(last_sample.get("ts"))
        if ts <= last_ts:
            raise ValueError("sample.ts must be later than the last sample timestamp")

    power = _require_number(sample, "power")
    if resource_type in {"ES", "EV"}:
        soc = _require_number(sample, "soc")
        if not 0.0 <= soc <= 1.0:
            raise ValueError("sample.soc must be within [0, 1]")
        p_limit = _limit_from_profile(
            profile,
            "p_limit",
            "pChargeUpBound",
            "p_charge_limit",
            "pDischargeUpBound",
            "p_discharge_limit",
        )
        if p_limit is not None and abs(power) > p_limit * 1.05:
            raise ValueError("sample.power exceeds configured storage power limit")

    elif resource_type == "TCL":
        _require_number(sample, "indoor_temp")
        _require_number(sample, "outdoor_temp")
        if power < -1e-9:
            raise ValueError("TCL sample.power must be non-negative")

    elif resource_type == "PV":
        if power < -1e-9:
            raise ValueError("PV sample.power must be non-negative")
        cap = _limit_from_profile(profile, "capacity", "pMax", "p_up_limit", "inverter_capacity")
        if cap is not None and power > cap * 1.05:
            raise ValueError("PV sample.power exceeds configured capacity")

    elif resource_type == "RL":
        if power < -1e-9:
            raise ValueError("RL sample.power must be non-negative")
        contract_limit = _limit_from_profile(profile, "contract_limit", "p_up_limit", "capacity")
        if contract_limit is not None and power > contract_limit * 1.05:
            raise ValueError("RL sample.power exceeds configured contract limit")

    return True


def append_device_sample(history, sample, max_points=None):
    """Append a sample to one device history and trim the oldest samples if needed."""
    updated = deepcopy(history)
    resource_type = updated["resource_type"].upper()
    samples = list(updated.get("samples", []))
    profile = updated.get("profile", {})
    last_sample = samples[-1] if samples else None

    validate_device_sample(resource_type, sample, last_sample=last_sample, profile=profile)
    samples.append(deepcopy(sample))

    limit = max_points or updated.get("meta", {}).get("max_points")
    if limit is not None:
        limit = int(limit)
        if limit <= 0:
            raise ValueError("max_points must be positive")
        samples = samples[-limit:]

    updated["resource_type"] = resource_type
    updated["samples"] = samples
    updated.setdefault("meta", {})
    if limit is not None:
        updated["meta"]["max_points"] = limit
    return updated


def _sample_interval_hours(history):
    meta = history.get("meta", {})
    if meta.get("deltaT") is not None:
        return float(meta["deltaT"])
    if meta.get("sample_interval_seconds") is not None:
        return float(meta["sample_interval_seconds"]) / 3600.0

    samples = history.get("samples", [])
    if len(samples) < 2:
        raise ValueError("At least two timestamped samples are required to infer deltaT")

    intervals = []
    for prev, current in zip(samples, samples[1:]):
        seconds = (_parse_ts(current["ts"]) - _parse_ts(prev["ts"])).total_seconds()
        if seconds > 0:
            intervals.append(seconds)
    if not intervals:
        raise ValueError("No positive sample interval found")
    return median(intervals) / 3600.0


def _base_item(history):
    profile = history.get("profile", {})
    return {
        "id": history.get("device_id", profile.get("id", "unknown")),
        "name": history.get("device_name", profile.get("name", history.get("device_id", "unknown"))),
    }


def _history_item_for_identifier(resource_type, history):
    samples = history.get("samples", [])
    if not samples:
        raise ValueError("history.samples is empty")

    item = _base_item(history)
    profile = history.get("profile", {})
    item.update({k: v for k, v in profile.items() if k not in {"id", "name"}})
    item["power"] = [float(sample["power"]) for sample in samples]

    if resource_type in {"ES", "EV"}:
        if len(samples) < 2:
            raise ValueError(f"{resource_type} identification requires at least 2 samples")
        item["soc"] = [float(sample["soc"]) for sample in samples]
        item["nominal_capacity"] = float(
            profile.get("nominal_capacity", profile.get("capacity", item.get("capacity", 1.0)))
        )
        if resource_type == "EV":
            item["tArrive"] = history.get("tArrive", profile.get("tArrive", samples[0]["ts"]))
            item["tLeave"] = history.get("tLeave", profile.get("tLeave", samples[-1]["ts"]))
            item["xExp"] = float(history.get("xExp", profile.get("xExp", item["soc"][-1])))

    elif resource_type == "TCL":
        if len(samples) < 3:
            raise ValueError("TCL identification requires at least 3 samples")
        item["indoor_temp"] = [float(sample["indoor_temp"]) for sample in samples]
        item["outdoor_temp"] = [float(sample["outdoor_temp"]) for sample in samples]

    elif resource_type in {"PV", "RL"}:
        if len(samples) < 1:
            raise ValueError(f"{resource_type} identification requires at least 1 sample")

    return item


def identify_single_device(resource_type, history, time_context=None):
    """Identify parameters for one device without changing the batch identify_all path."""
    resource_type = resource_type.upper()
    if resource_type not in RESOURCE_TYPES:
        raise ValueError(f"Unsupported resource_type: {resource_type}")

    time_context = time_context or {}
    delta_t = float(time_context.get("historyDeltaT", _sample_interval_hours(history)))
    dim = int(time_context.get("dim", history.get("meta", {}).get("dim", 3)))
    item = _history_item_for_identifier(resource_type, history)

    if resource_type == "ES":
        return identify_storage_like(item, delta_t)
    if resource_type == "EV":
        return identify_storage_like(item, delta_t) | {
            "tArrive": item["tArrive"],
            "tLeave": item["tLeave"],
            "xExp": item["xExp"],
        }
    if resource_type == "TCL":
        return identify_tcl(item, delta_t)
    if resource_type == "PV":
        return identify_pv(item, dim)
    if resource_type == "RL":
        return identify_rl(item)

    raise ValueError(f"Unsupported resource_type: {resource_type}")


def _params_for_single(resource_type, identified_param, time_context):
    delta_t = float(time_context.get("deltaT", time_context.get("historyDeltaT", 0.5)))
    t_now = time_context.get("tNow", 10)
    return {
        "meta": {
            "dim": int(time_context.get("dim", 3)),
            "deltaT": delta_t,
            "tNow": t_now,
            "evTNow": time_context.get("evTNow", "2024-03-28T10:00:00"),
        },
        "ES": [identified_param] if resource_type == "ES" else [],
        "EV": [identified_param] if resource_type == "EV" else [],
        "TCL": [identified_param] if resource_type == "TCL" else [],
        "PV": [identified_param] if resource_type == "PV" else [],
        "RL": [identified_param] if resource_type == "RL" else [],
    }


def build_single_device_algorithm_config(resource_type, identified_param, time_context=None):
    """Build the existing homogeneous aggregation config for one identified device."""
    resource_type = resource_type.upper()
    if resource_type not in RESOURCE_TYPES:
        raise ValueError(f"Unsupported resource_type: {resource_type}")

    time_context = dict(time_context or {})
    configs = build_existing_algorithm_configs(
        _params_for_single(resource_type, identified_param, time_context),
        time_context=time_context,
    )
    config = configs[f"{resource_type.lower()}_config.json"]
    if "location" in time_context:
        config["location"] = time_context["location"]
    config["description"] = f"Online single-device aggregation config: {identified_param.get('name', identified_param.get('id'))}"
    return config


def run_single_device_capability(resource_type, history, time_context=None, heter_config=None):
    """Identify one device and return its homogeneous result plus power bounds."""
    from HeterogeneousAgg import run_heterogeneous_aggregation_data
    from HomogeneousAgg import run_homogeneous_aggregation_data

    resource_type = resource_type.upper()
    time_context = dict(time_context or {})
    identified_param = identify_single_device(resource_type, history, time_context=time_context)
    single_config = build_single_device_algorithm_config(resource_type, identified_param, time_context=time_context)
    homogeneous_result = run_homogeneous_aggregation_data(single_config)

    output_cfg = {
        "location": single_config.get("location", identified_param.get("name", resource_type)),
        "description": f"Online single-device capability: {identified_param.get('name', identified_param.get('id'))}",
    }
    config = {
        "output": output_cfg,
        "global": {"dim": None, "deltaT": None, "tNow": None},
        "soc_constraint": {"flag": False, "epsilon": 0.0065, "lcdl_file": None},
        "solver": {"name": "ECOS_BB", "verbose": False},
    }
    if heter_config:
        config.update(heter_config)
        config.setdefault("output", output_cfg)
        config.setdefault("soc_constraint", {"flag": False, "epsilon": 0.0065, "lcdl_file": None})
        config.setdefault("solver", {"name": "ECOS_BB", "verbose": False})

    bounds_result = run_heterogeneous_aggregation_data(config, [homogeneous_result])
    return {
        "resource_type": resource_type,
        "device_id": history.get("device_id"),
        "identified_param": identified_param,
        "algorithm_config": single_config,
        "homogeneous_result": homogeneous_result,
        "bounds_result": bounds_result,
    }
