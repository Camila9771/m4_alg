import math

import numpy as np


BLACK_BOX_USER_SPECS = [
    {
        "id": "black_box_user_01",
        "name": "黑箱用户01",
        "base": 18.0,
        "morning_peak": 12.0,
        "evening_peak": 18.0,
        "night_drop": 5.0,
    },
    {
        "id": "black_box_user_02",
        "name": "黑箱用户02",
        "base": 35.0,
        "morning_peak": 25.0,
        "evening_peak": 16.0,
        "night_drop": 8.0,
    },
]


def _circular_hour_distance(a, b):
    diff = abs((a - b) % 24.0)
    return min(diff, 24.0 - diff)


def _profile_power(spec, hour, day_index):
    morning = spec["morning_peak"] * math.exp(-((hour - 9.5) / 2.4) ** 2)
    evening = spec["evening_peak"] * math.exp(-((hour - 19.0) / 3.0) ** 2)
    night = spec["night_drop"] * math.exp(-((hour - 2.5) / 3.0) ** 2)
    daily_factor = 1.0 + 0.08 * math.sin(day_index * 1.7) + 0.04 * math.cos(day_index * 0.9)
    intra_day = 1.5 * math.sin((hour + day_index * 0.3) / 24.0 * 2.0 * math.pi)
    return max(0.0, (spec["base"] + morning + evening - night + intra_day) * daily_factor)


def _mock_meter_history(spec, days=21, interval_hours=0.5):
    samples = []
    points_per_day = int(round(24.0 / interval_hours))
    for day in range(days):
        for point in range(points_per_day):
            hour = point * interval_hours
            samples.append({
                "hour": hour,
                "power": _profile_power(spec, hour, day),
            })
    return samples


def _estimate_boundary_for_hour(samples, target_hour, delta_t):
    window = max(0.5, float(delta_t) / 2.0)
    values = [
        sample["power"]
        for sample in samples
        if _circular_hour_distance(sample["hour"], target_hour) <= window
    ]
    if not values:
        values = [sample["power"] for sample in samples]

    arr = np.asarray(values, dtype=float)
    p_down = float(np.percentile(arr, 10))
    p_up = float(np.percentile(arr, 90))
    return p_down, p_up


def _business_caliber():
    return {
        "pUp": "功率上限，单位 kW",
        "pDown": "功率下限，单位 kW",
        "eUp": "总能量上限，单位 kWh",
        "eDown": "总能量下限，单位 kWh",
        "powerSignConvention": "正值表示资源从电网吸收有功功率；负值表示资源向电网注入有功功率",
    }


def build_black_box_user_bounds(time_context):
    dim = int(time_context["dim"])
    delta_t = float(time_context["deltaT"])
    t_now_hour = float(time_context.get("tNowHour", time_context.get("tNow", 10.0)))
    scale_name = time_context.get("name", time_context.get("key", "unknown"))
    t_now = time_context.get("tNow", 10)

    results = []
    for spec in BLACK_BOX_USER_SPECS:
        samples = _mock_meter_history(spec)
        p_down = []
        p_up = []
        for i in range(dim):
            target_hour = (t_now_hour + i * delta_t) % 24.0
            lower, upper = _estimate_boundary_for_hour(samples, target_hour, delta_t)
            p_down.append(lower)
            p_up.append(upper)

        results.append({
            "description": f"BM4-2 黑箱用户单体能力估计（{scale_name}尺度）：{spec['name']}",
            "resource_type": "mix",
            "location": spec["id"],
            "global": {
                "dim": dim,
                "deltaT": delta_t,
                "tNow": str(t_now),
            },
            "blackBoxUser": {
                "id": spec["id"],
                "name": spec["name"],
                "estimationMethod": "meter_history_quantile_envelope",
                "participatesInBM41": False,
                "participatesInBM43": False,
            },
            "mixResults": {
                "pUp": p_up,
                "pDown": p_down,
                "eUp": float(np.sum(p_up) * delta_t),
                "eDown": float(np.sum(p_down) * delta_t),
                "containedResources": ["BlackBoxUser"],
            },
            "businessCaliber": _business_caliber(),
        })
    return results
