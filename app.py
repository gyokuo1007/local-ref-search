"""Local image search server (127.0.0.1 only).

run:  python -m uvicorn app:app --host 127.0.0.1 --port 8000 --app-dir .
"""
import gc
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

import numpy as np
import onnxruntime as ort
import io
import urllib.request

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from PIL import Image
from pydantic import BaseModel
from tokenizers import Tokenizer

import fewshot
import pose
from common import DATA, HERE, ROOTS_PATH, connect, migrate_to_data, open_rgb, ort_options, ort_providers

MIGRATED = migrate_to_data()        # v1.2 and before: the data was loose in the app folder (before anything below opens it)
if MIGRATED:
    print("moved into the data folder:", ", ".join(MIGRATED), flush=True)
CLIP_DIR = HERE / "models" / "clip"
THUMB_DIR = DATA / "thumbs"
STATIC_DIR = HERE / "static"
THUMB_DIR.mkdir(exist_ok=True)

# Helper processes (scan / embed / folder picker) use the console build of Python, but never show a console window,
# even when the server itself was started windowless through pythonw.
PYTHON = Path(sys.executable).with_name("python.exe")
if not PYTHON.exists():
    PYTHON = Path(sys.executable)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def pick_path(tk_code: str, tk_args, alt_cmds):
    """Open a "choose a folder / a file" dialog on this PC; returns the chosen path ("" when canceled).
    tkinter first (Windows, and Linux when python3-tk is installed); when this Python has no tkinter,
    the desktop environment's own dialogs are tried instead (Linux: zenity, kdialog)."""
    try:
        p = subprocess.run([str(PYTHON), "-I", "-X", "utf8", "-c", tk_code] + tk_args, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=600, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return ""
    out = p.stdout.strip()
    if out:
        return os.path.normpath(out)
    if "tkinter" not in p.stderr:                    # tkinter is there and ran: the person canceled
        return ""
    for cmd in alt_cmds:                             # no tkinter: zenity / kdialog
        try:
            q = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        except FileNotFoundError:
            continue                                 # that tool is not installed: try the next one
        got = q.stdout.strip()
        if got:
            return os.path.normpath(got)
        if q.returncode == 1:                        # 1 means "canceled" for these tools
            return ""
    return ""


def norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s).lower()


# --------------------------------------------------------------------------- data
POSE_WEIGHT = 0.7        # how much the body pose counts next to the picture's look when a tag is learned with "ポーズも見る"


def _unit(M):
    """Each row scaled to length 1 (rows of all zeros stay zero)."""
    n = np.linalg.norm(M, axis=1, keepdims=True)
    return np.where(n > 0, M / np.maximum(n, 1e-9), 0).astype(np.float32)


class Store:
    """Everything in memory (images, embeddings, tags). Writes go straight to SQLite."""

    def __init__(self):
        self.lock = threading.Lock()
        con = connect()
        rows = con.execute("SELECT path, folder, mtime, source FROM images ORDER BY path").fetchall()
        n = len(rows)
        self.paths = [r[0] for r in rows]
        self.folder = [r[1] or "" for r in rows]          # relative to its root; "." = directly in the root
        self.mtime = np.array([r[2] or 0 for r in rows], dtype=np.float64)
        self.source = [r[3] or "" for r in rows]          # display name of the root
        self.idx = {p: i for i, p in enumerate(self.paths)}
        # An image's id is its position in `paths`, so ids shift when images are added or removed. The page puts this
        # version in thumbnail / image URLs, so a browser never shows a cached picture for a number that now means another one.
        self.version = hashlib.sha1("\n".join(self.paths).encode("utf-8")).hexdigest()[:10]

        self.by_top = defaultdict(set)                    # top-level folder name -> idx
        for i, f in enumerate(self.folder):
            if f not in ("", "."):
                self.by_top[f.split("\\")[0]].add(i)

        self.emb = np.zeros((n, 640), dtype=np.float32)
        self.has_emb = np.zeros(n, dtype=bool)
        for p, v in con.execute("SELECT path, vec FROM embeddings"):
            i = self.idx.get(p)
            if i is not None:
                self.emb[i] = np.frombuffer(v, dtype=np.float32)
                self.has_emb[i] = True
        # The CLIP image above sees only the centre square. `feat` (used to learn tags and to find similar images) also
        # includes the whole picture (padded, nothing cut off), so hands, feet and heads near the edge count too.
        full = self.emb.copy()                           # rows without a whole-picture embedding yet: same as the centre one
        for p, v in con.execute("SELECT path, vec FROM embeddings_full"):
            i = self.idx.get(p)
            if i is not None:
                full[i] = np.frombuffer(v, dtype=np.float32)
        self.feat = np.hstack([self.emb, full]) * np.float32(1 / np.sqrt(2))
        # Body pose (pose.py): optional extra for learning a tag ("ポーズも見る"). `pose_a` / `pose_m` are the pose and its
        # mirror image, scaled so the pose counts about as much as the picture's look; rows without a body are all zero.
        pose_raw = np.zeros((n, pose.POSE_DIM), dtype=np.float32)
        self.pose_n = 0
        for p, v in con.execute("SELECT path, vec FROM poses"):
            i = self.idx.get(p)
            if i is not None and v:
                pose_raw[i] = np.frombuffer(v, dtype=np.float32)
                self.pose_n += 1
        pose_mir = np.array([pose.mirror(r) if r.any() else r for r in pose_raw], dtype=np.float32).reshape(n, pose.POSE_DIM)
        self.pose_a, self.pose_m = _unit(pose_raw) * POSE_WEIGHT, _unit(pose_mir) * POSE_WEIGHT

        self.manual = [set() for _ in range(n)]          # confirmed tags
        self.by_manual = defaultdict(set)
        for p, t in con.execute("SELECT path, tag FROM manual_tags"):
            i = self.idx.get(p)
            if i is not None:
                self.manual[i].add(t)
                self.by_manual[t].add(i)

        self.auto = [dict() for _ in range(n)]            # estimated tags: idx -> {tag: probability}
        self.by_auto = defaultdict(set)
        for p, t, s in con.execute("SELECT path, tag, score FROM auto_tags"):
            i = self.idx.get(p)
            if i is not None:
                self.auto[i][t] = s
                self.by_auto[t].add(i)

        self.neg = defaultdict(set)                       # tag -> idx marked "not this"
        for p, t in con.execute("SELECT path, tag FROM manual_neg"):
            i = self.idx.get(p)
            if i is not None:
                self.neg[t].add(i)

        self.order = dict(con.execute("SELECT tag, pos FROM tag_order"))   # order of the tag list on the left (set by dragging)
        con.close()

    def _write(self, *statements):
        con = connect()
        for sql, args in statements:
            con.execute(sql, args)
        con.commit()
        con.close()

    def _forget_auto(self, i, tag):
        self.auto[i].pop(tag, None)
        self.by_auto[tag].discard(i)
        if not self.by_auto[tag]:
            del self.by_auto[tag]

    def add_manual(self, i, tag):
        p = self.paths[i]
        with self.lock:
            self._write(
                ("INSERT OR IGNORE INTO manual_tags VALUES (?,?)", (p, tag)),
                ("DELETE FROM manual_neg WHERE path=? AND tag=?", (p, tag)),
                ("DELETE FROM auto_tags WHERE path=? AND tag=?", (p, tag)),
            )
            self.manual[i].add(tag)
            self.by_manual[tag].add(i)
            self.neg[tag].discard(i)
            self._forget_auto(i, tag)

    def del_manual(self, i, tag):
        with self.lock:
            self._write(("DELETE FROM manual_tags WHERE path=? AND tag=?", (self.paths[i], tag)))
            self.manual[i].discard(tag)
            self.by_manual[tag].discard(i)
            if not self.by_manual[tag]:
                del self.by_manual[tag]

    def add_neg(self, i, tag):
        p = self.paths[i]
        with self.lock:
            self._write(
                ("INSERT OR IGNORE INTO manual_neg VALUES (?,?)", (p, tag)),
                ("DELETE FROM auto_tags WHERE path=? AND tag=?", (p, tag)),
            )
            self.neg[tag].add(i)
            self._forget_auto(i, tag)

    def set_auto(self, tag, pairs, scope):
        """Replace the estimated `tag` inside `scope` (set of idx) with pairs [(idx, prob)]."""
        with self.lock:
            stale = [i for i in self.by_auto.get(tag, ()) if i in scope]
            self._write(
                *[("DELETE FROM auto_tags WHERE path=? AND tag=?", (self.paths[i], tag)) for i in stale],
                *[("INSERT OR REPLACE INTO auto_tags VALUES (?,?,?)", (self.paths[i], tag, p)) for i, p in pairs],
            )
            for i in stale:
                self._forget_auto(i, tag)
            for i, p in pairs:
                self.auto[i][tag] = p
                self.by_auto[tag].add(i)

    def set_order(self, tags):
        """Remember the order of the tag list. Tags that are not in `tags` go after these, by number of images."""
        with self.lock:
            self._write(("DELETE FROM tag_order", ()),
                        *[("INSERT INTO tag_order VALUES (?,?)", (t, i)) for i, t in enumerate(tags)])
            self.order = {t: i for i, t in enumerate(tags)}

    def clear_auto(self, tag):
        with self.lock:
            self._write(("DELETE FROM auto_tags WHERE tag=?", (tag,)))
            for i in list(self.by_auto.get(tag, ())):
                self._forget_auto(i, tag)


