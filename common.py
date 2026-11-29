"""Shared pieces: paths, database access and image loading."""
import sqlite3
from pathlib import Path

from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "illust.db"
ROOTS_PATH = HERE / "roots.json"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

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


def connect():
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
