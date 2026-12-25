import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class Annotation:
    aid: str
    class_name: str
    code: str
    point: list[float]
    pos_extra: list[list[float]] = field(default_factory=list)
    neg_extra: list[list[float]] = field(default_factory=list)
    polygon: list[float] | None = None
    flags: list[str] = field(default_factory=list)
    source: str = "pin"  # "pin" | "manual"


@dataclass
class ItemState:
    item_id: int
    photo: str | None
    ref: str | None
    json: str | None
    meta: dict
    photo_size: list[int] | None
    align: dict | None
    annotations: list[Annotation]
    status: str
    flags: list[str]
    updated_at: str


def _from_dict(d: dict) -> ItemState:
    d = dict(d)
    d["annotations"] = [Annotation(**a) for a in d["annotations"]]
    return ItemState(**d)


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.dir = self.root / "items"

    def _path(self, item_id: int) -> Path:
        return self.dir / f"{item_id:05d}.json"

    def load(self, item_id: int) -> ItemState | None:
        p = self._path(item_id)
        if not p.exists():
            return None
        return _from_dict(json.loads(p.read_text(encoding="utf-8")))

    def save(self, state: ItemState) -> None:
        state.updated_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.dir.mkdir(parents=True, exist_ok=True)
        p = self._path(state.item_id)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(asdict(state), ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)

    def all(self) -> list[ItemState]:
        if not self.dir.is_dir():
            return []
        return [_from_dict(json.loads(p.read_text(encoding="utf-8")))
                for p in sorted(self.dir.glob("*.json"))]