S = Store()


def tagged(tag):
    """Images carrying `tag`, confirmed or estimated."""
    return S.by_manual.get(tag, set()) | S.by_auto.get(tag, set())


def reload_store():
    global S
    S = Store()          # swap in one step so running requests never see a half-loaded store
    _score_cache.clear()


# --------------------------------------------------------------------------- text encoder
_tok = Tokenizer.from_file(str(CLIP_DIR / "textual" / "tokenizer.json"))
_tok.enable_truncation(max_length=77)
_tok.enable_padding(length=77, pad_id=_tok.token_to_id("<pad>") or 1, pad_token="<pad>")
# The text model is the only model the server itself runs (picture features and poses are computed by short-lived
# subprocesses; similar pictures and tag suggestions use the stored numbers). It takes GPU memory, which other AI apps
# on the same PC may need, so it is loaded only for a word search and let go after TEXT_IDLE seconds without one.
TEXT_IDLE = 120
_text_sess = None
_text_used = 0.0
_text_lock = threading.Lock()
_text_cache = {}


def _drop_text_model():
    global _text_sess
    while True:
        time.sleep(15)
        with _text_lock:
            if _text_sess is not None and time.monotonic() - _text_used > TEXT_IDLE:
                _text_sess = None                       # the session frees its GPU memory when it is deleted
                gc.collect()


threading.Thread(target=_drop_text_model, daemon=True).start()


def embed_text(text: str):
    global _text_sess, _text_used
    if text not in _text_cache:
        enc = _tok.encode(text)
        with _text_lock:
            if _text_sess is None:
                _text_sess = ort.InferenceSession(str(CLIP_DIR / "textual" / "model.onnx"), sess_options=ort_options(),
                                                  providers=ort_providers())
            out = _text_sess.run(None, {
                "input_ids": np.array([enc.ids], dtype=np.int32),
                "attention_mask": np.array([enc.attention_mask], dtype=np.int32),
            })[0][0].astype(np.float32)
            _text_used = time.monotonic()
        if len(_text_cache) > 500:
            _text_cache.clear()
        _text_cache[text] = out / (np.linalg.norm(out) + 1e-9)
    return _text_cache[text]


# --------------------------------------------------------------------------- query parsing
def parse_query(q, off):
    """Split a query into hard filters (folder names, tag names) and the leftover text for CLIP.

    Returns (clip_text, [sets of idx that must all match], [chips describing what was understood]).
    `off` holds keys the user switched off.
    """
    text = norm(q)
    tokens = text.split()
    filters, chips = [], []

    def take(key, idxs, kind, label):
        """If `key` appears in the query (single characters only as a whole word), consume it."""
        nonlocal text
        i = text.find(key)
        if key in off or i < 0 or (len(key) < 2 and key not in tokens):
            return
        text = text[:i] + " " * len(key) + text[i + len(key):]
        filters.append(idxs)
        chips.append({"key": key, "kind": kind, "label": label, "count": len(idxs)})

    for name in sorted(S.by_top, key=len, reverse=True):
        take(norm(name), S.by_top[name], "folder", f"フォルダ: {name}")
    for tag in sorted(set(S.by_manual) | set(S.by_auto), key=len, reverse=True):
        take(norm(tag), tagged(tag), "manual", f"タグ: {tag}")
    return re.sub(r"\s+", " ", text).strip(), filters, chips


# --------------------------------------------------------------------------- search
app = FastAPI()

# Only this app's own pages may use the server. It listens on 127.0.0.1 only, but a web page open in an ordinary browser
# on the same PC can still send requests to it:
# - Host must be this PC's own name (127.0.0.1 / localhost / [::1]). This stops "DNS rebinding", where another site's
#   name is pointed at 127.0.0.1 so that its page could read the answers (pictures, boards, folder names).
# - A request that changes something (anything but GET / HEAD / OPTIONS) is refused when the browser says it comes from
#   any other page (Origin is not this app's own, or Sec-Fetch-Site is not same-origin), also another program's page
#   on this PC. Browsers always send these for such requests; requests without them (run.pyw, scripts on this PC) are
#   allowed.
LOCAL_NAMES = {"127.0.0.1", "localhost", "[::1]"}


def _host_name(value):
    v = (value or "").strip().lower()
    if v.startswith("["):
        return v[: v.find("]") + 1] if "]" in v else v
    return v.rsplit(":", 1)[0] if v.count(":") == 1 else v


