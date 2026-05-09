from datetime import datetime, timedelta

import numpy as np


def _storage_soc_history(capacity, charge_limit, discharge_limit, eta_charge, eta_discharge, n=48, delta_t=0.5):
    pattern = [charge_limit, -discharge_limit, 0.0]
    power = np.array([pattern[i % len(pattern)] for i in range(n)], dtype=float)
    soc = [0.74]
    for p in power[:-1]:
        if p > 0:
            ds = eta_charge * p * delta_t / capacity
        elif p < 0:
            ds = p * delta_t / (eta_discharge * capacity)
        else:
            ds = 0.0
        soc.append(float(soc[-1] + ds))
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

    for i, (capacity, eta_charge, eta_discharge) in enumerate(
        [(160.0, 0.95, 0.93), (180.0, 0.96, 0.94), (200.0, 0.97, 0.95)],
        1,
    ):
        power, soc = _storage_soc_history(capacity, 50.0, 50.0, eta_charge, eta_discharge, n, delta_t)
        data["ES"].append({
            "id": i,
            "name": f"ES_{i:02d}",
            "power": power,
            "soc": soc,
            "etaChargeKnown": eta_charge,
            "etaDischargeKnown": eta_discharge,
        })

    for i, (capacity, eta_charge, eta_discharge) in enumerate(
        [(50.0, 0.93, 0.90), (70.0, 0.94, 0.91), (90.0, 0.95, 0.92)],
        1,
    ):
        power, soc = _storage_soc_history(capacity, 20.0, 20.0, eta_charge, eta_discharge, n, delta_t)
        data["EV"].append({
            "id": i,
            "name": f"EV_{i:02d}",
            "power": power,
            "soc": soc,
            "etaChargeKnown": eta_charge,
            "etaDischargeKnown": eta_discharge,
            "tArrive": "2024-03-28T09:00:00",
            "tLeave": "2024-03-28T17:00:00",
            "xExp": 0.9,
        })

    for i, (p_up, ra, ca, rm, cm, yita) in enumerate(
        [
            (2.0, 2.0, 3.0, 1.6, 12.0, 2.3),
            (2.2, 2.1, 3.2, 1.7, 12.8, 2.6),
            (2.4, 2.2, 3.4, 1.8, 13.6, 2.9),
        ],
        1,
    ):
        temp = [26.2 + 0.1 * i]
        power = []
        for t in range(n - 1):
            if temp[-1] >= 26.4:
                p = p_up
            elif temp[-1] <= 25.4:
                p = 0.0
            else:
                p = p_up if (t + i) % 4 in (1, 2) else 0.0
            power.append(p)
            heat_gain = (env_temp[t] - temp[-1]) / ra
            cooling = yita * p
            next_temp = temp[-1] + delta_t / ca * (heat_gain - cooling) + rng.normal(0, 0.01)
            temp.append(float(next_temp))
        power.append(power[-1])
        data["TCL"].append({
            "id": i,
            "name": f"TCL_{i:02d}",
            "power": power,
            "indoor_temp": temp,
            "outdoor_temp": env_temp.tolist(),
            "RaKnown": ra,
            "CaKnown": ca,
            "RmKnown": rm,
            "CmKnown": cm,
        })

    pv_shape = np.maximum(0, np.sin((hours - 6) / 12 * np.pi))
    for i, cap in enumerate([45.0, 50.0, 55.0], 1):
        power = cap * pv_shape
        data["PV"].append({"id": i, "name": f"PV_{i:02d}", "power": power.tolist()})

    for i, (lower, upper) in enumerate([(20.0, 60.0), (22.0, 58.0), (18.0, 62.0)], 1):
        pattern = [lower, upper, upper, lower, (lower + upper) / 2]
        power = np.array([pattern[j % len(pattern)] for j in range(n)], dtype=float)
        data["RL"].append({"id": i, "name": f"RL_{i:02d}", "power": power.tolist()})

    return data
