from datetime import datetime

import numpy as np

from .common import clamp, least_squares, percentile


def _trimmed_median(values):
    arr = np.asarray(values, dtype=float)
    arr = arr[np.isfinite(arr) & (arr > 0)]
    if arr.size == 0:
        return None
    if arr.size >= 5:
        low, high = np.percentile(arr, [10, 90])
        trimmed = arr[(arr >= low) & (arr <= high)]
        if trimmed.size:
            arr = trimmed
    return float(np.median(arr))


def _known_efficiency(item, *keys):
    for key in keys:
        if key in item and item[key] is not None:
            return clamp(item[key], 0.5, 1.0)
    return None


def _estimate_capacity_from_soc(power, dsoc, delta_t, eta_charge, eta_discharge):
    p = power[:-1]
    min_power = max(1e-6, 0.02 * np.max(np.abs(p)) if p.size else 1e-6)
    min_dsoc = 1e-6

    charge_mask = (p > min_power) & (dsoc > min_dsoc)
    discharge_mask = (p < -min_power) & (dsoc < -min_dsoc)

    candidates = []
    if np.any(charge_mask):
        candidates.extend((eta_charge * p[charge_mask] * delta_t / dsoc[charge_mask]).tolist())
    if np.any(discharge_mask):
        candidates.extend(((-p[discharge_mask]) * delta_t / (eta_discharge * (-dsoc[discharge_mask]))).tolist())

    capacity = _trimmed_median(candidates)
    if capacity is None:
        fallback = np.abs(p * delta_t / np.maximum(np.abs(dsoc), 1e-4))
        capacity = _trimmed_median(fallback)
    if capacity is None:
        raise ValueError("Unable to estimate storage capacity from power/SOC history")
    return capacity


def _known_float(item, key, default):
    value = item.get(key, default)
    return float(value)


def _estimate_tcl_cop(indoor, outdoor, power, delta_t, ra, ca):
    p = power[:-1]
    dtemp = indoor[1:] - indoor[:-1]
    min_power = max(1e-6, 0.05 * np.max(np.abs(p)) if p.size else 1e-6)
    valid = p > min_power
    if not np.any(valid):
        return None, 0

    heat_gain = (outdoor[:-1][valid] - indoor[:-1][valid]) / ra
    thermal_change = ca * dtemp[valid] / delta_t
    candidates = (heat_gain - thermal_change) / p[valid]
    return _trimmed_median(candidates), int(np.count_nonzero(valid))


def identify_storage_like(item, delta_t):
    power = np.asarray(item["power"], dtype=float)
    soc = np.asarray(item["soc"], dtype=float)
    dsoc = soc[1:] - soc[:-1]
    p = power[:-1]
    x = np.column_stack([np.maximum(p, 0), np.minimum(p, 0), np.ones_like(p)])
    alpha, beta, _ = least_squares(x, dsoc)

    eta_charge_known = _known_efficiency(item, "etaChargeKnown", "eta_charge_known", "etaCharge", "yitaCharge")
    eta_discharge_known = _known_efficiency(
        item, "etaDischargeKnown", "eta_discharge_known", "etaDischarge", "yitaDischarge"
    )

    if eta_charge_known is not None and eta_discharge_known is not None:
        eta_charge = eta_charge_known
        eta_discharge = eta_discharge_known
        capacity = _estimate_capacity_from_soc(power, dsoc, delta_t, eta_charge, eta_discharge)
    else:
        capacity = float(item.get("nominal_capacity") or np.median(np.abs(p * delta_t / np.maximum(np.abs(dsoc), 1e-4))))
        eta_charge = clamp(alpha * capacity / delta_t, 0.5, 1.0)
        eta_discharge = clamp(delta_t / max(beta * capacity, 1e-6), 0.5, 1.0)

    positive = power[power > 0]
    negative = power[power < 0]
    return {
        "id": item["id"],
        "name": item["name"],
        "capacity": capacity,
        "a": 1.0,
        "pChargeUpBound": percentile(positive, 95) if positive.size else 0.0,
        "pChargeDownBound": 0.0,
        "pDischargeUpBound": percentile(np.abs(negative), 95) if negative.size else 0.0,
        "xUp": 0.95,
        "xDown": 0.15,
        "yitaCharge": eta_charge,
        "yitaDischarge": eta_discharge,
        "x0": float(soc[-1]),
    }