@app.middleware("http")
async def only_local_pages(request: Request, call_next):
    from fastapi.responses import PlainTextResponse
    if _host_name(request.headers.get("host")) not in LOCAL_NAMES:
        return PlainTextResponse("このアプリは、このPCの中からだけ使えます。", status_code=403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        host = (request.headers.get("host") or "").strip().lower()
        # same origin only: also not another program's page on this PC (for example localhost:3000)
        if origin is not None and origin.strip().lower() != "http://" + host:
            return PlainTextResponse("ほかのサイトからの操作は受け付けません。", status_code=403)
        if request.headers.get("sec-fetch-site") not in (None, "same-origin", "none"):
            return PlainTextResponse("ほかのサイトからの操作は受け付けません。", status_code=403)
    return await call_next(request)


def mask_of(idxs):
    m = np.zeros(len(S.paths), dtype=bool)
    if idxs:
        m[list(idxs)] = True
    return m


def filter_mask(source, folder):
    """Images inside the chosen root and (optionally) folder, subfolders included."""
    mask = np.ones(len(S.paths), dtype=bool)
    if source:
        mask &= np.array([s == source for s in S.source], dtype=bool)
    if folder:
        sub = folder + "\\"
        mask &= np.array([f == folder or f.startswith(sub) for f in S.folder], dtype=bool)
    return mask


def items_of(order):
    return [{"id": int(i)} for i in order]


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/icon.png")
def icon_png():
    """512px icon. The app window's taskbar icon is taken from here (the .ico's small sizes look blurry when enlarged)."""
    return FileResponse(HERE / "icon.png", media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/favicon.ico")
def favicon():
    """The tab icon: the same icon as the shortcut."""
    return FileResponse(HERE / "icon.ico", media_type="image/x-icon", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/board")
def board():
    return FileResponse(STATIC_DIR / "board.html", headers={"Cache-Control": "no-cache"})


# --------------------------------------------------------------------------- board projects (saved boards)
# A saved board is one small JSON file, "<name>.board.json". It holds the pictures' paths and where / how big / how turned they
# are (not the pictures themselves). Default place: the "ボード" folder inside the data folder (made when first needed).
BOARD_DIR = DATA / "ボード"
BOARD_EXT = ".board.json"
_BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


def _board_folder(d: str) -> Path:
    d = (d or "").strip().strip('"')
    p = Path(d) if d else BOARD_DIR
    if not p.is_absolute():
        raise HTTPException(400, "保存場所は、フォルダのフルパスで指定してください")
    return p


def _board_name(n: str) -> str:
    n = _BAD_NAME.sub("", (n or "").strip()).strip(" .")
    if n.lower().endswith(BOARD_EXT):
        n = n[: -len(BOARD_EXT)].strip(" .")
    if not n:
        raise HTTPException(400, "名前を入力してください")
    n = n[:100]
    return n + "_" if n.split(".")[0].upper() in _RESERVED else n


def _clean_items(items):
    """Keep only the fields the board uses, with sane types. Two kinds: pictures (path ...) and text cards (type "text").
    Either may carry g, a group id (items with the same g are selected and moved together)."""
    def num(v, default):                # a broken number (missing, null, NaN) becomes the default: the item is kept
        try:
            f = float(v)
        except (TypeError, ValueError):
            return default
        return f if f == f and abs(f) != float("inf") else default

    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        is_text = it.get("type") == "text"
        if not is_text and (not isinstance(it.get("path"), str) or not it["path"]):
            continue
        try:
            item = {"id": str(it.get("id") or ""), "x": num(it.get("x"), 0), "y": num(it.get("y"), 0),
                    "w": num(it.get("w"), 240 if is_text else 320) or (240 if is_text else 320), "r": num(it.get("r"), 0)}
            if is_text:
                item.update(type="text", text=str(it.get("text") or "")[:20000], fs=float(it.get("fs") or 18))
                if isinstance(it.get("html"), str):          # rich text (the page cleans it again before showing it)
                    item["html"] = it["html"][:100000]
                if isinstance(it.get("bg"), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", it["bg"]):
                    item["bg"] = it["bg"]
            else:
                c = [float(v) for v in (it.get("c") or [0, 0, 0, 0])][:4]
                if len(c) != 4:
                    c = [0, 0, 0, 0]
                item.update(path=it["path"], fx=-1 if float(it.get("fx", 1)) < 0 else 1,
                            ar=float(it["ar"]) if it.get("ar") else 0, c=c)
                if it.get("pr"):                               # the picture's own turn inside its box (set while trimming)
                    item["pr"] = float(it["pr"])
            if it.get("g"):
                item["g"] = str(it["g"])[:64]
            out.append(item)
        except (TypeError, ValueError):
            continue
    return out


# The board on screen is saved automatically in this folder ("board_state.json"): the pictures (paths, where / how big / how
# turned / trimmed) and which saved file it came from ("proj"). It used to live in the browser (localStorage), which every copy
# of the app shares (they all run at http://127.0.0.1:8000) and which is lost when the browser's data is cleared.
BOARD_STATE = DATA / "board_state.json"
LEGACY_ID = DATA / "install.id"      # a short-lived version kept the browser data under "board@<this id>"; read once to move it


class BoardState(BaseModel):
    items: list = []
    proj: dict = {}


def _clean_proj(p):
    p = p if isinstance(p, dict) else {}
    return {k: str(p.get(k) or "") for k in ("dir", "name", "path", "sig")}


@app.get("/api/board/state")
def board_state_get():
    try:
        d = json.loads(BOARD_STATE.read_text(encoding="utf-8"))
        return {"exists": True, "items": _clean_items(d.get("items")), "proj": _clean_proj(d.get("proj"))}
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError):
        pass                                     # a broken file: start empty (the page may bring the browser's old data)
    try:
        legacy = LEGACY_ID.read_text(encoding="ascii").strip()
    except OSError:
        legacy = ""
    return {"exists": False, "items": [], "proj": _clean_proj({}), "legacy_id": legacy if re.fullmatch(r"[0-9a-f]{12}", legacy) else ""}


@app.post("/api/board/state")
def board_state_put(b: BoardState):
    data = {"app": "資料検索-board-state", "version": 1, "items": _clean_items(b.items), "proj": _clean_proj(b.proj)}
    tmp = BOARD_STATE.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, BOARD_STATE)                 # never leaves a half-written file
    except OSError as e:
        raise HTTPException(500, f"ボードを保存できませんでした: {e}")
    LEGACY_ID.unlink(missing_ok=True)                # moved: no longer needed
    return {"ok": True}

# The colour presets of the text cards' formatting bar (text colour / marker), shared by every board. The person can add,
# remove and reorder them; kept in this folder ("palette.json").
PALETTE = DATA / "palette.json"
DEFAULT_PALETTE = {"fore": ["#1d1d1d", "#e03131", "#f08c00", "#2f9e44", "#1971c2", "#7048e8", "#868e96", "#ffffff"],
                   "hilite": ["#ffe066", "#b2f2bb", "#a5d8ff", "#ffc9c9", "#e5dbff", "#ffd8a8"]}


def _clean_palette(d):
    out = {}
    for k in ("fore", "hilite"):
        v = d.get(k) if isinstance(d, dict) else None
        if not isinstance(v, list):
            out[k] = list(DEFAULT_PALETTE[k]); continue
        seen, cols = set(), []
        for c in v:
            if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) and c.lower() not in seen:
                seen.add(c.lower()); cols.append(c.lower())
        out[k] = cols[:48]
    return out


class PaletteBody(BaseModel):
    fore: list = []
    hilite: list = []


@app.get("/api/board/palette")
def palette_get():
    try:
        return _clean_palette(json.loads(PALETTE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {k: list(v) for k, v in DEFAULT_PALETTE.items()}


@app.post("/api/board/palette")
def palette_put(b: PaletteBody):
    d = _clean_palette({"fore": b.fore, "hilite": b.hilite})
    tmp = PALETTE.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, PALETTE)
    except OSError as e:
        raise HTTPException(500, f"色を保存できませんでした: {e}")
    return d


class BoardSave(BaseModel):
    dir: str = ""
    name: str
    items: list = []           # anything that is not a proper picture entry is dropped by _clean_items
    overwrite: bool = False


@app.post("/api/board/save")
def board_save(b: BoardSave):
    folder, name = _board_folder(b.dir), _board_name(b.name)
    target = folder / (name + BOARD_EXT)
    if target.exists() and not b.overwrite:
        raise HTTPException(409, "同じ名前のボードがあります")
    items = _clean_items(b.items)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(json.dumps({"app": "資料検索-board", "version": 1, "name": name,
                                   "saved": time.strftime("%Y-%m-%dT%H:%M:%S"), "items": items}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, target)
    except OSError as e:
        raise HTTPException(400, f"保存できませんでした: {e.strerror or e}")
    return {"path": str(target), "dir": str(folder), "name": name, "count": len(items)}


@app.get("/api/board/list")
def board_list(dir: str = ""):
    folder = _board_folder(dir)
    files = []
    if folder.is_dir():
        for f in sorted(folder.glob("*" + BOARD_EXT), key=lambda q: q.stat().st_mtime, reverse=True)[:300]:
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                count = len(d.get("items", [])) if isinstance(d, dict) else 0
            except (OSError, ValueError):
                continue
            files.append({"name": f.name[: -len(BOARD_EXT)], "path": str(f), "mtime": f.stat().st_mtime, "count": count})
    return {"dir": str(folder), "default": str(BOARD_DIR), "files": files}


@app.get("/api/board/load")
def board_load(path: str):
    f = Path(path)
    if not f.name.lower().endswith(BOARD_EXT) or not f.is_file():
        raise HTTPException(404, "ボードのファイルが見つかりません")
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(400, "ボードのファイルを読めませんでした")
    items = _clean_items(d.get("items") if isinstance(d, dict) else None)
    return {"name": f.name[: -len(BOARD_EXT)], "dir": str(f.parent), "items": items,
            "unregistered": sum(1 for it in items if "path" in it and not it["path"].startswith(DROP_PREFIX) and it["path"] not in S.idx)}      # pictures the search no longer knows (they cannot be shown)


class PickDir(BaseModel):
    initial: str = ""


def boards_start(initial: str) -> str:
    """Where a board dialog opens: the last place used, then the app's board folder, then the home folder.
    (The app's own folder is no use for the person: it holds program files, not their boards.)"""
    for p in (initial, str(BOARD_DIR) if BOARD_DIR.is_dir() else "", str(Path.home())):
        if p and Path(p).is_dir():
            return p
    return str(Path.home())


@app.post("/api/board/pickfile")
def board_pickfile(b: PickDir):
    """Open the file picker (showing only saved boards) and return the chosen file's path."""
    code = (
        "import sys, tkinter as tk\nfrom tkinter import filedialog\n"
        "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
        "print(filedialog.askopenfilename(parent=r, title='開くボードを選んでください', initialdir=sys.argv[1] or None, "
        "filetypes=[('保存したボード (*.board.json)', '*.board.json'), ('すべてのファイル', '*.*')]))\n"
    )
    start = boards_start(b.initial)
    alt = [["zenity", "--file-selection", "--title=開くボードを選んでください",
            "--file-filter=保存したボード *.board.json", "--file-filter=すべてのファイル *", f"--filename={start}/"],
           ["kdialog", "--getopenfilename", start, "*.board.json *.json"]]
    return {"path": pick_path(code, [start], alt)}


@app.post("/api/board/pickdir")
def board_pickdir(b: PickDir):
    """Open the folder picker (for the board's save place) and return the chosen path."""
    code = (
        "import sys, tkinter as tk\nfrom tkinter import filedialog\n"
        "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
        "print(filedialog.askdirectory(parent=r, title='ボードの保存場所を選んでください', initialdir=sys.argv[1] or None, mustexist=False))\n"
    )
    start = boards_start(b.initial)
    alt = [["zenity", "--file-selection", "--directory", "--title=ボードの保存場所を選んでください", f"--filename={start}/"],
           ["kdialog", "--getexistingdirectory", start]]
    return {"path": pick_path(code, [start], alt)}


@app.get("/api/search")
def search(q: str = "", tags: str = "", source: str = "", folder: str = "", off: str = "",
           offset: int = 0, limit: int = 60):
    mask = filter_mask(source, folder)
    clip_text, chips = "", []
    if q.strip():
        clip_text, filters, chips = parse_query(q, {norm(x) for x in off.split(",") if x})
        for idxs in filters:
            mask &= mask_of(idxs)
    for tag in [t for t in tags.split(",") if t]:
        mask &= mask_of(tagged(tag))

    score = np.zeros(len(S.paths), dtype=np.float32)
    if clip_text:
        score = (S.emb @ embed_text(clip_text)) * S.has_emb
    cand = np.where(mask)[0]
    rank = score if clip_text else S.mtime          # no words -> newest first
    order = cand[np.argsort(-rank[cand], kind="stable")]
    return {"total": int(len(order)), "items": items_of(order[offset: offset + limit]),
            "interpreted": chips, "clip_text": clip_text, "ver": S.version}


@app.get("/api/similar/{i}")
def similar(i: int, source: str = "", folder: str = "", offset: int = 0, limit: int = 60):
    if not 0 <= i < len(S.paths) or not S.has_emb[i]:
        raise HTTPException(404)
    sims = S.feat @ S.feat[i]
    mask = filter_mask(source, folder) & S.has_emb
    mask[i] = False
    cand = np.where(mask)[0]
    order = cand[np.argsort(-sims[cand], kind="stable")]
    return {"total": int(len(order)), "items": items_of(order[offset: offset + limit]), "ver": S.version}


@app.get("/api/image/{i}")
def image_info(i: int):
    if not 0 <= i < len(S.paths):
        raise HTTPException(404)
    return {
        "name": Path(S.paths[i]).name,
        "path": S.paths[i],
        "folder": S.folder[i],
        "manual": sorted(S.manual[i]),
        "estimated": [{"tag": t, "prob": round(p, 2)} for t, p in sorted(S.auto[i].items(), key=lambda kv: -kv[1])],
    }


@app.post("/api/image/{i}/reveal")
def reveal(i: int):
    """Open the image's folder with the file selected (Explorer on Windows, the file manager on Linux)."""
    if not 0 <= i < len(S.paths):
        raise HTTPException(404)
    path = os.path.normpath(S.paths[i])
    if not os.path.exists(path):
        raise HTTPException(404, "ファイルが見つかりません。移動または削除された可能性があります。")
    if os.name == "nt":
        subprocess.Popen(f'explorer /select,"{path}"')     # one string: Explorer wants the quotes around the path only
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])     # no "select" in the Linux file managers: open the folder
    return {"ok": True}


@app.get("/api/facets")
def facets(source: str = ""):
    per_source = defaultdict(int)
    per_folder = defaultdict(int)        # folder path -> images at or below it (only for the chosen source)
    trees = defaultdict(lambda: defaultdict(int))     # the same for every source (the place menu opens folders of all of them)
    for s, f in zip(S.source, S.folder):
        per_source[s] += 1
        if f not in ("", "."):
            parts = f.split("\\")
            for k in range(1, len(parts) + 1):
                p = "\\".join(parts[:k])
                trees[s][p] += 1
                if s == source:
                    per_folder[p] += 1
    manual = [{"tag": t, "count": len(S.by_manual.get(t, ())), "est": len(S.by_auto.get(t, ()))}
              for t in set(S.by_manual) | set(S.by_auto)]
    # tags the user has placed by dragging come first, in that order; the others follow, most images first
    manual.sort(key=lambda x: (0, S.order[x["tag"]], "") if x["tag"] in S.order
                else (1, -(x["count"] + x["est"]), x["tag"]))
    return {
        "sources": [{"name": s, "count": c} for s, c in per_source.items() if s],
        "folders": [{"path": p, "count": c, "depth": p.count("\\")} for p, c in sorted(per_folder.items())],
        "trees": {s: [{"path": p, "count": c, "depth": p.count("\\")} for p, c in sorted(t.items())] for s, t in trees.items() if s},
        "manual": manual,
    }


# --------------------------------------------------------------------------- tags
class ItemTag(BaseModel):
    id: int
    tag: str


def check_item(b: ItemTag):
    tag = b.tag.strip()
    if not tag or not 0 <= b.id < len(S.paths):
        raise HTTPException(400)
    return tag


@app.post("/api/manual")
def add_manual(b: ItemTag):
    S.add_manual(b.id, check_item(b))
    return {"ok": True}


@app.post("/api/manual/delete")
def del_manual(b: ItemTag):
    S.del_manual(b.id, check_item(b))
    return {"ok": True}


@app.post("/api/auto/confirm")
def auto_confirm(b: ItemTag):
    S.add_manual(b.id, check_item(b))        # estimated -> confirmed
    return {"ok": True}


@app.post("/api/auto/reject")
def auto_reject(b: ItemTag):
    S.add_neg(b.id, check_item(b))           # "not this"; also drops the estimate
    return {"ok": True}


class TagOrder(BaseModel):
    tags: list[str]


@app.post("/api/tag_order")
def tag_order(b: TagOrder):
    seen, tags = set(), []
    for t in b.tags:
        t = t.strip()
        if t and t not in seen:
            seen.add(t)
            tags.append(t)
    S.set_order(tags)
    return {"ok": True}


# --------------------------------------------------------------------------- learn from examples
_score_cache = {}


def _score_with_pose(pos, neg):
    """Learn from the picture's look plus the body pose. Every example is also used mirrored (a pose and its mirror image are
    the same pose), and an image's score is the better of its two readings."""
    n = len(S.paths)
    E = np.vstack([np.hstack([S.feat, S.pose_a]), np.hstack([S.feat, S.pose_m])])
    valid = np.r_[S.has_emb, S.has_emb]
    scores, mode = fewshot.score_by_examples(E, valid, list(pos) + [i + n for i in pos], list(neg) + [i + n for i in neg])
    return np.maximum(scores[:n], scores[n:]), mode


def get_scores(tag, use_pose=False):
    """Train on the confirmed examples of `tag` (cached until the examples change)."""
    pos = tuple(sorted(S.by_manual.get(tag, ())))
    neg = tuple(sorted(S.neg.get(tag, ())))
    if not pos:
        raise HTTPException(400, "このタグを付けた画像がありません")
    use_pose = bool(use_pose) and S.pose_n > 0
    key = (tag, pos, neg, use_pose)
    if key not in _score_cache:
        if len(_score_cache) >= 6:
            _score_cache.pop(next(iter(_score_cache)))
        _score_cache[key] = _score_with_pose(pos, neg) if use_pose else fewshot.score_by_examples(S.feat, S.has_emb, list(pos), list(neg))
    scores, mode = _score_cache[key]
    return scores, mode, pos, neg


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def candidates(tag, source, folder, use_pose=False):
    """Images in scope that are not yet judged for `tag` (neither confirmed nor "not this")."""
    scores, mode, pos, neg = get_scores(tag, use_pose)
    mask = filter_mask(source, folder) & S.has_emb
    for i in pos + neg:
        mask[i] = False
    return scores, mode, pos, neg, np.where(mask)[0]


@app.get("/api/suggest")
def suggest(tag: str, source: str = "", folder: str = "", limit: int = 60, threshold: float = 0.95,
            view: str = "top", pose: int = 0):
    """Candidates for `tag`. view=top: most likely first. view=border: just above `threshold`, least sure first.
    pose=1: also look at the body pose (needs the pose data, see S.pose_n)."""
    scores, mode, pos, neg, cand = candidates(tag, source, folder, bool(pose))
    prob = sigmoid(scores) if mode == "classifier" else None
    n_above = int((prob[cand] >= threshold).sum()) if prob is not None else 0
    if view == "border" and prob is not None:
        sel = cand[prob[cand] >= threshold]
        order = sel[np.argsort(prob[sel], kind="stable")][:limit]
    else:
        order = cand[np.argsort(-scores[cand], kind="stable")][:limit]
    items = items_of(order)
    for it in items:
        it["est"] = tag in S.auto[it["id"]]
        it["prob"] = round(float(prob[it["id"]]), 3) if prob is not None else None
    return {"mode": mode, "n_pos": len(pos), "n_neg": len(neg), "total": int(len(cand)),
            "n_above": n_above, "n_est": len(S.by_auto.get(tag, ())), "items": items, "ver": S.version,
            "pose_n": S.pose_n, "pose_used": bool(pose) and S.pose_n > 0}


@app.get("/api/autotag/count")
def autotag_count(tag: str, threshold: float = 0.95, source: str = "", folder: str = "", pose: int = 0):
    scores, mode, pos, neg, cand = candidates(tag, source, folder, bool(pose))
    n = int((sigmoid(scores[cand]) >= threshold).sum()) if mode == "classifier" else 0
    return {"mode": mode, "n_above": n, "n_est": len(S.by_auto.get(tag, ()))}


class AutoTag(BaseModel):
    tag: str
    threshold: float = 0.95
    source: str = ""
    folder: str = ""
    pose: int = 0


@app.post("/api/autotag")
def autotag(b: AutoTag):
    """Give the estimated tag to every image in scope whose confidence >= threshold."""
    scores, mode, pos, neg, cand = candidates(b.tag, b.source, b.folder, bool(b.pose))
    if mode != "classifier":
        raise HTTPException(400, "見本が3枚以上必要です")
    prob = sigmoid(scores)
    sel = cand[prob[cand] >= b.threshold]
    S.set_auto(b.tag, [(int(i), float(prob[i])) for i in sel], {int(i) for i in cand})
    return {"n": int(len(sel)), "n_est": len(S.by_auto.get(b.tag, ()))}


class TagOnly(BaseModel):
    tag: str


@app.post("/api/autotag/clear")
def autotag_clear(b: TagOnly):
    S.clear_auto(b.tag)
    return {"ok": True}


class Review(BaseModel):
    tag: str
    add: list[int] = []
    reject: list[int] = []


@app.post("/api/review")
def review(b: Review):
    tag = b.tag.strip()
    if not tag:
        raise HTTPException(400)
    n = len(S.paths)
    for i in b.add:
        if 0 <= i < n:
            S.add_manual(i, tag)
    for i in b.reject:
        if 0 <= i < n:
            S.add_neg(i, tag)
    return {"ok": True}


# --------------------------------------------------------------------------- folder management
JOB = {"running": False, "phase": "", "done": 0, "total": 0, "error": ""}
_job_lock = threading.Lock()
_PROGRESS = re.compile(r"^progress (\d+)/(\d+)")
BUSY = "いま別の取り込みが動いています。終わってからもう一度どうぞ。"


def read_roots():
    return json.loads(ROOTS_PATH.read_text(encoding="utf-8")) if ROOTS_PATH.exists() else []


def write_roots(roots):
    ROOTS_PATH.write_text(json.dumps(roots, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_step(script, phase):
    JOB.update(phase=phase, done=0, total=0)
    proc = subprocess.Popen(
        [str(PYTHON), "-I", "-X", "utf8", str(HERE / script)],
        cwd=str(HERE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
        creationflags=NO_WINDOW,
    )
    for line in proc.stdout:
        m = _PROGRESS.match(line.strip())
        if m:
            JOB.update(done=int(m.group(1)), total=int(m.group(2)))
    return proc.wait()


def job_main():
    try:
        for script, phase in (("scan.py", "画像を登録中"), ("embed.py", "特徴を計算中"), ("posefeat.py", "ポーズを解析中")):
            if run_step(script, phase) != 0:
                JOB["error"] = f"{script} が失敗しました"
                break
        reload_store()
    except Exception as e:  # noqa: BLE001
        JOB["error"] = str(e)
    finally:
        JOB.update(running=False, phase="")
        global _refresh_pending
        if _refresh_pending:                 # pictures were dropped while this job ran: look again
            _refresh_pending = False
            request_refresh()


_refresh_pending = False
_refresh_timer = None


def request_refresh(delay: float = 3.0):
    """An import a few seconds from now (pictures dropped onto the board): several drops in a row make one import;
    if an import is running, another one follows it."""
    global _refresh_timer, _refresh_pending
    if JOB["running"]:
        _refresh_pending = True
        return
    if _refresh_timer:
        _refresh_timer.cancel()

    def go():
        global _refresh_pending
        try:
            start_job()
        except HTTPException:
            _refresh_pending = True
    _refresh_timer = threading.Timer(delay, go)
    _refresh_timer.daemon = True
    _refresh_timer.start()


def start_job():
    with _job_lock:
        if JOB["running"]:
            raise HTTPException(409, BUSY)
        JOB.update(running=True, phase="準備中", done=0, total=0, error="")
    threading.Thread(target=job_main, daemon=True).start()


def _code_sig() -> str:
    """A fingerprint of the server code and the pages. Read once at start; asked again by the pages (/api/version) so that
    an app that was updated while it was running can say "restart me" (the server keeps the old code until restarted)."""
    h = hashlib.sha1()
    for f in (HERE / "app.py", STATIC_DIR / "index.html", STATIC_DIR / "board.html"):
        try:
            h.update(f.read_bytes())
        except OSError:
            pass
    return h.hexdigest()[:12]


STARTED_SIG = _code_sig()


@app.get("/api/version")
def version():
    return {"started": STARTED_SIG, "now": _code_sig()}


@app.get("/api/job")
def job_status():
    return dict(JOB)


@app.get("/api/roots")
def roots_list():
    counts, tags, est, neg = (defaultdict(int) for _ in range(4))
    for i, s in enumerate(S.source):
        counts[s] += 1
        tags[s] += len(S.manual[i])          # confirmed tags put on this folder's images
        est[s] += len(S.auto[i])             # estimated tags
    for idxs in S.neg.values():              # "not this" records
        for i in idxs:
            neg[S.source[i]] += 1
    return {
        "roots": [{"name": r["name"], "path": r["path"], "exists": Path(r["path"]).is_dir(), "builtin": bool(r.get("builtin")),
                   "count": counts.get(r["name"], 0), "tags": tags.get(r["name"], 0),
                   "est": est.get(r["name"], 0), "neg": neg.get(r["name"], 0)} for r in read_roots()],
        "job": dict(JOB),
    }


@app.post("/api/roots/pick")
def roots_pick(title: str = "", start: str = ""):
    """Open the folder picker on this PC and return the chosen path (title / start folder: optional)."""
    code = (
        "import sys, tkinter as tk\nfrom tkinter import filedialog\n"
        "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
        "print(filedialog.askdirectory(parent=r, title=sys.argv[1], initialdir=sys.argv[2] or None))\n"
    )
    start = start if start and Path(start).is_dir() else str(Path.home())   # always open somewhere the person knows
    t = title or "検索に追加するフォルダを選んでください"
    alt = [["zenity", "--file-selection", "--directory", f"--title={t}", f"--filename={start}/"],
           ["kdialog", "--getexistingdirectory", start]]
    return {"path": pick_path(code, [t, start], alt)}


class RootBody(BaseModel):
    path: str = ""
    name: str = ""
    purge: bool = False        # remove: also erase the tags, "not this" records, estimates and thumbnails of its images
    force: bool = False        # relocate: go ahead even if none of the pictures were found at the new place


@app.post("/api/roots/add")
def roots_add(b: RootBody):
    p = Path(b.path.strip().strip('"'))
    if not b.path.strip() or not p.is_dir():
        raise HTTPException(400, "フォルダが見つかりません。パスを確かめてください。")
    roots = read_roots()
    new = os.path.normcase(os.path.abspath(p))
    for r in roots:
        old = os.path.normcase(os.path.abspath(r["path"]))
        if new == old or new.startswith(old + os.sep) or old.startswith(new + os.sep):
            raise HTTPException(400, f"登録済みの「{r['name']}」と重なっています。")
    if JOB["running"]:
        raise HTTPException(409, BUSY)
    base = b.name.strip() or p.name or str(p)
    taken, name, n = {r["name"] for r in roots}, base, 2
    while name in taken:
        name, n = f"{base} ({n})", n + 1
    write_roots(roots + [{"name": name, "path": str(p)}])
    start_job()
    return {"ok": True}


def _prefix(p: str) -> str:
    """A folder path as stored, ending with exactly one separator (so "D:\\a" does not match "D:\\ab")."""
    s = str(Path(p))
    return s if s.endswith(os.sep) else s + os.sep


PATH_TABLES_KEYED = ("images", "embeddings", "embeddings_full", "poses")      # path is the primary key
PATH_TABLES_PAIRS = ("manual_tags", "manual_neg", "auto_tags")                # (path, tag) is unique


def _rebase_board_file(f: Path, old: str, new: str) -> int:
    """Point the pictures of one board file (board_state.json or a saved *.board.json) at the new place. Returns how many."""
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    n = 0
    for it in d.get("items", []) if isinstance(d, dict) else []:
        if isinstance(it, dict) and isinstance(it.get("path"), str) and it["path"].startswith(old):
            it["path"] = new + it["path"][len(old):]; n += 1
    if n:
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, f)
    return n


@app.post("/api/roots/relocate")
def roots_relocate(b: RootBody):
    """The folder of a registered root was moved (another drive, another PC, a renamed folder): point everything at the new
    place instead of importing it again. Rewrites the image paths in every table (features, tags, "not this" marks,
    estimates), renames the thumbnails, updates the board (board_state.json and the saved boards in the default folder),
    then looks for differences (a normal refresh: only files that really changed are processed)."""
    if JOB["running"]:
        raise HTTPException(409, BUSY)
    roots = read_roots()
    r = next((x for x in roots if x["name"] == b.name), None)
    if r is None:
        raise HTTPException(404, "そのフォルダは登録されていません。")
    if r.get("builtin"):
        raise HTTPException(400, "このフォルダ（ボードに貼った画像の置き場所）は、アプリのフォルダと一緒に、自動で動きます。")
    p = Path(b.path.strip().strip('"'))
    if not b.path.strip() or not p.is_dir():
        raise HTTPException(400, "新しい場所のフォルダが見つかりません。パスを確かめてください。")
    newn = os.path.normcase(os.path.abspath(p))
    for x in roots:
        if x is r:
            continue
        o = os.path.normcase(os.path.abspath(x["path"]))
        if newn == o or newn.startswith(o + os.sep) or o.startswith(newn + os.sep):
            raise HTTPException(400, f"登録済みの「{x['name']}」と重なっています。")
    old, new = _prefix(r["path"]), _prefix(str(p))
    if os.path.normcase(old) == os.path.normcase(new):
        raise HTTPException(400, "いまと同じ場所です。")
    con = connect()
    paths = [row[0] for row in con.execute("SELECT path FROM images WHERE source=?", (r["name"],))]
    mine = [q for q in paths if q.startswith(old)]
    # are the same pictures really there? (checked on up to 300 of them; a refresh afterwards handles the rest)
    sample = mine[:: max(1, len(mine) // 300)][:300]
    found = sum(1 for q in sample if os.path.isfile(new + q[len(old):]))
    if sample and found == 0 and not b.force:
        con.close()
        raise HTTPException(400, f"新しい場所に、このフォルダの画像が見つかりませんでした（{len(sample)}枚を確かめました）。"
                                 "フォルダの中の階層が同じか、確かめてください。")
    n = ln = len(old)
    for t in PATH_TABLES_KEYED:
        con.execute(f"UPDATE OR REPLACE {t} SET path = ? || substr(path, ?) WHERE substr(path, 1, ?) = ?", (new, n + 1, ln, old))
    for t in PATH_TABLES_PAIRS:     # a row already at the new place wins; the old duplicate is dropped
        con.execute(f"UPDATE OR IGNORE {t} SET path = ? || substr(path, ?) WHERE substr(path, 1, ?) = ?", (new, n + 1, ln, old))
        con.execute(f"DELETE FROM {t} WHERE substr(path, 1, ?) = ?", (ln, old))
    con.commit()
    con.close()
    renamed = 0
    for q in mine:                  # thumbnails are named after the image path
        a = THUMB_DIR / (hashlib.sha1(q.encode("utf-8")).hexdigest() + ".jpg")
        z = THUMB_DIR / (hashlib.sha1((new + q[len(old):]).encode("utf-8")).hexdigest() + ".jpg")
        if a.exists() and not z.exists():
            try:
                a.rename(z); renamed += 1
            except OSError:
                pass
    board = _rebase_board_file(BOARD_STATE, old, new)
    saved = sum(_rebase_board_file(f, old, new) > 0 for f in BOARD_DIR.glob("*.board.json")) if BOARD_DIR.is_dir() else 0
    r["path"] = str(p)
    write_roots(roots)
    reload_store()
    start_job()                     # pick up what differs (new / removed files); unchanged files are not processed again
    return {"ok": True, "images": len(mine), "checked": len(sample), "found": found, "thumbs": renamed,
            "board": board, "saved_boards": saved}


@app.post("/api/roots/refresh")
def roots_refresh():
    start_job()
    return {"ok": True}


@app.post("/api/roots/remove")
def roots_remove(b: RootBody):
    """Remove a folder from the search index (purge=False), or unregister it completely (purge=True).
    Image files on disk are never touched."""
    if JOB["running"]:
        raise HTTPException(409, "取り込み中は外せません。終わってからもう一度どうぞ。")
    roots = read_roots()
    if not any(r["name"] == b.name for r in roots):
        raise HTTPException(404, "そのフォルダは登録されていません。")
    if any(r["name"] == b.name and r.get("builtin") for r in roots):
        raise HTTPException(400, "このフォルダ（ボードに貼った画像の置き場所）は、外せません。")
    con = connect()
    tables = ["embeddings", "embeddings_full", "poses", "auto_tags"] + (["manual_tags", "manual_neg"] if b.purge else [])
    paths = [r[0] for r in con.execute("SELECT path FROM images WHERE source=?", (b.name,))] if b.purge else []
    for table in tables:
        con.execute(f"DELETE FROM {table} WHERE path IN (SELECT path FROM images WHERE source=?)", (b.name,))
    con.execute("DELETE FROM images WHERE source=?", (b.name,))
    if b.purge:       # forget the position of tags that no longer exist anywhere
        con.execute("DELETE FROM tag_order WHERE tag NOT IN (SELECT tag FROM manual_tags UNION SELECT tag FROM auto_tags)")
    con.commit()
    con.close()
    for p in paths:   # thumbnails (a cache, named after the image path)
        (THUMB_DIR / (hashlib.sha1(p.encode("utf-8")).hexdigest() + ".jpg")).unlink(missing_ok=True)
    write_roots([r for r in roots if r["name"] != b.name])
    reload_store()
    return {"ok": True}


# --------------------------------------------------------------------------- stop with the browser
# Every open page pings now and then and says goodbye when it is closed. When no page is left (and no import is
# running) the server exits, so closing the browser also stops the server.
GRACE = 10              # seconds to wait after the last page closed (a reload comes back within this time)
STALE = 180             # a page that never said goodbye (crash) counts as closed after this long
NEVER_OPENED = 300      # exit if no page ever connected (for example the browser failed to open)
KEEP_ALIVE = bool(os.environ.get("ILLUST_KEEP_ALIVE"))      # testing: never stop by itself
_pages = {}             # page id -> time of its last ping
_seen_page = [False]


class Ping(BaseModel):
    id: str
    bye: bool = False


@app.post("/api/ping")
def ping(b: Ping):
    if b.bye:
        if b.id == "*":         # an app window was closed (sent by run.pyw: its page cannot say goodbye itself). Pages
            _pages.clear()      # still open in other windows ping again within 5 s, well inside GRACE
        else:
            _pages.pop(b.id, None)
    else:
        _pages[b.id] = time.monotonic()
        _seen_page[0] = True
    return {"ok": True}


def watch_pages():
    """Exit when no page is left. After the PC wakes from sleep, the pages have not pinged for the whole sleep: that is not
    "closed". A loop that took much longer than its 2 s (by the clock or by the counter) means a sleep: every page is
    given a fresh start, and the pages ping again within seconds."""
    last_active, prev, prev_wall = time.monotonic(), time.monotonic(), time.time()
    while True:
        time.sleep(2)
        now, wall = time.monotonic(), time.time()
        if now - prev > 15 or abs(wall - prev_wall) > 15:      # the PC slept (or the clock jumped)
            for pid in list(_pages):
                _pages[pid] = now
            last_active = now
        prev, prev_wall = now, wall
        for pid in [p for p, t in list(_pages.items()) if now - t > STALE]:
            _pages.pop(pid, None)
        if _pages or JOB["running"]:
            last_active = now
        elif now - last_active > (GRACE if _seen_page[0] else NEVER_OPENED):
            os._exit(0)


if not KEEP_ALIVE:
    threading.Thread(target=watch_pages, daemon=True).start()


@app.post("/api/restart")
def restart():
    """Start a fresh copy of the server (the same command line), then this one exits. The new one waits until the port is
    free (ILLUST_WAIT_FREE) and does not open another window (ILLUST_NO_BROWSER); the page reloads itself when it is back.
    Used after an update, or when something looks stuck. Not while an import runs."""
    if JOB["running"]:
        raise HTTPException(409, "取り込み中は再起動できません。終わってからもう一度どうぞ。")
    argv = list(getattr(sys, "orig_argv", []) or [sys.executable] + sys.argv)
    env = dict(os.environ, ILLUST_WAIT_FREE="1", ILLUST_NO_BROWSER="1")
    kwargs = dict(cwd=str(HERE), env=env, close_fds=True,
                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.name == "nt":
        exe = Path(argv[0])
        if exe.name.lower() == "python.exe" and "run.pyw" in " ".join(argv):   # started by the shortcut: no console window
            argv[0] = str(exe.with_name("pythonw.exe"))
        kwargs["creationflags"] = 0x00000008 | 0x00000200 | NO_WINDOW    # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: it outlives this one
    else:
        kwargs["start_new_session"] = True                               # own process group: it outlives this one
    subprocess.Popen(argv, **kwargs)
    threading.Timer(0.6, lambda: os._exit(0)).start()            # after this answer has been sent
    return {"ok": True}


# --------------------------------------------------------------------------- files
@app.get("/img/{i}")
def full_image(i: int):
    if not 0 <= i < len(S.paths):
        raise HTTPException(404)
    return FileResponse(S.paths[i])


@app.get("/file")
def file_by_path(path: str):
    """An image by its full path (the board keeps paths, because ids shift). Only registered images are served,
    and the pictures dropped onto the board ("images/<name>", kept in the app folder)."""
    if path.startswith(DROP_PREFIX):
        f = _dropped_file(path)
        if f is None:
            raise HTTPException(404)
        return FileResponse(f, headers={"Cache-Control": "public, max-age=86400"})
    if path not in S.idx or not os.path.isfile(path):
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "no-cache"})


# --------------------------------------------------------------------------- pictures dropped onto the board
# A picture dragged onto the board from a browser or from Explorer is saved in the data folder's "images" folder (made when
# the first one arrives) and the board keeps it as "images/<name>", relative (to the data folder), so it moves with it. The name is the
# date and a fingerprint of the content: the same picture dropped twice is stored once. Only real pictures are kept.
# A picture that is already in a registered folder, byte for byte, is not copied: the board uses that file.
IMAGES_DIR = DATA / "images"
DROP_PREFIX = "images/"
DROP_MAX = 60 * 1024 * 1024
DROP_EXT = {"JPEG": "jpg", "PNG": "png", "GIF": "gif", "WEBP": "webp", "BMP": "bmp", "TIFF": "tif", "AVIF": "avif"}


def _dropped_file(path: str):
    name = path[len(DROP_PREFIX):]
    if not re.fullmatch(r"[0-9A-Za-z._-]{1,120}", name) or name.startswith("."):
        return None
    f = IMAGES_DIR / name
    return f if f.is_file() else None


# Registered pictures by file size, to find a dropped picture that is already in a registered folder. Made on the first drop
# and again whenever the list of images changes; only files of the same size are read and compared.
_by_size = {"version": None, "map": {}}
_by_size_lock = threading.Lock()


def _in_library(data: bytes):
    with _by_size_lock:
        st = S
        if _by_size["version"] != st.version:
            m = defaultdict(list)
            mine = str(IMAGES_DIR) + os.sep
            for p in st.paths:
                if p.startswith(mine):
                    continue
                try:
                    m[os.path.getsize(p)].append(p)
                except OSError:
                    pass
            _by_size.update(version=st.version, map=m)
        cands = list(_by_size["map"].get(len(data), ()))
    for p in cands:
        try:
            with open(p, "rb") as f:
                if f.read() == data:
                    return p
        except OSError:
            pass
    return None


def _store_dropped(data: bytes) -> str:
    if not data:
        raise HTTPException(400, "画像が空でした。")
    if len(data) > DROP_MAX:
        raise HTTPException(413, "画像が大きすぎます（60MBまで）。")
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt = im.format
            im.verify()
    except Exception:  # noqa: BLE001  (not a picture, or a broken one)
        raise HTTPException(400, "画像として読めませんでした。")
    ext = DROP_EXT.get(fmt or "")
    if not ext:
        raise HTTPException(400, f"この形式の画像は貼れません（{fmt}）。")
    same = _in_library(data)                                # already in a registered folder: use that one, no copy
    if same:
        return same
    h = hashlib.sha1(data).hexdigest()[:16]
    IMAGES_DIR.mkdir(exist_ok=True)
    for old in IMAGES_DIR.glob(f"*-{h}.*"):                 # the same picture again: use the stored one
        return DROP_PREFIX + old.name
    name = time.strftime("%Y%m%d-%H%M%S") + f"-{h}.{ext}"
    tmp = IMAGES_DIR / (name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, IMAGES_DIR / name)
    return DROP_PREFIX + name


@app.post("/api/board/drop")
async def board_drop(request: Request):
    """The picture's bytes as the request body (a file dropped from Explorer, or a picture the page could read)."""
    data = await request.body()
    path = await run_in_threadpool(_store_dropped, data)
    if path.startswith(DROP_PREFIX):
        request_refresh()                    # make it searchable (features, pose) a few seconds later
    return {"path": path}


class DropUrl(BaseModel):
    url: str


@app.post("/api/board/drop-url")
def board_drop_url(b: DropUrl):
    """A picture dragged from a web page that the page itself may not read (another site): fetched here, once.
    Only http(s) addresses; at most 60MB; it must really be a picture."""
    url = b.url.strip()
    if not re.match(r"https?://", url, re.I):
        raise HTTPException(400, "この画像は取り込めません（http / https の画像だけです）。")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (local-ref-search)"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read(DROP_MAX + 1)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"画像を取り込めませんでした（{type(e).__name__}）。")
    path = _store_dropped(data)
    if path.startswith(DROP_PREFIX):
        request_refresh()
    return {"path": path}


BUILTIN_ROOT = "ボードに貼った画像"


def ensure_images_root():
    """Register the "images" folder from the start (a built-in root). If the app folder was moved, the root (and the image
    paths in the database) follow it. Returns (changed, new_root). Board items keep "images/<name>", so they are not affected."""
    IMAGES_DIR.mkdir(exist_ok=True)
    roots, here = read_roots(), str(IMAGES_DIR)
    r = next((x for x in roots if x.get("builtin")), None)
    if r is None:
        taken, name, n = {x["name"] for x in roots}, BUILTIN_ROOT, 2
        while name in taken:
            name, n = f"{BUILTIN_ROOT} ({n})", n + 1
        hn = os.path.normcase(os.path.abspath(here))
        for x in roots:                      # someone registered a folder that contains it (or it): leave things as they are
            o = os.path.normcase(os.path.abspath(x["path"]))
            if hn == o or hn.startswith(o + os.sep) or o.startswith(hn + os.sep):
                return False, False
        write_roots(roots + [{"name": name, "path": here, "builtin": True}])
        return True, True
    if os.path.normcase(r["path"]) == os.path.normcase(here):
        return False, False
    old, new = _prefix(r["path"]), _prefix(here)
    n = len(old)
    con = connect()
    for t in PATH_TABLES_KEYED:
        con.execute(f"UPDATE OR REPLACE {t} SET path = ? || substr(path, ?) WHERE substr(path, 1, ?) = ?", (new, n + 1, n, old))
    for t in PATH_TABLES_PAIRS:
        con.execute(f"UPDATE OR IGNORE {t} SET path = ? || substr(path, ?) WHERE substr(path, 1, ?) = ?", (new, n + 1, n, old))
        con.execute(f"DELETE FROM {t} WHERE substr(path, 1, ?) = ?", (n, old))
    con.commit()
    paths = [row[0] for row in con.execute("SELECT path FROM images WHERE substr(path, 1, ?) = ?", (len(new), new))]
    con.close()
    for q in paths:                          # thumbnails are named after the image path
        a = THUMB_DIR / (hashlib.sha1((old + q[len(new):]).encode("utf-8")).hexdigest() + ".jpg")
        z = THUMB_DIR / (hashlib.sha1(q.encode("utf-8")).hexdigest() + ".jpg")
        if a.exists() and not z.exists():
            try:
                a.rename(z)
            except OSError:
                pass
    _rebase_board_file(BOARD_STATE, old, new)       # pictures of this folder put on the board from the search page
    if BOARD_DIR.is_dir():
        for f in BOARD_DIR.glob("*.board.json"):
            _rebase_board_file(f, old, new)
    r["path"] = here
    write_roots(roots)
    return True, False


try:
    _changed, _new_root = ensure_images_root()
    if _changed:
        reload_store()
    if _new_root and any(IMAGES_DIR.iterdir()):     # pictures dropped before this version: import them once
        request_refresh(5.0)
except Exception as _e:  # noqa: BLE001  (never stop the app for this)
    print("images folder:", _e, flush=True)


# The board's "画像として書き出す": the person chooses the place and name in the save dialog (opened here, on this PC),
# then the page sends the PNG (the selected items) and it is written there. The folder chosen last is offered next time
# (while the app runs; at first the Pictures folder).
EXPORT_MAX = 200 * 1024 * 1024


def pictures_dir() -> Path:
    """The Pictures folder of this PC. On Linux its name changes with the language (ja: ピクチャ), so asking the system
    (xdg-user-dir) is the only way that works everywhere."""
    if os.name == "nt":
        return Path.home() / "Pictures"
    try:
        got = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True, text=True, timeout=10).stdout.strip()
        if got and Path(got).is_dir():
            return Path(got)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    for name in ("Pictures", "ピクチャ"):
        p = Path.home() / name
        if p.is_dir():
            return p
    return Path.home()


_export_dir = [str(pictures_dir())]


@app.post("/api/board/pickexport")
def board_pick_export():
    code = (
        "import sys, tkinter as tk\nfrom tkinter import filedialog\n"
        "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
        "print(filedialog.asksaveasfilename(parent=r, title='書き出す画像の保存先を選んでください', initialdir=sys.argv[1] or None,"
        " initialfile=sys.argv[2], defaultextension='.png', filetypes=[('PNG 画像', '*.png')]))\n"
    )
    # A save dialog needs a folder it can open: without one, the dialog opens where the app was started (a folder the
    # person never uses), so fall back to the home folder.
    start = _export_dir[0] if Path(_export_dir[0]).is_dir() else str(Path.home())
    name = "ボード_" + time.strftime("%Y%m%d-%H%M%S") + ".png"
    alt = [["zenity", "--file-selection", "--save", "--confirm-overwrite", "--title=書き出す画像の保存先を選んでください",
            "--filename=" + os.path.join(start, name)],
           ["kdialog", "--getsavefilename", os.path.join(start, name), "*.png"]]
    return {"path": pick_path(code, [start, name], alt)}


@app.post("/api/board/export")
async def board_export(request: Request, path: str):
    p = Path(path.strip().strip('"'))
    if not p.is_absolute():
        raise HTTPException(400, "保存先が正しくありません。")
    if p.suffix.lower() != ".png":
        p = p.with_name(p.name + ".png")
    if not p.parent.is_dir():
        raise HTTPException(400, "保存先のフォルダが見つかりません。")
    data = await request.body()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(400, "書き出す画像が正しくありません。")
    if len(data) > EXPORT_MAX:
        raise HTTPException(413, "書き出す画像が大きすぎます。")
    tmp = p.with_name(p.name + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, p)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise HTTPException(500, f"保存できませんでした: {e}")
    _export_dir[0] = str(p.parent)
    return {"path": str(p), "name": p.name}


@app.get("/thumb/{i}")
def thumb(i: int):
    if not 0 <= i < len(S.paths):
        raise HTTPException(404)
    p = S.paths[i]
    out = THUMB_DIR / (hashlib.sha1(p.encode("utf-8")).hexdigest() + ".jpg")
    if not out.exists():
        img = open_rgb(p)
        img.thumbnail((420, 420))
        img.save(out, "JPEG", quality=85)
    return FileResponse(out, headers={"Cache-Control": "public, max-age=86400"})
