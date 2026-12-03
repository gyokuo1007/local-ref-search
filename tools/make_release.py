"""Make the two release zips (Windows / Ubuntu) from the committed files (git HEAD).

    python3 tools/make_release.py v1.4

- Only files in git are used, so the person's data (data/), python/, models/clip and venvs are never included.
- Windows zip: the app only (since v1.4). セットアップ.bat downloads Python and the libraries, each checked by SHA-256
  (tools/setup.ps1, requirements.txt), and the model.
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
    # core.autocrlf=false: Git for Windows turns it on, and then "git archive" writes every text file with CRLF,
    # which breaks setup.sh on Ubuntu. Files are kept as committed (LF), except what .gitattributes says.
    tar = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf", "-C", str(ROOT), "archive", "--format=tar", "HEAD"],
                         capture_output=True, check=True).stdout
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


def write_zip(path, files):
    path.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, allowZip64=True, compresslevel=9) as z:
        for name, data, mode in files:
            add(z, name, data, mode)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (path.parent / (path.name + ".sha256.txt")).write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return digest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("version", help="e.g. v1.4")
    a = ap.parse_args()
    if subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True).stdout.strip():
        sys.exit("コミットしていない変更があります。zip は HEAD から作るので、先にコミットしてください。")
    files = [f for f in committed_files() if f[0] not in NEVER]
    dist = ROOT / "dist"
    win = dist / f"local-ref-search-{a.version}-windows.zip"
    lin = dist / f"local-ref-search-{a.version}-ubuntu.zip"
    crlf = lambda d: d.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")       # .txt for Notepad on Windows, as in v1.3
    win_files = [(n, crlf(d) if n.endswith(".txt") else d, m) for n, d, m in files if n not in LINUX_ONLY]
    for p, fs in ((win, win_files), (lin, [f for f in files if f[0] not in WIN_ONLY])):
        d = write_zip(p, fs)
        print(f"{p.name}  {p.stat().st_size / 1e6:.1f} MB  SHA256: {d}")


if __name__ == "__main__":
    main()