def identify_tcl(item, delta_t):
    indoor = np.asarray(item["indoor_temp"], dtype=float)
    outdoor = np.asarray(item["outdoor_temp"], dtype=float)
    power = np.asarray(item["power"], dtype=float)

    ra = _known_float(item, "RaKnown", 2.0)
    ca = _known_float(item, "CaKnown", 3.0)
    rm = _known_float(item, "RmKnown", 0.8 * ra)
    cm = _known_float(item, "CmKnown", 4.0 * ca)
    yita_estimate, sample_count = _estimate_tcl_cop(indoor, outdoor, power, delta_t, ra, ca)

    if yita_estimate is None:
        x = np.column_stack([indoor[:-1], outdoor[:-1], power[:-1], np.ones(len(indoor) - 1)])
        a, b, c, d = least_squares(x, indoor[1:])
        ca = clamp(delta_t / max(1 - a, 0.03), 0.05, 8.0)
        ra = clamp(delta_t / max(ca * max(b, 0.01), 0.01), 0.5, 20.0)
        rm = clamp(0.8 * ra, 0.5, 20.0)
        cm = clamp(4.0 * ca, 0.1, 20.0)
        yita_estimate = abs(c) * ca / delta_t
        model = {"type": "least_squares_fallback", "a": float(a), "b": float(b), "c": float(c), "d": float(d)}
    else:
        model = {
            "type": "first_order_thermal_cop",
            "equation": "T_next = T + deltaT / Ca * ((T_out - T) / Ra - yita * P)",
            "sampleCount": sample_count,
        }

    yita = clamp(yita_estimate, 1.0, 5.0)
    return {
        "id": item["id"],
        "name": item["name"],
        "Ra": ra,
        "Ca": ca,
        "Rm": rm,
        "Cm": cm,
        "yita": yita,
        "pUpBound": percentile(power, 95),
        "xUp": 28.0,
        "xDown": 24.0,
        "Ta0": float(indoor[-1]),
        "Tm0": float(indoor[-1]),
        "model": model,
    }


def identify_pv(item, dim):
    power = np.asarray(item["power"], dtype=float)
    ramp = np.diff(power)
    p_up_scalar = percentile(power, 95)
    recent = power[-dim:]
    p_up = np.maximum(recent, p_up_scalar * 0.75)
    return {
        "id": item["id"],
        "name": item["name"],
        "pUp": p_up.tolist(),
        "pDown": [0.0] * dim,
        "pMax": p_up_scalar,
        "rampUp": float(np.max(ramp)) if ramp.size else 0.0,
        "rampDown": float(abs(np.min(ramp))) if ramp.size else 0.0,
    }


def identify_rl(item):
    power = np.asarray(item["power"], dtype=float)
    ramp = np.diff(power)
    p_down = percentile(power, 10)
    p_up = percentile(power, 90)
    return {
        "id": item["id"],
        "name": item["name"],
        "pUp": p_up,
        "pDown": p_down,
        "rampUp": float(np.max(ramp)) if ramp.size else 0.0,
        "rampDown": float(abs(np.min(ramp))) if ramp.size else 0.0,
        "interruptibleCapacity": max(0.0, p_up - p_down),
    }


def _core_param(key, label, value, unit, precision=2):
    numeric_value = float(value)
    return {
        "key": key,
        "label": label,
        "value": numeric_value,
        "unit": unit,
        "displayValue": f"{numeric_value:.{precision}f} {unit}".strip(),
    }


def _core_device(resource_type, resource_type_name, item, parameters):
    return {
        "resourceType": resource_type,
        "resourceTypeName": resource_type_name,
        "id": item["id"],
        "name": item["name"],
        "parameters": parameters,
    }


def build_identified_core_params(identified):
    return {
        "meta": {
            "description": "BM4-1前端可视化核心辨识参数",
            "displayLevel": "device",
            "note": "仅展示每类资源的核心辨识参数；完整算法运行参数仍保留在同级 ES/EV/TCL/PV/RL 字段中。",
        },
        "ES": [
            _core_device("ES", "储能", item, [_core_param("capacity", "电池容量", item["capacity"], "kWh")])
            for item in identified["ES"]
        ],
        "EV": [
            _core_device("EV", "电动汽车", item, [_core_param("capacity", "电池容量", item["capacity"], "kWh")])
            for item in identified["EV"]
        ],
        "TCL": [
            _core_device("TCL", "温控负荷", item, [_core_param("yita", "制冷性能系数", item["yita"], "")])
            for item in identified["TCL"]
        ],
        "PV": [
            _core_device("PV", "分布式光伏", item, [_core_param("pMax", "最大出力", item["pMax"], "kW")])
            for item in identified["PV"]
        ],
        "RL": [
            _core_device(
                "RL",
                "可调负荷",
                item,
                [
                    _core_param("pDown", "功率下限", item["pDown"], "kW"),
                    _core_param("pUp", "功率上限", item["pUp"], "kW"),
                ],
            )
            for item in identified["RL"]
        ],
    }


def identify_all(histories, dim=3):
    delta_t = histories["meta"]["deltaT"]
    identified = {
        "meta": {
            "dim": dim,
            "deltaT": delta_t,
            "tNow": 10,
            "evTNow": datetime(2024, 3, 28, 10, 0, 0).isoformat(),
        },
        "ES": [identify_storage_like(item, delta_t) for item in histories["ES"]],
        "EV": [identify_storage_like(item, delta_t) | {
            "tArrive": item["tArrive"],
            "tLeave": item["tLeave"],
            "xExp": item["xExp"],
        } for item in histories["EV"]],
        "TCL": [identify_tcl(item, delta_t) for item in histories["TCL"]],
        "PV": [identify_pv(item, dim) for item in histories["PV"]],
        "RL": [identify_rl(item) for item in histories["RL"]],
    }
    identified["identifiedCoreParams"] = build_identified_core_params(identified)
    return identified
