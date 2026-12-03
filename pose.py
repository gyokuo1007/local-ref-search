"""Body pose (17 keypoints) with RTMPose-t (ONNX, runs on this PC only), turned into a feature vector.

pose_vector(img) -> float32 vector of POSE_DIM numbers, or None when no body is found.
  Layout: x*c (17), y*c (17), c (17) for the 17 COCO keypoints, where c is the keypoint's confidence (0 = not found)
  and x, y are relative to the body: centred on the middle of the found keypoints, scaled by their extent.
mirror(v) -> the same pose seen in a mirror (left and right swapped), so a pose and its mirror image count as one.
"""
import numpy as np
from PIL import Image

from common import HERE, ort_options, ort_providers

MODEL = HERE / "models" / "pose" / "rtmpose_t.onnx"
W, H = 192, 256
MEAN = np.array([123.675, 116.28, 103.53], dtype=np.float32)
STD = np.array([58.395, 57.12, 57.375], dtype=np.float32)
POSE_DIM = 17 * 3
MIN_CONF = 0.3                      # a keypoint below this is treated as "not found"
MIN_POINTS = 5                      # fewer found keypoints than this: no pose
SWAP = [0, 2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11, 14, 13, 16, 15]

_sess = None


def _session():
    global _sess
    if _sess is None:
        import onnxruntime as ort
        _sess = ort.InferenceSession(str(MODEL), sess_options=ort_options(), providers=ort_providers())
    return _sess


def _run(img, cx, cy, bw, bh):
    """Run the network on the box (centre, size) of the picture. Returns keypoints (17, 2) in picture pixels and confidences (17,)."""
    if bw * H > bh * W:
        bh = bw * H / W
    else:
        bw = bh * W / H
    bw, bh = bw * 1.25, bh * 1.25
    crop = img.transform((W, H), Image.AFFINE, (bw / W, 0, cx - bw / 2, 0, bh / H, cy - bh / 2), resample=Image.BILINEAR)
    x = ((np.asarray(crop, dtype=np.float32) - MEAN) / STD).transpose(2, 0, 1)[None]
    sx, sy = _session().run(None, {"input": np.ascontiguousarray(x)})
    kx, ky = sx[0].argmax(1) / 2.0, sy[0].argmax(1) / 2.0           # simcc_split_ratio = 2
    conf = 0.5 * (sx[0].max(1) + sy[0].max(1))
    pts = np.stack([cx + (kx / W - 0.5) * bw, cy + (ky / H - 0.5) * bh], 1)
    return pts, conf


def _windows(w, h):
    """Boxes to look at: the whole picture, then 2x2 and 3x3 overlapping parts (a small figure is found in a close-up)."""
    yield w / 2, h / 2, w, h
    for s, n in ((0.6, 2), (0.45, 3)):
        for j in range(n):
            for i in range(n):
                yield w * (s / 2 + (1 - s) * i / (n - 1)), h * (s / 2 + (1 - s) * j / (n - 1)), w * s, h * s


def keypoints(img):
    """Look at several boxes and keep the one where the most keypoints are found, then take a closer look there."""
    w, h = img.size
    best = None
    for cx, cy, bw, bh in _windows(w, h):
        pts, conf = _run(img, cx, cy, bw, bh)
        ok = conf >= MIN_CONF
        score = (int(ok.sum()), float(conf[ok].sum()))
        if best is None or score > best[0]:
            best = (score, pts, conf)
    _, pts, conf = best
    ok = conf >= MIN_CONF
    if ok.sum() >= MIN_POINTS:
        x0, y0 = pts[ok].min(0)
        x1, y1 = pts[ok].max(0)
        if (x1 - x0) > 4 and (y1 - y0) > 4:
            pts, conf = _run(img, (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0)
    return pts, conf


def pose_vector(img):
    pts, conf = keypoints(img)
    ok = conf >= MIN_CONF
    if ok.sum() < MIN_POINTS:
        return None
    lo, hi = pts[ok].min(0), pts[ok].max(0)
    centre, scale = (lo + hi) / 2, max(float((hi - lo).max()), 1e-6)
    rel = (pts - centre) / scale
    c = np.where(ok, np.clip(conf, 0, 1), 0.0).astype(np.float32)
    rel = np.where(ok[:, None], rel, 0.0)
    return np.concatenate([rel[:, 0] * c, rel[:, 1] * c, c]).astype(np.float32)


def mirror(v):
    """The pose in a mirror: x changes sign and left/right keypoints trade places."""
    x, y, c = v[:17], v[17:34], v[34:]
    return np.concatenate([-x[SWAP], y[SWAP], c[SWAP]]).astype(np.float32)
