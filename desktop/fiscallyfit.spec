# PyInstaller build for the desktop version.  Run from the repository root:
#   cp -r frontend/dist backend/static && pyinstaller desktop/fiscallyfit.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).parent
backend = root / "backend"

hidden = (
    collect_submodules("app")
    + collect_submodules("uvicorn")
    + collect_submodules("sklearn")
    + collect_submodules("statsmodels.tsa")
    + ["tzlocal", "tzdata", "pystray._win32", "webview", "webview.platforms.edgechromium", "webview.platforms.winforms", "clr_loader", "clr", "sqlalchemy.dialects.sqlite", "multipart", "python_multipart"]
)
datas = [
    (str(backend / "static"), "static"),
    (str(backend / "migrations"), "migrations"),
    (str(backend / "alembic.ini"), "."),
    *collect_data_files("tzdata"),
    *collect_data_files("segno"),
    *collect_data_files("webview"),
]

a = Analysis(
    [str(root / "desktop" / "launcher.py")],
    pathex=[str(backend)],
    datas=datas,
    hiddenimports=hidden,
    excludes=["psycopg", "psycopg_binary", "tkinter", "matplotlib", "IPython", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Fiscally Fit",
    icon=str(root / "desktop" / "icon.ico"),
    console=False,
    version=str(root / "desktop" / "version.txt"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="Fiscally Fit")
