from dataclasses import asdict
from pathlib import Path

import cv2
import numpy as np

from .align import AlignResult, align_images, map_points
from .pairing import INFO_FLAGS, Triplet, is_blocked
from .pinfile import PinFileError, load_pinfile
from .segment import Segmenter, flag_annotations, mask_to_polygon, on_background
from .store import Annotation, ItemState

OUT_OF_PHOTO = "di_luar_foto"
ON_BACKGROUND = "titik_di_latar"
BAD_ALIGN = "penyelarasan_meragukan"
JSON_BAD = "json_rusak"
NO_REF_REASON = "foto ref tidak ada, pakai Selaraskan manual"


def _s(p) -> str | None:
    return str(p) if p is not None else None


def init_state(t: Triplet) -> ItemState:
    flags = list(t.flags)
    meta: dict = {}
    if t.json is not None:
        try:
            meta = load_pinfile(t.json).meta
        except (PinFileError, OSError):
            if JSON_BAD not in flags:
                flags.append(JSON_BAD)
    status = "pasangan_bermasalah" if is_blocked(flags) else "belum_diproses"
    return ItemState(t.item_id, _s(t.photo), _s(t.ref), _s(t.json), meta, None, None,
                     [], status, flags, "")


_hsv_cache: dict = {}


def _photo_hsv(path: str | None) -> np.ndarray | None:
    """HSV foto untuk flag `titik_di_latar`; satu foto terakhir disimpan di memori."""
    if not path:
        return None
    try:
        st = Path(path).stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size)
    if _hsv_cache.get("key") != key:
        img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV) if img is not None else None
        _hsv_cache.clear()
        _hsv_cache.update(key=key, hsv=hsv)
    return _hsv_cache["hsv"]


def _photo_size(path: str) -> list[int] | None:
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    return [int(img.shape[1]), int(img.shape[0])]


def _inside(point, size) -> bool:
    return 0 <= point[0] < size[0] and 0 <= point[1] < size[1]


def _segment(a: Annotation, segmenter: Segmenter) -> None:
    pos = [tuple(a.point)] + [tuple(p) for p in a.pos_extra]
    neg = [tuple(p) for p in a.neg_extra]
    a.polygon = mask_to_polygon(segmenter.segment(pos, neg), tuple(a.point))


def _recompute_flags(state: ItemState) -> None:
    size = state.photo_size
    polys = {}
    by_id = {a.aid: a for a in state.annotations}
    hsv = _photo_hsv(state.photo) if state.annotations else None
    for a in state.annotations:
        out = size is not None and not _inside(a.point, size)
        a.flags = [OUT_OF_PHOTO] if out else []
        if out:
            a.polygon = None
        else:
            polys[a.aid] = a.polygon
            if hsv is not None and on_background(hsv, a.point):
                a.flags.append(ON_BACKGROUND)
    for aid, fl in flag_annotations(polys).items():
        by_id[aid].flags.extend(fl)


def compute_status(state: ItemState) -> str:
    attention = any(f not in INFO_FLAGS for f in state.flags) or any(a.flags for a in state.annotations)
    return "perlu_perhatian" if attention else "belum_dicek"


_status = compute_status


def needs_processing(state: ItemState, force: bool = False) -> bool:
    """Foto yang diambil batch: `belum_diproses`, atau (force) semua kecuali selesai/sudah diekspor/bermasalah."""
    if state.status == "belum_diproses":
        return True
    return force and state.status not in ("selesai", "sudah_diekspor", "pasangan_bermasalah")


def untouched(state: ItemState) -> bool:
    """Belum ada pekerjaan yang hilang bila status ini dibuat ulang: belum diproses/pasangan
    bermasalah, tanpa anotasi, dan bukan pasangan pilihan manual (uid_diabaikan)."""
    return (state.status in ("belum_diproses", "pasangan_bermasalah") and not state.annotations
            and "uid_diabaikan" not in state.flags)


def refresh_from_scan(state: ItemState, t: Triplet) -> ItemState | None:
    """Foto yang belum dikerjakan mengikuti isi folder terbaru (mis. JSON yang menyusul, file
    yang diganti atau dihapus). Mengembalikan status baru bila pasangannya berubah, selain itu None."""
    if not untouched(state):
        return None
    fresh = init_state(t)
    old = (state.photo, state.ref, state.json, sorted(state.flags), state.status, state.meta)
    new = (fresh.photo, fresh.ref, fresh.json, sorted(fresh.flags), fresh.status, fresh.meta)
    return None if old == new else fresh


def unblock_if_possible(state: ItemState) -> bool:
    """Status lama yang `pasangan_bermasalah` hanya karena flag yang kini tidak memblokir
    (mis. ref_tidak_ada) dikembalikan ke `belum_diproses`. True bila berubah."""
    if state.status == "pasangan_bermasalah" and not is_blocked(state.flags):
        state.status = "belum_diproses"
        return True
    return False


def process_item(state: ItemState, segmenter: Segmenter,
                 align_result: AlignResult | None = None, force: bool = False) -> ItemState:
    if state.status == "pasangan_bermasalah":
        return state
    if state.status in ("selesai", "sudah_diekspor") and not force:
        return state
    try:
        pf = load_pinfile(Path(state.json))
    except (PinFileError, OSError):
        if JSON_BAD not in state.flags:
            state.flags.append(JSON_BAD)
        state.status = "pasangan_bermasalah"
        return state

    state.photo_size = _photo_size(state.photo)
    if align_result is not None:
        res = align_result
    elif state.ref is None:
        res = AlignResult(None, 0, 0, False, NO_REF_REASON, "auto")
    else:
        res = align_images(Path(state.ref), Path(state.photo), pf.pins)
    state.align = asdict(res)
    state.flags = [f for f in state.flags if f != BAD_ALIGN]
    if not res.ok:
        state.flags.append(BAD_ALIGN)

    manual = [a for a in state.annotations if a.source == "manual"]
    anns: list[Annotation] = []
    if res.H is not None and state.photo_size is not None:
        segmenter.set_image(Path(state.photo))
        pts = map_points(res.H, [(p.x, p.y) for p in pf.pins])
        for p, (x, y) in zip(pf.pins, pts):
            a = Annotation(f"p{p.index}", p.class_name, p.code, [float(x), float(y)], source="pin")
            if _inside(a.point, state.photo_size):
                _segment(a, segmenter)
            anns.append(a)
    state.annotations = anns + manual
    _recompute_flags(state)
    state.status = compute_status(state)
    return state


def resegment(state: ItemState, aid: str, segmenter: Segmenter) -> ItemState:
    """Segmentasi ulang satu anotasi. Pemanggil sudah memanggil set_image untuk foto ini."""
    a = next(a for a in state.annotations if a.aid == aid)
    if state.photo_size is None or _inside(a.point, state.photo_size):
        _segment(a, segmenter)
    else:
        a.polygon = None
    _recompute_flags(state)
    return state
