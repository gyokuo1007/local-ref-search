"""Compute the body-pose feature of every image that has none yet (resumable). See pose.py.

An image where no body was found gets an empty vector (so it is not tried again).
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import connect, open_rgb  # noqa: E402
import pose  # noqa: E402


def main():
    if not pose.MODEL.exists():
        print("pose model not found, skipped:", pose.MODEL, flush=True)
        return
    con = connect()
    done = {r[0] for r in con.execute("SELECT path FROM poses")}
    todo = [r[0] for r in con.execute("SELECT path FROM images ORDER BY path") if r[0] not in done]
    print(f"{len(todo)} to analyse", flush=True)
    t0 = time.time()
    for i, p in enumerate(todo, 1):
        try:
            v = pose.pose_vector(open_rgb(p))
        except Exception as e:  # noqa: BLE001  (unreadable file: skip it)
            print("skip", p, e, flush=True)
            continue
        con.execute("INSERT OR REPLACE INTO poses VALUES (?,?)", (p, b"" if v is None else v.tobytes()))
        if i % 50 == 0:
            con.commit()
            print(f"progress {i}/{len(todo)}", flush=True)
    con.commit()
    con.close()
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
