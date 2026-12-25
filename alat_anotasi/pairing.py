import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .pinfile import PinFileError, load_pinfile

# Flag foto yang membuat status `pasangan_bermasalah`. Flag lain (ref_tidak_ada, uid_diabaikan,
# penyelarasan_meragukan) hanya informasi.
BLOCKING_FLAGS = ("foto_tidak_ada", "json_tidak_ada", "uid_tidak_cocok", "json_rusak")
# Flag yang tidak membuat foto `perlu_perhatian` setelah diproses.
INFO_FLAGS = ("ref_tidak_ada", "uid_diabaikan")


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
        result.append(check_triplet(Triplet(i, photos.get(i), refs.get(i), jsons.get(i))))
    return result


def check_triplet(t: Triplet, manual: bool = False) -> Triplet:
    """Mengisi t.flags. manual=True: pasangan dipilih pengguna, UID berbeda hanya dicatat
    sebagai `uid_diabaikan` (tidak memblokir)."""
    t.flags = []
    if t.photo is None:
        t.flags.append("foto_tidak_ada")
    if t.ref is None:
        t.flags.append("ref_tidak_ada")
    if t.json is None:
        t.flags.append("json_tidak_ada")
    else:
        try:
            uid = load_pinfile(t.json).uid
        except (PinFileError, OSError):
            t.flags.append("json_rusak")
        else:
            if extract_id(uid) != t.item_id:
                t.flags.append("uid_diabaikan" if manual else "uid_tidak_cocok")
    return t


def is_blocked(flags: list[str]) -> bool:
    return any(f in BLOCKING_FLAGS for f in flags)
