"""Plusieurs vidéos analysées en même temps (--instances)."""
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pokecheck import batch

HERE = os.path.dirname(os.path.abspath(__file__))
if __name__ == "__main__":
    out = "/tmp/pc_parallel"
    shutil.rmtree(out, ignore_errors=True)
    res = os.path.join(out, "resultats")
    os.makedirs(res)
    vids = ["gb_run.mp4", "intro_b.mp4", "gb_run.mp4", "missing.mp4"]
    jobs = []
    for k, v in enumerate(vids):
        run = {"id": f"r{k}", "players": [], "time": 60.0, "version": "redblue", "video": os.path.join(HERE, v),
               "board": "test", "rank": k + 1}
        jobs.append((run, out, res, 720, f"run {k} ({v})"))
    t = time.time()
    batch.run_parallel(jobs, 3)
    st = {f: json.load(open(os.path.join(res, f)))["status"] for f in sorted(os.listdir(res))}
    print(st, f"{time.time() - t:.0f} s")
    assert st == {"r0.json": "ok", "r1.json": "ok", "r2.json": "ok", "r3.json": "erreur"}, st
    assert not [f for f in os.listdir(res) if ".tmp" in f]
    print("ok")
