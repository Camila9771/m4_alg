from datetime import datetime

import numpy as np

from .common import clamp, least_squares, percentile


def identify_storage_like(item, delta_t):
    power = np.asarray(item["power"], dtype=float)
    soc = np.asarray(item["soc"], dtype=float)
    dsoc = soc[1:] - soc[:-1]
    p = power[:-1]
    x = np.column_stack([np.maximum(p, 0), np.minimum(p, 0), np.ones_like(p)])
    alpha, beta, _ = least_squares(x, dsoc)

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
        "pChargeDownBound": percentile(negative, 5) if negative.size else 0.0,
        "pDischargeUpBound": 0.0,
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
    x = np.column_stack([indoor[:-1], outdoor[:-1], power[:-1], np.ones(len(indoor) - 1)])
    a, b, c, d = least_squares(x, indoor[1:])

    ca = clamp(delta_t / max(1 - a, 0.03), 0.05, 8.0)
    ra = clamp(delta_t / max(ca * max(b, 0.01), 0.01), 0.5, 20.0)
    yita = clamp(abs(c) * ca / delta_t, 0.5, 5.0)
    return {
        "id": item["id"],
        "name": item["name"],
        "Ra": ra,
        "Ca": ca,
        "Rm": clamp(0.8 * ra, 0.5, 20.0),
        "Cm": clamp(8.0 * ca, 0.1, 20.0),
        "yita": yita,
        "pUpBound": percentile(power, 95),
        "xUp": 28.0,
        "xDown": 24.0,
        "Ta0": float(indoor[-1]),
        "Tm0": float(indoor[-1]),
        "model": {"a": float(a), "b": float(b), "c": float(c), "d": float(d)},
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


def identify_all(histories, dim=3):
    delta_t = histories["meta"]["deltaT"]
    return {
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
