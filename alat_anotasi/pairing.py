import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .pinfile import load_pinfile


@dataclass
class Triplet:
    item_id: int
    photo: Path | None
    ref: Path | None
    json: Path | None
    flags: list[str] = field(default_factory=list)


def extract_id(name: str) -> int | None:
    m = re.search(r"\d+", name)
    return int(m.group()) if m else None


def _index(folder: Path) -> dict[int, Path]:
    out: dict[int, Path] = {}
    if not folder.is_dir():
        return out
    for f in sorted(folder.iterdir()):
        if f.is_file():
            i = extract_id(f.name)
            if i is not None:
                out.setdefault(i, f)
    return out


def scan_dataset(root: Path) -> list[Triplet]:
    root = Path(root)
    photos = _index(root / config.PHOTO_DIR)
    refs = _index(root / config.REF_DIR)
    jsons = _index(root / config.JSON_DIR)
    result = []
    for i in sorted(set(photos) | set(refs) | set(jsons)):
        t = Triplet(i, photos.get(i), refs.get(i), jsons.get(i))
        if t.photo is None:
            t.flags.append("foto_tidak_ada")
        if t.ref is None:
            t.flags.append("ref_tidak_ada")
        if t.json is None:
            t.flags.append("json_tidak_ada")
        else:
            try:
                uid = load_pinfile(t.json).uid
                if extract_id(uid) != i:
                    t.flags.append("uid_tidak_cocok")
            except (ValueError, KeyError, OSError):
                t.flags.append("uid_tidak_cocok")
        result.append(t)
    return result
