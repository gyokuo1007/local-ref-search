"""Make the two release zips (Windows / Ubuntu) from the committed files (git HEAD).

    python3 tools/make_release.py v1.4 --win-python local-ref-search-v1.3.zip

- Only files in git are used, so the person's data (data/), models/clip and venvs are never included.
- Windows zip: the app + python/ (the portable Windows Python with its libraries, built on Windows; see 仕様書.md 10).
  It is taken from an earlier Windows release zip (--win-python): reuse it only while requirements.txt and the
  Python version in tools/setup.ps1 are unchanged since that release.
- Ubuntu zip: the app without the Windows-only files; setup.sh keeps its "executable" mark.
- Top folder in both: local-ref-search/. Every file is compressed, as in v1.3 (the "store files over 20 MB" rule of
  仕様書.md 10 is for the model weights, which these zips do not hold). Written to dist/ with SHA256.
"""
import argparse
import hashlib
import io
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOP = "local-ref-search/"
NEVER = {".gitignore", ".gitattributes", "tools/make_release.py"}               # development only
WIN_ONLY = {"セットアップ.bat", "tools/setup.ps1", "tools/make_shortcut.ps1", "requirements.txt"}
LINUX_ONLY = {"setup.sh", "requirements-ubuntu.txt", "README-ubuntu.md"}


def committed_files():
    """(path, bytes, mode) of every file in HEAD, as git would check them out (.bat / .ps1 keep CRLF: .gitattributes)."""
    tar = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", "HEAD"], capture_output=True, check=True).stdout
    out = []
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        for m in t.getmembers():
            if m.isfile():
                out.append((m.name, t.extractfile(m).read(), m.mode))
    return out


def add(z, name, data, mode):
    info = zipfile.ZipInfo(TOP + name, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3                                           # unix: keeps the mode (setup.sh stays runnable)
    info.external_attr = ((mode & 0o777) | 0o100000) << 16
    z.writestr(info, data)


def write_zip(path, files, extra_zip=None, extra_prefix=None):
    path.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, allowZip64=True, compresslevel=9) as z:
        for name, data, mode in files:
            add(z, name, data, mode)
        if extra_zip:                                                # python/ from an earlier Windows release
            with zipfile.ZipFile(extra_zip) as src:
                for i in src.infolist():
                    n = i.filename.replace("\\", "/")
                    rel = n.split("/", 1)[1] if "/" in n else ""
                    if rel.startswith(extra_prefix) and not i.is_dir():
                        add(z, rel, src.read(i), 0o644)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (path.parent / (path.name + ".sha256.txt")).write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return digest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("version", help="e.g. v1.4")
    ap.add_argument("--win-python", required=True, help="an earlier Windows release zip to take python/ from")
    a = ap.parse_args()
    if subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True).stdout.strip():
        sys.exit("コミットしていない変更があります。zip は HEAD から作るので、先にコミットしてください。")
    with zipfile.ZipFile(a.win_python) as src:
        if not any(i.filename.replace("\\", "/").split("/", 1)[-1].startswith("python/python.exe") for i in src.infolist()):
            sys.exit(f"{a.win_python} に python/python.exe がありません（Windows 版の配布 zip を指定してください）。")
    files = [f for f in committed_files() if f[0] not in NEVER]
    dist = ROOT / "dist"
    win = dist / f"local-ref-search-{a.version}-windows.zip"
    lin = dist / f"local-ref-search-{a.version}-ubuntu.zip"
    crlf = lambda d: d.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")       # .txt for Notepad on Windows, as in v1.3
    win_files = [(n, crlf(d) if n.endswith(".txt") else d, m) for n, d, m in files if n not in LINUX_ONLY]
    for p, fs, extra in ((win, win_files, a.win_python),
                         (lin, [f for f in files if f[0] not in WIN_ONLY], None)):
        d = write_zip(p, fs, extra, "python/")
        print(f"{p.name}  {p.stat().st_size / 1e6:.1f} MB  SHA256: {d}")


if __name__ == "__main__":
    main()
