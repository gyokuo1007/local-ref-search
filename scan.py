"""Register new images from every folder in roots.json (resumable).

Features are computed afterwards by embed.py.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image  # noqa: E402

from common import IMAGE_EXTS, ROOTS_PATH, connect  # noqa: E402


def main():
    roots = json.loads(ROOTS_PATH.read_text(encoding="utf-8")) if ROOTS_PATH.exists() else []
    con = connect()
    for cfg in roots:
        root = Path(cfg["path"])
        if not root.is_dir():
            print("skip (folder not found):", root, flush=True)
            continue
        known = {r[0] for r in con.execute("SELECT path FROM images")}
        files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS)
        todo = [p for p in files if str(p) not in known]
        print(f"[{cfg['name']}] found {len(files)}, new {len(todo)}", flush=True)
        # Files that vanished (deleted, moved or renamed) leave the index. Confirmed tags and "not this" marks are kept,
        # so they come back if the file returns. An empty folder is treated as a failed read, not as "everything is gone".
        present = {str(p) for p in files}
        gone = [r[0] for r in con.execute("SELECT path FROM images WHERE source=?", (cfg["name"],)) if r[0] not in present]
        if gone and not files:
            print("skip cleanup (no image found in the folder):", root, flush=True)
        elif gone:
            for table in ("embeddings", "embeddings_full", "poses", "auto_tags", "images"):
                con.executemany(f"DELETE FROM {table} WHERE path=?", [(p,) for p in gone])
            con.commit()
            print(f"[{cfg['name']}] removed {len(gone)} missing files", flush=True)
        for i, p in enumerate(todo, 1):
            try:
                with Image.open(p) as im:
                    im.verify()
            except Exception as e:  # noqa: BLE001  (corrupt file: skip it)
                print("skip", p, e, flush=True)
                continue
            con.execute(
                "INSERT OR REPLACE INTO images(path, folder, mtime, source) VALUES (?,?,?,?)",
                (str(p), str(p.relative_to(root).parent), p.stat().st_mtime, cfg["name"]),
            )
            if i % 200 == 0:
                con.commit()
                print(f"progress {i}/{len(todo)}", flush=True)
        con.commit()
    con.close()


if __name__ == "__main__":
    main()
