"""Scene coordinates, results contract and comparison math shared by both apps."""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.json"
RESULTS = ROOT / "results"
CASES = ("off", "near", "far")


def read_config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def signature(cfg):
    contents = json.dumps(cfg, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(contents.encode()).hexdigest()


def scene(cfg, case):
    spec = cfg["scenarios"][case]
    length, width, height = cfg["generator"]["size"]
    x, y = spec["distance"], spec["lateral"]
    angle = math.radians(cfg["air"]["wind_angle_deg"])
    speed = cfg["air"]["wind_speed"]
    return {**spec, "box": [[x-length/2, x+length/2], [y-width/2, y+width/2], [0, height]],
             "port_x": x + spec["exhaust_sign"] * length/2,
             "port_y": y,
             "wind_x": speed * spec["wind_sign"] * math.cos(angle),
             "wind_y": -speed * math.sin(angle),
             "node_a": [x + cfg["node_a_offset"][0], y + cfg["node_a_offset"][1], cfg["node_a_offset"][2]],
            "node_b": cfg["node_b"]}


def linspace(lo, hi, n):
    return [lo + i*(hi-lo)/(n-1) for i in range(n)]


def grid(cfg):
    return [linspace(*cfg["field_grid"][axis]) for axis in ("x", "y", "z")]


def air_at(position, geometry, cfg):
    return not any(all(lo <= p <= hi for p, (lo, hi) in zip(position, box))
                   for box in (geometry["box"], cfg["building"]))


def load_results(cfg, folder=RESULTS, *, cases=CASES):
    series = {}
    for case in cases:
        path = folder / f"{case}.json"
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if (data["config_sha256"] != signature(cfg) or data["case"] != case
                or data["solver"] != "OpenFOAM Foundation 14"):
            raise ValueError(f"Застарілий або невідповідний результат: {path}. Перерахуйте його.")
        series[case] = data
    return series


def time_average(frames, channel, start, end):
    """Trapezoidal time mean; both window edges may be off the sample grid."""
    if not frames[0]["t"] <= start < end <= frames[-1]["t"]:
        raise ValueError("average window outside the series")
    area = 0.0
    for a, b in zip(frames, frames[1:]):
        left, right = max(start, a["t"]), min(end, b["t"])
        if left >= right:
            continue
        grad = (b[channel]-a[channel])/(b["t"]-a["t"])
        area += (right-left) * (a[channel] + grad*((left+right)/2-a["t"]))
    return area/(end-start)


def change_percent(before, after, floor=1e-6):
    return None if before <= floor else 100*(after-before)/before
