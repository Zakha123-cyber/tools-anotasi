from dataclasses import asdict
from pathlib import Path

import cv2
import numpy as np

from .align import AlignResult, align_images, map_points
from .pairing import Triplet
from .pinfile import load_pinfile
from .segment import Segmenter, flag_annotations, mask_to_polygon
from .store import Annotation, ItemState

OUT_OF_PHOTO = "di_luar_foto"
BAD_ALIGN = "penyelarasan_meragukan"


def _s(p) -> str | None:
    return str(p) if p is not None else None


def init_state(t: Triplet) -> ItemState:
    flags = list(t.flags)
    meta: dict = {}
    if t.json is not None:
        try:
            meta = load_pinfile(t.json).meta
        except (ValueError, KeyError, OSError):
            if "uid_tidak_cocok" not in flags:
                flags.append("uid_tidak_cocok")
    status = "pasangan_bermasalah" if flags else "belum_diproses"
    return ItemState(t.item_id, _s(t.photo), _s(t.ref), _s(t.json), meta, None, None,
                     [], status, flags, "")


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
    for a in state.annotations:
        out = size is not None and not _inside(a.point, size)
        a.flags = [OUT_OF_PHOTO] if out else []
        if out:
            a.polygon = None
        else:
            polys[a.aid] = a.polygon
    for aid, fl in flag_annotations(polys).items():
        by_id[aid].flags.extend(fl)


def compute_status(state: ItemState) -> str:
    attention = state.flags or any(a.flags for a in state.annotations)
    return "perlu_perhatian" if attention else "belum_dicek"


_status = compute_status


def process_item(state: ItemState, segmenter: Segmenter,
                 align_result: AlignResult | None = None, force: bool = False) -> ItemState:
    if state.status == "pasangan_bermasalah":
        return state
    if state.status == "selesai" and not force:
        return state
    try:
        pf = load_pinfile(Path(state.json))
    except (ValueError, KeyError, OSError, TypeError):
        if "uid_tidak_cocok" not in state.flags:
            state.flags.append("uid_tidak_cocok")
        state.status = "pasangan_bermasalah"
        return state

    state.photo_size = _photo_size(state.photo)
    res = align_result if align_result is not None else align_images(Path(state.ref), Path(state.photo), pf.pins)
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
