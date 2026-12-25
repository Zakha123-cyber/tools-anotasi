import json
import math
from dataclasses import dataclass
from pathlib import Path


class PinFileError(ValueError):
    """JSON titik tidak bisa diurai atau bentuknya tidak sesuai."""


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


def _num(v, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise PinFileError(f"{what} harus berupa angka")
    return float(v)


def _str(v, what: str) -> str:
    if not isinstance(v, str):
        raise PinFileError(f"{what} harus berupa teks")
    return v


def _pin(i: int, p) -> Pin:
    if not isinstance(p, dict):
        raise PinFileError(f"pinpoints[{i}] harus berupa objek")
    try:
        index = _num(p["index"], f"pinpoints[{i}].index")
        if index != int(index):
            raise PinFileError(f"pinpoints[{i}].index harus bilangan bulat")
        return Pin(int(index), _str(p["class_name"], f"pinpoints[{i}].class_name"),
                   _str(p["code"], f"pinpoints[{i}].code"),
                   _num(p["x_px"], f"pinpoints[{i}].x_px"), _num(p["y_px"], f"pinpoints[{i}].y_px"))
    except KeyError as e:
        raise PinFileError(f"pinpoints[{i}] tidak punya {e}") from None


def load_pinfile(path: Path) -> PinFile:
    """Membaca JSON titik. Galat baca file tetap OSError; bentuk/isi yang salah -> PinFileError."""
    raw = Path(path).read_bytes()
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except ValueError as e:  # termasuk UnicodeDecodeError dan JSONDecodeError
        raise PinFileError(f"bukan JSON yang valid: {e}") from None
    if not isinstance(data, dict):
        raise PinFileError("isi JSON harus berupa objek")
    try:
        uid = _str(data["uid"], "uid")
        res = data["resolution"]
        pinpoints = data["pinpoints"]
    except KeyError as e:
        raise PinFileError(f"kunci {e} tidak ada") from None
    if not isinstance(res, dict):
        raise PinFileError("resolution harus berupa objek")
    try:
        size = (int(_num(res["width"], "resolution.width")), int(_num(res["height"], "resolution.height")))
    except KeyError as e:
        raise PinFileError(f"resolution tidak punya {e}") from None
    if not isinstance(pinpoints, list):
        raise PinFileError("pinpoints harus berupa daftar")
    pins = [_pin(i, p) for i, p in enumerate(pinpoints)]
    meta = {k: v for k, v in data.items() if k != "pinpoints"}
    return PinFile(uid, meta, size, pins)
