import json
import logging
import os
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)
_ITEM_FILE = re.compile(r"^(\d+)\.json$")
REPLACE_TRIES = 5
READ_TRIES = 5


class StateFileError(RuntimeError):
    """File status terbaca tetapi isinya tidak cocok dengan skema; tidak pernah diubah atau dibuang."""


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
    meta_export: dict | None = None  # {"at": ISO-8601, "folder": nama folder ekspor}


def _from_dict(d: dict) -> ItemState:
    d = dict(d)
    d["annotations"] = [Annotation(**a) for a in d["annotations"]]
    return ItemState(**d)


def _read_bytes(path: Path) -> bytes:
    """Baca file; OSError (mis. Windows sesaat mengunci) diulang, lalu dilempar. Tidak pernah dianggap rusak."""
    for i in range(READ_TRIES):
        try:
            return path.read_bytes()
        except OSError:
            if i == READ_TRIES - 1:
                raise
            time.sleep(0.05 * (i + 1))


def _read(path: Path) -> ItemState:
    """ValueError (JSON/UTF-8 tidak valid, kosong, berisi nol) = file rusak. OSError dilempar apa adanya.
    Skema tidak cocok -> StateFileError (bukan rusak)."""
    d = json.loads(_read_bytes(path).decode("utf-8"))
    try:
        return _from_dict(d)
    except (TypeError, KeyError, ValueError) as e:
        raise StateFileError(f"Isi {path.name} tidak cocok dengan skema status ({type(e).__name__}: {e}); "
                             f"file tidak diubah: {path}") from e


def _write_synced(path: Path, data: bytes) -> None:
    with open(path, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def _replace(src: Path, dst: Path) -> None:
    """os.replace, diulang bila Windows sesaat mengunci file (antivirus, pengindeks)."""
    for i in range(REPLACE_TRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == REPLACE_TRIES - 1:
                raise
            time.sleep(0.05 * (i + 1))


_BAD = (OSError, ValueError, TypeError, KeyError, StateFileError)
_CORRUPT = ValueError  # hanya ini yang berarti isi file rusak


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.dir = self.root / "items"

    def _path(self, item_id: int) -> Path:
        return self.dir / f"{item_id:05d}.json"

    def load(self, item_id: int) -> ItemState | None:
        """Memuat status. Hanya isi yang rusak (JSON tidak valid, kosong, berisi nol) -> pakai <id>.json.bak;
        bila itu juga rusak, file rusak diganti nama menjadi .corrupt dan hasilnya None. OSError dilempar
        setelah beberapa kali ulang dan StateFileError (skema tidak cocok) dilempar; keduanya tidak mengubah file."""
        p = self._path(item_id)
        if not p.exists():
            return None
        try:
            return _read(p)
        except _CORRUPT as e:
            err = e
        bak = p.with_name(p.name + ".bak")
        if bak.exists():
            try:
                st = _read(bak)
                log.warning("Status %s rusak (%s); memakai cadangan %s", p.name, err, bak.name)
                return st
            except _CORRUPT:
                pass
        corrupt = p.with_name(p.name + ".corrupt")
        try:
            _replace(p, corrupt)
        except OSError:
            pass
        log.warning("Status %s rusak (%s) dan tidak ada cadangan yang baik; dipindah ke %s",
                    p.name, err, corrupt.name)
        return None

    def save(self, state: ItemState) -> None:
        state.updated_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.dir.mkdir(parents=True, exist_ok=True)
        p = self._path(state.item_id)
        data = json.dumps(asdict(state), ensure_ascii=False, indent=1).encode("utf-8")
        tmp = p.with_name(p.name + ".tmp")
        _write_synced(tmp, data)
        # Cadangan versi sebelumnya (hanya bila masih terbaca, supaya .bak yang baik tidak
        # ditimpa file rusak). Tiap langkah atomik: p dan .bak tidak pernah rusak bersamaan.
        if p.exists():
            try:
                old = p.read_bytes()
                _from_dict(json.loads(old.decode("utf-8")))
            except _BAD:
                old = None
            if old is not None:
                bak = p.with_name(p.name + ".bak")
                bak_tmp = p.with_name(p.name + ".bak.tmp")
                _write_synced(bak_tmp, old)
                _replace(bak_tmp, bak)
        _replace(tmp, p)

    def delete(self, item_id: int) -> None:
        """Menghapus status dan cadangannya (.corrupt dibiarkan untuk diperiksa)."""
        p = self._path(item_id)
        for f in (p, p.with_name(p.name + ".bak")):
            f.unlink(missing_ok=True)

    def _scan(self) -> tuple[list[ItemState], list[dict]]:
        if not self.dir.is_dir():
            return [], []
        out, bad = [], []
        for p in sorted(self.dir.iterdir()):
            m = _ITEM_FILE.match(p.name)
            if not m or not p.is_file():
                continue
            try:
                st = self.load(int(m.group(1)))
            except (StateFileError, OSError) as e:
                log.error("Status %s dilewati: %s", p.name, e)
                bad.append({"file": p.name, "error": str(e)})
                continue
            if st is not None:
                out.append(st)
        return out, bad

    def all(self) -> list[ItemState]:
        """Semua status yang terbaca. File bermasalah (skema tidak cocok / tidak terbaca) dilewati,
        tidak diubah, dan didaftar di broken()."""
        return self._scan()[0]

    def broken(self) -> list[dict]:
        """[{"file": nama, "error": pesan}] untuk file status yang ada tetapi tidak bisa dipakai."""
        return self._scan()[1]
