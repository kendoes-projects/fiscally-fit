"""Fiscally Fit for Windows (and other desktops): runs the app on this computer only.

- Your data lives in a SQLite database in your user folder (%LOCALAPPDATA%\\Fiscally Fit).
- The encryption key is created on first run and kept with Windows' own protection (DPAPI),
  so it only opens for your Windows account.
- The app listens on 127.0.0.1 only (this computer), and opens in your browser.
- A tray icon lets you open it, back up, open the data folder or quit.
- A backup is made at start-up once a day (Documents\\Fiscally Fit\\Backups, last 14 kept).
"""
from __future__ import annotations

import base64
import contextlib
import datetime as dt
import logging
import os
import secrets
import socket
import sqlite3
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "Fiscally Fit"
PREFERRED_PORT = 8282
KEEP_BACKUPS = 14


# ---------- where things live ----------

def bundle_dir() -> Path:
    """Folder holding the app code (inside the .exe when frozen)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent / "backend"


def data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    d = base / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def backup_dir() -> Path:
    docs = Path.home() / "Documents"
    d = (docs if docs.exists() else data_dir()) / APP_NAME / "Backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------- the encryption key ----------

def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out)):  # 0x1 = no UI
        raise OSError("Windows couldn't open the Fiscally Fit key (DPAPI).")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def app_secret() -> str:
    """Create the key once; afterwards always read the same one."""
    if os.environ.get("APP_SECRET"):
        return os.environ["APP_SECRET"]
    path = data_dir() / "secret.key"
    if path.exists():
        raw = path.read_bytes()
        if sys.platform == "win32":
            raw = _dpapi(base64.b64decode(raw), protect=False)
        return raw.decode()
    key = secrets.token_hex(32)
    if sys.platform == "win32":
        path.write_bytes(base64.b64encode(_dpapi(key.encode(), protect=True)))
    else:
        path.write_text(key)
        path.chmod(0o600)
    return key


def export_key(dest: Path) -> Path:
    """Write the key in plain text, for keeping somewhere safe (needed to open backups elsewhere)."""
    dest.write_text(
        "Fiscally Fit encryption key (APP_SECRET). Keep this somewhere safe and private.\n"
        "You need it to open a backup on another computer or on a server install.\n\n" + app_secret() + "\n"
    )
    return dest


# ---------- settings for the app ----------

def local_timezone() -> str:
    with contextlib.suppress(Exception):
        import tzlocal
        name = tzlocal.get_localzone_name()
        if name:
            return name
    return "America/New_York"


def configure() -> Path:
    db = data_dir() / "fiscallyfit.db"
    os.environ.setdefault("DATABASE_URL", "sqlite:///" + db.as_posix())
    os.environ["APP_SECRET"] = app_secret()
    os.environ.setdefault("STATIC_DIR", str(bundle_dir() / "static"))
    os.environ.setdefault("TZ", local_timezone())
    os.environ.setdefault("DESKTOP_MODE", "true")
    return db


def free_port() -> int:
    for port in (PREFERRED_PORT, *range(PREFERRED_PORT + 1, PREFERRED_PORT + 20)):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def already_running() -> str | None:
    """If Fiscally Fit is already open, return its address (so a second double-click just opens it)."""
    marker = data_dir() / "running.port"
    if not marker.exists():
        return None
    url = f"http://127.0.0.1:{marker.read_text().strip()}"
    try:
        with urllib.request.urlopen(url + "/api/health", timeout=2) as r:
            return url if r.status == 200 else None
    except Exception:
        return None


# ---------- backups ----------

def backup(db: Path, reason: str = "manual") -> Path | None:
    if not db.exists():
        return None
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
    dest = backup_dir() / f"fiscallyfit-{stamp}.db"
    src = sqlite3.connect(str(db))
    try:
        out = sqlite3.connect(str(dest))
        with out:
            src.backup(out)  # consistent copy even while the app is running
        out.close()
    finally:
        src.close()
    old = sorted(backup_dir().glob("fiscallyfit-*.db"))
    for f in old[:-KEEP_BACKUPS]:
        with contextlib.suppress(OSError):
            f.unlink()
    logging.info("Backup (%s) saved to %s", reason, dest)
    return dest


def daily_backup(db: Path) -> None:
    latest = max(backup_dir().glob("fiscallyfit-*.db"), default=None, key=lambda p: p.stat().st_mtime)
    if latest is None or time.time() - latest.stat().st_mtime > 20 * 3600:
        with contextlib.suppress(Exception):
            backup(db, "daily")


def open_folder(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        os.system(f'open "{path}"')
    else:
        os.system(f'xdg-open "{path}" >/dev/null 2>&1 &')


# ---------- running it ----------

def serve(port: int) -> object:
    import uvicorn

    sys.path.insert(0, str(bundle_dir()))
    from app.main import create_app

    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning",
                                           log_config=None))
    threading.Thread(target=server.run, name="server", daemon=True).start()
    for _ in range(300):
        if getattr(server, "started", False):
            break
        time.sleep(0.1)
    return server


def tray(url: str, db: Path, server: object) -> None:
    try:
        import pystray
        from PIL import Image
    except Exception:
        logging.info("No tray available; %s is running at %s (Ctrl+C to stop)", APP_NAME, url)
        with contextlib.suppress(KeyboardInterrupt):
            while True:
                time.sleep(3600)
        return

    icon_file = bundle_dir() / "static" / "icon-192.png"
    image = Image.open(icon_file) if icon_file.exists() else Image.new("RGB", (64, 64), (236, 72, 153))

    def quit_app(icon, _item):
        server.should_exit = True  # type: ignore[attr-defined]
        icon.stop()

    def save_key(_icon, _item):
        dest = export_key(backup_dir() / "Fiscally Fit key - keep safe.txt")
        open_folder(dest.parent)

    menu = pystray.Menu(
        pystray.MenuItem("Open Fiscally Fit", lambda *_: webbrowser.open(url), default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Back up now", lambda *_: (backup(db), open_folder(backup_dir()))),
        pystray.MenuItem("Open backups folder", lambda *_: open_folder(backup_dir())),
        pystray.MenuItem("Save my encryption key…", save_key),
        pystray.MenuItem("Open data folder", lambda *_: open_folder(data_dir())),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", quit_app),
    )
    pystray.Icon("fiscallyfit", image, APP_NAME, menu).run()


def main() -> None:
    # A windowed .exe has no console: give libraries somewhere harmless to print.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")  # noqa: SIM115
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(data_dir() / "fiscallyfit.log", encoding="utf-8"),
                  logging.StreamHandler()],
    )
    running = already_running()
    if running:
        webbrowser.open(running)
        return
    db = configure()
    daily_backup(db)
    port = free_port()
    server = serve(port)
    url = f"http://127.0.0.1:{port}"
    (data_dir() / "running.port").write_text(str(port))
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        tray(url, db, server)
    finally:
        server.should_exit = True  # type: ignore[attr-defined]
        with contextlib.suppress(OSError):
            (data_dir() / "running.port").unlink()
        time.sleep(1)


if __name__ == "__main__":
    main()
