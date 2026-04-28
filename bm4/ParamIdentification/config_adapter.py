import math
from datetime import datetime


def _fit_sequence(values, dim, fill_value=0.0):
    if isinstance(values, (int, float)):
        return [float(values)] * dim
    seq = [float(v) for v in values]
    if not seq:
        return [float(fill_value)] * dim
    if len(seq) >= dim:
        return seq[:dim]
    return seq + [seq[-1]] * (dim - len(seq))


def _hourly_sine_profile(t_now_hour, dim, delta_t, base, amplitude, phase_hour=7.0):
    return [
        float(base + amplitude * math.sin(((t_now_hour + i * delta_t) - phase_hour) / 24.0 * 2.0 * math.pi))
        for i in range(dim)
    ]


def _pv_forecast_profile(item, dim, delta_t, t_now_hour):
    p_max = float(item.get("pMax", max(item.get("pUp", [0.0]) or [0.0])))
    profile = []
    for i in range(dim):
        hour = (t_now_hour + i * delta_t) % 24.0
        shape = max(0.0, math.sin((hour - 6.0) / 12.0 * math.pi))
        profile.append(p_max * max(shape, 0.05 if p_max > 0 else 0.0))
    return profile


def _storage_item_for_config(item):
    adapted = dict(item)
    adapted["xDown"] = min(float(adapted.get("xDown", 0.0)), float(adapted.get("x0", 0.0)))
    return adapted


def _ev_item_for_config(item, ev_t_now, delta_t):
    adapted = _storage_item_for_config(item)
    t_now = datetime.fromisoformat(ev_t_now)
    t_leave = datetime.fromisoformat(adapted["tLeave"])
    available_hours = max(0.0, (t_leave - t_now).total_seconds() / 3600.0 - float(delta_t))
    capacity = float(adapted["capacity"])
    reachable = float(adapted["x0"]) + float(adapted["yitaCharge"]) * float(adapted["pChargeUpBound"]) * available_hours / capacity
    adapted["xExp"] = min(float(adapted.get("xExp", 1.0)), max(float(adapted["xDown"]), reachable))
    return adapted


def build_existing_algorithm_configs(params, time_context=None):
    meta = params["meta"]
    time_context = time_context or {}
    dim = int(time_context.get("dim", meta["dim"]))
    delta_t = float(time_context.get("deltaT", meta["deltaT"]))
    t_now = time_context.get("tNow", meta["tNow"])
    ev_t_now = time_context.get("evTNow", meta["evTNow"])
    t_now_hour = float(time_context.get("tNowHour", t_now if isinstance(t_now, (int, float)) else 10.0))
    env_temp = time_context.get("envTemp") or _hourly_sine_profile(t_now_hour, dim, delta_t, 29.0, 4.0)

    return {
        "es_config.json": {
            "description": "HomogeneousAggregation from BM4-1 identification",
            "resource_type": "ES",
            "location": "node_7",
            "global": {"dim": dim, "deltaT": delta_t, "tNow": t_now, "ESNum": len(params["ES"]), "p0": 0, "xDownTFlag": False},
            "es_list": [_storage_item_for_config(item) for item in params["ES"]],
        },
        "ev_config.json": {
            "description": "HomogeneousAggregation from BM4-1 identification",
            "resource_type": "EV",
            "location": "node_8",
            "global": {"dim": dim, "deltaT": delta_t, "tNow": ev_t_now, "EVNum": len(params["EV"]), "p0": 0, "redundancy": 1.5, "sigma": 0.01},
            "ev_list": [
                {
                    **{k: v for k, v in item.items() if k != "capacity"},
                    "batteryCapacity": item["capacity"],
                    "p0": 0.0,
                }
                for item in [_ev_item_for_config(ev_item, ev_t_now, delta_t) for ev_item in params["EV"]]
            ],
        },
        "tcl_config.json": {
            "description": "HomogeneousAggregation from BM4-1 identification",
            "resource_type": "TCL",
            "location": "node_7",
            "global": {
                "dim": dim,
                "deltaT": delta_t,
                "tNow": t_now,
                "TCLNum": len(params["TCL"]),
                "EnvTemp": _fit_sequence(env_temp, dim, fill_value=29.0),
                "pDownBound": 0,
                "p0": 0,
            },
            "tcl_list": [{k: v for k, v in item.items() if k != "model"} for item in params["TCL"]],
        },
        "pv_config.json": {
            "description": "HomogeneousAggregation from BM4-1 identification",
            "resource_type": "PV",
            "location": "node_9",
            "global": {"dim": dim, "deltaT": delta_t, "tNow": t_now, "PVNum": len(params["PV"])},
            "pv_list": [
                {
                    **{k: v for k, v in item.items() if k not in ["pMax", "rampUp", "rampDown"]},
                    "pUp": _pv_forecast_profile(item, dim, delta_t, t_now_hour),
                    "pDown": [0.0] * dim,
                }
                for item in params["PV"]
            ],
        },
        "rl_config.json": {
            "description": "HomogeneousAggregation from BM4-1 identification",
            "resource_type": "RL",
            "location": "node_9",
            "global": {"dim": dim, "deltaT": delta_t, "tNow": t_now, "RLNum": len(params["RL"])},
            "rl_list": [{k: v for k, v in item.items() if k not in ["rampUp", "rampDown", "interruptibleCapacity"]} for item in params["RL"]],
        },
    }
