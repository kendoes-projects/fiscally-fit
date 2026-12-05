import logging
import mimetypes
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import config, scheduler, startup
from . import db as dbmod

log = logging.getLogger("finance")
mimetypes.add_type("application/manifest+json", ".webmanifest")

@asynccontextmanager
async def lifespan(app: FastAPI):
    if dbmod.engine is None:
        dbmod.init_engine()
    startup.prepare()
    if config.SYNC_ENABLED:
        scheduler.start()
    yield
    scheduler.stop()


def create_app() -> FastAPI:
    if not config.APP_SECRET:
        raise RuntimeError("Set APP_SECRET (a long random string) before starting the app.")
    app = FastAPI(title="Fiscally Fit", lifespan=lifespan)
    app.add_middleware(SessionMiddleware, secret_key=config.APP_SECRET, session_cookie="ledger_session",
                       max_age=60 * 60 * 24 * 30, same_site="lax", https_only=config.COOKIE_SECURE)
    from . import signin
    signin.add_headers(app, config.COOKIE_SECURE)
    from .api import include_all
    include_all(app)
    mount_frontend(app)
    return app


# ---------- helpers ----------

def mount_frontend(app: FastAPI) -> None:
    static = config.STATIC_DIR
    index = static / "index.html"
    if (static / "assets").exists():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        fresh = {"Cache-Control": "no-cache"}  # always ask the server, so an update shows up on the next load
        candidate = static / path
        if path and candidate.is_file() and static in candidate.resolve().parents:
            return FileResponse(candidate, headers=fresh if candidate.suffix in (".html", ".js", ".webmanifest") and candidate.parent == static else None)
        if index.exists():
            return FileResponse(index, headers=fresh)
        return JSONResponse({"detail": "Frontend not built"}, status_code=404)

