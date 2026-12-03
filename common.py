"""Shared pieces: paths, database access and image loading."""
import json
import os
import shutil
import sqlite3
from pathlib import Path

from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
# Everything that belongs to the person (not to the app) is in one folder, "data": to keep it when updating, or to back it
# up, copy just this folder. (Up to v1.2 these were loose in the app folder; migrate_to_data moves them in.)
DATA = HERE / "data"
DB_PATH = DATA / "illust.db"
ROOTS_PATH = DATA / "roots.json"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

# what used to be loose in the app folder (v1.2 and before). "webview" is moved by run.pyw (the window's process uses it).
OLD_LOOSE = ("illust.db", "illust.db-wal", "illust.db-shm", "roots.json", "thumbs", "board_state.json", "palette.json",
             "images", "ボード", "install.id")


def move_into_data(name):
    """Move HERE/name to DATA/name if it is still in the old place. An empty folder already in data (made too early) does
    not block it. Returns True if moved."""
    src, dst = HERE / name, DATA / name
    if not src.exists():
        return False
    if dst.is_dir() and not any(dst.iterdir()):
        dst.rmdir()
    if dst.exists():
        return False                     # both exist: keep the one in data, leave the old one as it is
    DATA.mkdir(exist_ok=True)
    try:
        os.replace(src, dst)             # same drive: a rename, instant even for big folders
    except OSError:
        shutil.move(str(src), str(dst))
    return True


def _db_is_empty(path):
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            n = sum(con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("images", "manual_tags", "manual_neg"))
        finally:
            con.close()
        return n == 0
    except sqlite3.Error:
        return False


def migrate_to_data():
    """Up to v1.2 the person's data was loose in the app folder: move it into "data" (once; nothing happens later).
    Run by the server before anything opens these files. Returns the names that were moved.
    The saved boards' default place moves too, so the board's "this came from" (proj) is pointed at the new place.
    The image paths of the built-in "images" root are rewritten by app.ensure_images_root, as when the folder is moved."""
    DATA.mkdir(exist_ok=True)
    # The new version was started once before the old files were copied in: its data is still empty (no picture, no tag),
    # so the copied old data wins. What it had is set aside (data\unused_<time>), not deleted.
    if (HERE / "illust.db").exists() and DB_PATH.exists() and _db_is_empty(DB_PATH):
        import time
        aside = DATA / ("unused_" + time.strftime("%Y%m%d-%H%M%S"))
        for n in OLD_LOOSE:
            if (HERE / n).exists() and (DATA / n).exists():
                try:
                    aside.mkdir(exist_ok=True)
                    os.replace(DATA / n, aside / n)
                except OSError:
                    pass
    moved = [n for n in OLD_LOOSE if move_into_data(n)]
    if "ボード" in moved:
        f = DATA / "board_state.json"
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            proj = d.get("proj") if isinstance(d, dict) else None
            old, new = str(HERE / "ボード"), str(DATA / "ボード")
            changed = False
            for k in ("dir", "path"):
                v = proj.get(k) if isinstance(proj, dict) else None
                if isinstance(v, str) and os.path.normcase(v).startswith(os.path.normcase(old)):
                    proj[k] = new + v[len(old):]; changed = True
            if changed:
                tmp = f.with_name(f.name + ".tmp")
                tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, f)
        except (OSError, ValueError, AttributeError):
            pass
    old_log = HERE / "server.log"        # rewritten at every start; the new one is in data
    try:
        old_log.unlink(missing_ok=True)
    except OSError:
        pass
    return moved

Image.MAX_IMAGE_PIXELS = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS images(path TEXT PRIMARY KEY, folder TEXT, mtime REAL, source TEXT);
CREATE TABLE IF NOT EXISTS embeddings(path TEXT PRIMARY KEY, vec BLOB);
CREATE TABLE IF NOT EXISTS embeddings_full(path TEXT PRIMARY KEY, vec BLOB);
CREATE TABLE IF NOT EXISTS poses(path TEXT PRIMARY KEY, vec BLOB);
CREATE TABLE IF NOT EXISTS manual_tags(path TEXT, tag TEXT, UNIQUE(path, tag));
CREATE TABLE IF NOT EXISTS manual_neg(path TEXT, tag TEXT, UNIQUE(path, tag));
CREATE TABLE IF NOT EXISTS auto_tags(path TEXT, tag TEXT, score REAL, UNIQUE(path, tag));
CREATE TABLE IF NOT EXISTS tag_order(tag TEXT PRIMARY KEY, pos INTEGER);
"""


def ort_providers():
    """The ONNX Runtime providers to ask for, for this machine: a GPU one when it is there (DirectML on Windows,
    CUDA when onnxruntime-gpu is installed), otherwise CPU. Passed to InferenceSession instead of naming DirectML
    directly, so the same code runs on Windows and Linux."""
    import onnxruntime as ort
    avail = ort.get_available_providers()
    for ep in ("DmlExecutionProvider", "CUDAExecutionProvider"):
        if ep in avail:
            return [ep, "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


def physical_cores():
    """The number of CPU cores (not threads: a core with 2 threads counts once), or None when it cannot be told."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            fn = k32.GetLogicalProcessorInformationEx
            fn.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
            fn.restype = wintypes.BOOL
            size = wintypes.DWORD(0)
            fn(0, None, ctypes.byref(size))                  # 0 = RelationProcessorCore: one record per core
            buf = ctypes.create_string_buffer(size.value)
            if not fn(0, buf, ctypes.byref(size)):
                return None
            n, off = 0, 0
            while off < size.value:                          # each record: Relationship (4 bytes), Size (4 bytes), ...
                n += 1
                off += int.from_bytes(buf.raw[off + 4:off + 8], "little")
            return n or None
        cores = set()                                        # Linux: one (package, core) pair per core
        phys = None
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as f:
            for line in f:
                k, _, v = line.partition(":")
                k = k.strip()
                if k == "physical id":
                    phys = v.strip()
                elif k == "core id":
                    cores.add((phys, v.strip()))
        return len(cores) or None
    except Exception:
        return None


def ort_options():
    """ONNX Runtime session options: one core fewer than ONNX Runtime would take by itself (all of them), so that other
    work on the PC, such as a remote desktop connection, still gets a core while the pictures are being analysed."""
    import onnxruntime as ort
    so = ort.SessionOptions()
    n = physical_cores() or os.cpu_count() or 1
    so.intra_op_num_threads = max(1, n - 1)
    return so


def connect():
    DATA.mkdir(exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.executescript(SCHEMA)
    return con


def open_rgb(path):
    """Open an image upright (EXIF), transparency flattened onto white, as RGB."""
    img = Image.open(path)
    img.load()
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        bg.alpha_composite(img)
        img = bg
    return img.convert("RGB")
