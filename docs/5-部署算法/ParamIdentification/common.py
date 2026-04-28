import json
from pathlib import Path

import numpy as np


def least_squares(x, y):
    beta, *_ = np.linalg.lstsq(np.asarray(x, dtype=float), np.asarray(y, dtype=float), rcond=None)
    return beta


def clamp(value, lower, upper):
    return float(min(max(float(value), lower), upper))


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def percentile(values, q):
    return float(np.percentile(np.asarray(values, dtype=float), q))
