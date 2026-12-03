"""Compute CLIP embeddings for every image that lacks one (resumable).

Two embeddings per image:
  embeddings       the centre square only (what the text search was built on)
  embeddings_full  the whole picture, padded to a square, nothing cut off (used to learn tags / find similar images)
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import onnxruntime as ort  # noqa: E402
from PIL import Image  # noqa: E402

from common import HERE, connect, open_rgb, ort_options, ort_providers  # noqa: E402

MODEL = HERE / "models" / "clip" / "visual" / "model.onnx"
SIZE = 240
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)


def _tensor(img):
    arr = (np.asarray(img, dtype=np.float32) / 255.0 - MEAN) / STD
    return np.ascontiguousarray(arr.transpose(2, 0, 1)[None])


def preprocess_crop(img):
    """Resize the shorter side to SIZE, centre-crop -> (1, 3, SIZE, SIZE)."""
    w, h = img.size
    s = SIZE / min(w, h)
    img = img.resize((max(SIZE, round(w * s)), max(SIZE, round(h * s))), Image.BICUBIC)
    left, top = (img.width - SIZE) // 2, (img.height - SIZE) // 2
    return _tensor(img.crop((left, top, left + SIZE, top + SIZE)))


def preprocess_full(img):
    """Resize the longer side to SIZE and pad to a square with the mean colour (it becomes 0 after normalising)."""
    w, h = img.size
    s = SIZE / max(w, h)
    img = img.resize((max(1, round(w * s)), max(1, round(h * s))), Image.BICUBIC)
    canvas = Image.new("RGB", (SIZE, SIZE), tuple(int(round(c * 255)) for c in MEAN))
    canvas.paste(img, ((SIZE - img.width) // 2, (SIZE - img.height) // 2))
    return _tensor(canvas)


def main():
    sess = ort.InferenceSession(str(MODEL), sess_options=ort_options(), providers=ort_providers())
    print("providers:", sess.get_providers(), flush=True)
    name = sess.get_inputs()[0].name

    def embed(x):
        v = sess.run(None, {name: x})[0][0].astype(np.float32)
        return v / (np.linalg.norm(v) + 1e-9)

    con = connect()
    have_crop = {r[0] for r in con.execute("SELECT path FROM embeddings")}
    have_full = {r[0] for r in con.execute("SELECT path FROM embeddings_full")}
    todo = [r[0] for r in con.execute("SELECT path FROM images ORDER BY path") if r[0] not in have_crop or r[0] not in have_full]
    print(f"{len(todo)} to embed", flush=True)

    t0 = time.time()
    for i, p in enumerate(todo, 1):
        try:
            img = open_rgb(p)
            if p not in have_crop:
                con.execute("INSERT OR REPLACE INTO embeddings VALUES (?,?)", (p, embed(preprocess_crop(img)).tobytes()))
            if p not in have_full:
                con.execute("INSERT OR REPLACE INTO embeddings_full VALUES (?,?)", (p, embed(preprocess_full(img)).tobytes()))
        except Exception as e:  # noqa: BLE001  (unreadable file: skip it)
            print("skip", p, e, flush=True)
            continue
        if i % 50 == 0:
            con.commit()
            print(f"progress {i}/{len(todo)}", flush=True)
    con.commit()
    con.close()
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
