from datetime import datetime, timedelta

import numpy as np


def _soc_history(rng, capacity, eta_charge, eta_discharge, n=48, delta_t=0.5):
    power = rng.normal(0.0, capacity * 0.08, n)
    power = np.clip(power, -capacity * 0.18, capacity * 0.22)
    soc = [rng.uniform(0.25, 0.55)]
    for p in power[:-1]:
        if p >= 0:
            ds = eta_charge * p * delta_t / capacity
        else:
            ds = p * delta_t / (eta_discharge * capacity)
        soc.append(float(np.clip(soc[-1] + ds + rng.normal(0, 0.002), 0.1, 0.95)))
    return power.tolist(), soc


def build_mock_histories(seed=42, n=48, delta_t=0.5):
    rng = np.random.default_rng(seed)
    base_time = datetime(2024, 3, 28, 0, 0, 0)
    times = [(base_time + timedelta(hours=i * delta_t)).isoformat() for i in range(n)]
    hours = np.arange(n) * delta_t
    env_temp = 29 + 4 * np.sin((hours - 7) / 24 * 2 * np.pi)

    data = {
        "meta": {"deltaT": delta_t, "times": times},
        "ES": [],
        "EV": [],
        "TCL": [],
        "PV": [],
        "RL": [],
    }

    for i, capacity in enumerate([40.0, 39.0, 41.0], 1):
        power, soc = _soc_history(rng, capacity, 0.94 + i * 0.01, 0.9 + i * 0.01, n, delta_t)
        data["ES"].append({"id": i, "name": f"ES_{i:02d}", "nominal_capacity": capacity, "power": power, "soc": soc})

    for i, capacity in enumerate([60.0, 58.0, 62.0], 1):
        power, soc = _soc_history(rng, capacity, 0.92 + i * 0.01, 0.88 + i * 0.01, n, delta_t)
        data["EV"].append({
            "id": i,
            "name": f"EV_{i:02d}",
            "nominal_capacity": capacity,
            "power": power,
            "soc": soc,
            "tArrive": "2024-03-28T09:00:00",
            "tLeave": "2024-03-28T17:00:00",
            "xExp": 0.9,
        })

    for i in range(1, 4):
        p_up = 1.3 + 0.1 * i
        power = rng.choice([0.0, p_up], size=n, p=[0.45, 0.55])
        temp = [26.0 + rng.normal(0, 0.15)]
        a, b, c, d = 0.86, 0.12, -0.22, 0.35
        for t in range(n - 1):
            next_temp = a * temp[-1] + b * env_temp[t] + c * power[t] + d + rng.normal(0, 0.05)
            temp.append(float(next_temp))
        data["TCL"].append({
            "id": i,
            "name": f"TCL_{i:02d}",
            "power": power.tolist(),
            "indoor_temp": temp,
            "outdoor_temp": env_temp.tolist(),
        })

    pv_shape = np.maximum(0, np.sin((hours - 6) / 12 * np.pi))
    for i, cap in enumerate([5.0, 5.4, 5.8], 1):
        power = cap * pv_shape * rng.uniform(0.85, 1.0, n)
        data["PV"].append({"id": i, "name": f"PV_{i:02d}", "power": power.tolist()})

    for i, base in enumerate([9.0, 10.0, 11.0], 1):
        power = base + rng.normal(0, 0.8, n)
        for start in [12 + i, 30 + i]:
            power[start:start + 3] -= rng.uniform(2.0, 4.0)
        data["RL"].append({"id": i, "name": f"RL_{i:02d}", "power": np.clip(power, 0, None).tolist()})

    return data
