"""Start Local Ref Search: the app window (pywebview) and, if it is not running yet, the search server.

Started by the "Local Ref Search" shortcut (Windows: through pythonw, no console window; Linux: through run.sh).
- The window is this process. The server is a separate process (this file again, with ILLUST_NO_BROWSER=1), so the
  page's ↻ (restart) can replace the server while the window stays open; the page reloads itself when it is back.
- The server stops by itself a little after the last window is closed (see watch_pages in app.py). Messages: data/server.log.
- If the server is already running, this only opens another window.
- The window's data (the light/dark choice and the like) is kept in data/webview (inside this app folder).
- Window: pywebview - WebView2 on Windows, GTK/WebKit on Linux (Qt is tried too). If it cannot be used, the page opens
  as an Edge / Chrome / Chromium app window, or in the usual browser.

For testing only: ILLUST_NO_BROWSER=1 starts only the server (no window), ILLUST_KEEP_ALIVE=1 keeps the server running,
ILLUST_PORT=8011 uses another port. ILLUST_WAIT_FREE=1 (set by the restart button): wait for the old server to leave the
port, then start the server (no new window).
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

WIN = sys.platform == "win32"

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
sys.path.insert(0, str(HERE))

HOST, PORT = "127.0.0.1", int(os.environ.get("ILLUST_PORT") or 8000)
URL = f"http://{HOST}:{PORT}"
TITLE = "Local Ref Search"
ICON = HERE / ("icon.ico" if WIN else "icon.png")                    # GTK wants a PNG; WebView2 takes the .ico
DATA = HERE / "data"                                                 # the person's data (see common.py)


def serving():
    try:
        with socket.create_connection((HOST, PORT), timeout=0.5):
            return True
    except OSError:
        return False


def start_server():
    """The server as its own process (on Windows: no console window)."""
    exe = Path(sys.executable)
    if WIN and exe.name.lower() == "python.exe" and (exe.parent / "pythonw.exe").exists():
        exe = exe.parent / "pythonw.exe"
    env = dict(os.environ, ILLUST_NO_BROWSER="1")
    env.pop("ILLUST_WAIT_FREE", None)
    kwargs = dict(cwd=HERE, env=env)
    if WIN:
        kwargs["creationflags"] = 0x08000000                         # CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True                           # own process group: it outlives this launcher
    subprocess.Popen([str(exe), "-I", "-X", "utf8", str(Path(__file__).resolve())], **kwargs)


# ---------- the window ----------

LOADING = """<!doctype html><meta charset="utf-8"><style>
html,body{height:100%;margin:0}body{display:flex;align-items:center;justify-content:center;font:15px "Yu Gothic UI","Meiryo",sans-serif;
color:#555;background:#f6f6f6}@media (prefers-color-scheme:dark){body{color:#bbb;background:#1e1e1e}}</style>
<body>起動しています…（はじめは少し時間がかかります）</body>"""

FAILED = """<!doctype html><meta charset="utf-8"><style>body{font:15px "Yu Gothic UI","Meiryo",sans-serif;margin:40px;color:#333}</style>
<body><p>サーバーが起動しませんでした。</p><p>アプリのフォルダの「data」フォルダにある server.log に、原因が書かれています。</p></body>"""


def set_big_icon(hwnd):
    """Windows only. The taskbar and Alt+Tab use the window's big icon: give it a large one (256 px) straight from icon.ico,
    so Windows does not enlarge a small one (which looks jagged)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    for which, size in ((1, 256), (0, 32)):                          # ICON_BIG, ICON_SMALL
        h = user32.LoadImageW(None, str(ICON), 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        if h:
            user32.SendMessageW(hwnd, 0x0080, which, h)              # WM_SETICON


def open_window():
    """The app window. Returns False if pywebview cannot be used here."""
    sys.path.insert(0, str(HERE / "vendor"))                         # proxy_tools (pywebview needs it; see tools/setup.ps1)
    try:
        import webview
    except Exception:
        return False
    if WIN:
        try:
            # our own taskbar group (not "Python"), so the taskbar shows the window's own icon
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LocalRefSearch.App")
        except Exception:
            pass
    win = webview.create_window(TITLE, html=LOADING, width=1280, height=860, min_size=(640, 420),
                                background_color="#f6f6f6", text_select=True)

    def when_shown():
        if not WIN:
            return
        try:
            set_big_icon(int(win.native.Handle.ToInt64()))
        except Exception:
            pass

    def go():
        for _ in range(1200):                                        # the models take a while to load (up to 10 min)
            if serving():
                win.load_url(URL)
                return
            time.sleep(0.5)
        win.load_html(FAILED)

    win.events.shown += when_shown
    try:
        storage = DATA / "webview"
        old = HERE / "webview"                                       # v1.2 kept it in the app folder: move it in (once)
        if old.is_dir() and not storage.exists():
            try:
                DATA.mkdir(exist_ok=True)
                os.replace(old, storage)
            except OSError:                                          # in use (another window is open): keep using it there
                storage = old
        storage.mkdir(parents=True, exist_ok=True)
        if not WIN and "WEBKIT_DISABLE_COMPOSITING_MODE" not in os.environ:
            # On Wayland, WebKitGTK keeps a big scaled canvas (the board) as GPU textures: zooming and dragging then leave
            # torn or stale strips. Painting without the GPU compositor fixes it, and costs nothing on these graphics chips.
            os.environ["WEBKIT_DISABLE_COMPOSITING_MODE"] = "1"
        webview.start(go, gui=("edgechromium" if WIN else None), private_mode=False,
                      storage_path=str(storage), icon=str(ICON))
    except Exception:
        return False
    say_goodbye()
    return True


def say_goodbye():
    """The window was closed. Its page had no chance to tell the server, so tell it here (the server then stops after a few
    seconds, unless another window is still open)."""
    import urllib.request
    try:
        req = urllib.request.Request(URL + "/api/ping", data=b'{"id": "*", "bye": true}',
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=3).close()   # never via a proxy
    except Exception:
        pass


# ---------- the fallback: an Edge / Chrome / Chromium app window, or the usual browser ----------

def find_app_browser():
    """A browser that can show the page as an app window (no address bar or tabs): Edge / Chrome / Chromium."""
    if WIN:
        import winreg
        for name in ("msedge.exe", "chrome.exe"):
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name}") as k:
                        p = winreg.QueryValue(k, None)
                    if p and Path(p).exists():
                        return p
                except OSError:
                    pass
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
            for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                if base and (Path(base) / rel).exists():
                    return str(Path(base) / rel)
        return None
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
        p = shutil.which(name)
        if p:
            return p
    return None


def open_browser():
    for _ in range(1200):
        if serving():
            break
        time.sleep(0.5)
    exe = find_app_browser()
    if exe:
        try:
            subprocess.Popen([exe, f"--app={URL}", "--window-size=1280,860"])
            return
        except OSError:
            pass
    webbrowser.open(URL)


# ---------- start ----------

if os.environ.get("ILLUST_NO_BROWSER"):                              # the server
    if os.environ.get("ILLUST_WAIT_FREE"):                           # restarting: the old server is about to exit
        for _ in range(150):
            if not serving():
                break
            time.sleep(0.2)
    if serving():
        raise SystemExit
    DATA.mkdir(exist_ok=True)
    sys.stdout = sys.stderr = open(DATA / "server.log", "w", encoding="utf-8", buffering=1)   # pythonw has no console
    import uvicorn  # noqa: E402
    uvicorn.run("app:app", host=HOST, port=PORT)
else:                                                                # the window
    if not serving():
        start_server()
    if not open_window():
        open_browser()
