import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Pin:
    index: int
    class_name: str
    code: str
    x: float
    y: float


@dataclass
class PinFile:
    uid: str
    meta: dict
    ref_size: tuple[int, int]
    pins: list[Pin]


def load_pinfile(path: Path) -> PinFile:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    res = data["resolution"]
    pins = [
        Pin(int(p["index"]), p["class_name"], p["code"], float(p["x_px"]), float(p["y_px"]))
        for p in data["pinpoints"]
    ]
    meta = {k: v for k, v in data.items() if k != "pinpoints"}
    return PinFile(data["uid"], meta, (int(res["width"]), int(res["height"])), pins)
