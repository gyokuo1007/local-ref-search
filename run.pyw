"""Start the search server without a console window, then open the page in the browser.

Started by start.vbs (through pythonw). Messages go to server.log.
If the server is already running, this only opens the page.
The server stops by itself when the browser page is closed (see watch_pages in app.py).

For testing only: ILLUST_NO_BROWSER=1 does not open the browser, ILLUST_KEEP_ALIVE=1 keeps the server running.
ILLUST_WAIT_FREE=1 (set by the restart button): wait for the old server to leave the port, then start (no new window).
"""
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
import winreg
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
sys.path.insert(0, str(HERE))

HOST, PORT = "127.0.0.1", 8000
URL = f"http://{HOST}:{PORT}"


def serving():
    try:
        with socket.create_connection((HOST, PORT), timeout=0.5):
            return True
    except OSError:
        return False


def find_app_browser():
    """Edge (built into Windows 11) or Chrome, to show the page as an app window (no address bar or tabs)."""
    names = ("msedge.exe", "chrome.exe")
    for name in names:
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


def set_window_icons(seconds=5, title_prefix="Local Ref Search"):
    """Give the app window our own icon. Edge makes the taskbar icon from a 32px favicon, which looks jagged when Windows
    enlarges it; here the window gets big (128px) and small (32px) icons straight from icon.ico instead.
    Done again every 0.2 s for 5 s, because Edge sets its own icon when the page's favicon has loaded."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.LoadImageW.restype = wintypes.HANDLE
    ico = str(HERE / "icon.ico")

    def load(size):
        return user32.LoadImageW(None, ico, 1, size, size, 0x10)       # IMAGE_ICON, LR_LOADFROMFILE

    big, small = load(128), load(32)
    if not big or not small:
        return
    Enum = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value != "Chrome_WidgetWin_1":                          # Edge / Chrome windows
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if buf.value.startswith(title_prefix):
            user32.SendMessageW(hwnd, 0x0080, 1, big)                  # WM_SETICON, ICON_BIG
            user32.SendMessageW(hwnd, 0x0080, 0, small)                # ICON_SMALL
        return True

    cb = Enum(each)
    end = time.time() + seconds
    while time.time() < end:
        user32.EnumWindows(cb, 0)
        time.sleep(0.2)


def show_page(wait=False):
    if os.environ.get("ILLUST_NO_BROWSER"):
        return
    exe = find_app_browser()
    if exe:
        try:
            subprocess.Popen([exe, f"--app={URL}", "--window-size=1280,860"])
            if wait:                                                   # this process is about to exit: do it here
                set_window_icons()
            else:
                threading.Thread(target=set_window_icons, daemon=True).start()
            return
        except OSError:
            pass
    webbrowser.open(URL)                      # no Edge/Chrome: an ordinary browser tab


def open_page_when_ready():
    for _ in range(600):                      # the models take a while to load
        if serving():
            if os.environ.get("ILLUST_WAIT_FREE"):
                # restarted from the page's ↻: the window is already open and reloads itself as soon as this server answers,
                # and Edge then puts its own (blurry) icon back. Give the window our icons again for a while.
                set_window_icons(seconds=15)
            else:
                show_page()
            return
        time.sleep(0.5)


if os.environ.get("ILLUST_WAIT_FREE"):         # restarting: the old server is about to exit
    for _ in range(150):
        if not serving():
            break
        time.sleep(0.2)
if serving():
    show_page(wait=True)
    raise SystemExit

# pythonw has no console: send everything to a log file
sys.stdout = sys.stderr = open(HERE / "server.log", "w", encoding="utf-8", buffering=1)

threading.Thread(target=open_page_when_ready, daemon=True).start()

import uvicorn  # noqa: E402

uvicorn.run("app:app", host=HOST, port=PORT)
