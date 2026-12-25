import argparse
import time

from . import config, locks
from .console import safe_console
from .pairing import scan_dataset
from .pipeline import (init_state, needs_processing, process_item, refresh_from_scan,
                       unblock_if_possible)
from .store import StateFileError, Store


def main(argv=None) -> int:
    safe_console()
    ap = argparse.ArgumentParser(prog="python -m alat_anotasi.batch")
    ap.add_argument("--ids", type=int, nargs="*", default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)

    ws = config.WORKSPACE
    server_lock, batch_lock = ws / locks.SERVER_LOCK, ws / locks.BATCH_LOCK
    pid = locks.active_pid(server_lock, locks.pid_alive)
    if pid is not None:
        print(f"Server Alat Anotasi sedang berjalan (PID {pid}). Tutup server dulu, lalu jalankan "
              f"batch ini lagi, atau proses lewat tombol di browser. Bila yakin server sudah mati, "
              f"hapus file {server_lock}.", flush=True)
        return 2
    pid = locks.active_pid(batch_lock, locks.pid_alive)
    if pid is not None:
        print(f"Batch lain sedang berjalan (PID {pid}). Bila yakin sudah berhenti, hapus file {batch_lock}.",
              flush=True)
        return 2
    locks.acquire(batch_lock)
    try:
        return _run(args)
    finally:
        locks.release(batch_lock)


def _run(args) -> int:
    store = Store(config.WORKSPACE)
    triplets = scan_dataset(config.DATASET_ROOT)
    if args.ids:
        triplets = [t for t in triplets if t.item_id in set(args.ids)]
    todo = []
    for t in triplets:
        try:
            s = store.load(t.item_id)
        except (StateFileError, OSError) as e:
            print(f"SCN-{t.item_id:04d}: file status bermasalah, dilewati ({e})", flush=True)
            continue
        fresh = init_state(t) if s is None else refresh_from_scan(s, t)
        if fresh is not None:
            s = fresh
            store.save(s)
        elif unblock_if_possible(s):
            store.save(s)
        if needs_processing(s, args.force):
            todo.append(s.item_id)
    if not todo:
        print("Tidak ada foto yang perlu diproses.")
        return 0

    from .segment import SamSegmenter
    segmenter = SamSegmenter()
    t0 = time.time()
    failed = 0
    for i, item_id in enumerate(todo, 1):
        # Dimuat ulang tepat sebelum diproses: status bisa berubah selama batch berjalan lama.
        s = store.load(item_id)
        if s is None or not needs_processing(s, args.force):
            status = s.status if s is not None else "status hilang"
            print(f"[{i}/{len(todo)}] SCN-{item_id:04d}: dilewati ({status})", flush=True)
            continue
        try:
            process_item(s, segmenter)
            store.save(s)
        except Exception as e:  # satu foto gagal tidak boleh menghentikan batch
            failed += 1
            print(f"[{i}/{len(todo)}] SCN-{item_id:04d}: GAGAL — {str(e) or repr(e)}", flush=True)
            continue
        print(f"[{i}/{len(todo)}] SCN-{item_id:04d}: {len(s.annotations)} anotasi, {s.status}", flush=True)
    print(f"Selesai dalam {time.time() - t0:.1f} s" + (f", {failed} foto gagal" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
