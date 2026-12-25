import argparse
import time

from . import config
from .pairing import scan_dataset
from .pipeline import init_state, process_item
from .store import Store


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m alat_anotasi.batch")
    ap.add_argument("--ids", type=int, nargs="*", default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)

    store = Store(config.WORKSPACE)
    triplets = scan_dataset(config.DATASET_ROOT)
    if args.ids:
        triplets = [t for t in triplets if t.item_id in set(args.ids)]
    states = []
    for t in triplets:
        s = store.load(t.item_id)
        if s is None:
            s = init_state(t)
            store.save(s)
        states.append(s)
    todo = [s for s in states
            if s.status == "belum_diproses"
            or (args.force and s.status not in ("selesai", "pasangan_bermasalah"))]
    if not todo:
        print("Tidak ada foto yang perlu diproses.")
        return 0

    from .segment import SamSegmenter
    segmenter = SamSegmenter()
    t0 = time.time()
    failed = 0
    for i, s in enumerate(todo, 1):
        try:
            process_item(s, segmenter)
            store.save(s)
        except Exception as e:  # satu foto gagal tidak boleh menghentikan batch
            failed += 1
            print(f"[{i}/{len(todo)}] SCN-{s.item_id:04d}: GAGAL — {str(e) or repr(e)}", flush=True)
            continue
        print(f"[{i}/{len(todo)}] SCN-{s.item_id:04d}: {len(s.annotations)} anotasi, {s.status}", flush=True)
    print(f"Selesai dalam {time.time() - t0:.1f} s" + (f", {failed} foto gagal" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
