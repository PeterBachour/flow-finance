"""Run an opt-in local V7 lab on a NEW disposable copy. Never production."""
from __future__ import annotations
import argparse
import os
import sqlite3
import tempfile
from pathlib import Path
from contextlib import asynccontextmanager

def make_copy(source: Path | None, parent: Path) -> Path:
    folder = Path(tempfile.mkdtemp(prefix="flow-v7-lab-", dir=parent))
    dest = folder / "sandbox.sqlite"
    if source is not None:
        from contextlib import closing
        os.environ["FLOW_DB_PATH"] = str(dest.resolve())
        from maintenance.replay_cashflow_v7 import closed_backup
        with closed_backup(source) as src, closing(sqlite3.connect(dest)) as out:
            src.backup(out)
    else:
        sqlite3.connect(dest).close()
    dest.chmod(0o600)
    return dest

def create_app(path: Path, *, demo: bool = False, port: int = 8013):
    # This factory is for a dedicated process, not a production app import.
    if (path.name != "sandbox.sqlite" or not path.parent.name.startswith("flow-v7-lab-")
            or path.is_symlink() or path.parent.is_symlink() or not path.is_file()
            or path.stat().st_nlink != 1):
        raise ValueError("A fresh V7 lab copy is required.")
    os.environ["FLOW_DB_PATH"] = str(path.resolve())
    os.environ["FLOW_UPDATE_ENABLED"] = "0"
    from . import db
    if db.DB_PATH.resolve() != path.resolve():
        raise RuntimeError("Start V7 in a fresh process with the isolated database.")
    from fastapi import FastAPI, Request
    from fastapi.responses import FileResponse, JSONResponse
    from .main import app as legacy
    from .startup import initialize

    @asynccontextmanager
    async def lifespan(app):
        initialize()
        with db.connection() as conn:
            if demo:
                from .v7_operations import today
                if conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
                    raise RuntimeError("Demo requires a new blank database.")
                conn.execute("INSERT INTO accounts(name,current_balance_cents,balance_as_of,include_in_safe_to_spend) VALUES('Synthetic',100000,?,1)", (today().isoformat(),))
        yield

    app = FastAPI(title="Flow V7 · Laboratoire", lifespan=lifespan)

    @app.get("/")
    def legacy_home():
        return FileResponse(Path(__file__).parent / "static" / "index.html")

    @app.get("/v7/")
    def page():
        from .v7_shell import render_home
        return render_home(lab=True)

    @app.get("/v7/manifest.webmanifest")
    def manifest():
        return FileResponse(Path(__file__).parent / "static" / "v7-lab-manifest.json", media_type="application/manifest+json")

    @app.get("/v7/sw.js")
    def worker():
        return FileResponse(Path(__file__).parent / "static" / "v7-lab-sw.js", media_type="application/javascript")

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return JSONResponse({"detail": "Laboratoire local uniquement"}, status_code=403)
        if request.url.path.startswith("/api/update") or request.url.path in ("/sw.js",):
            return JSONResponse({"detail": "Désactivé dans le laboratoire"}, status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("origin") != f"http://{host}":
                return JSONResponse({"detail": "Origine non autorisée"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    # Integrate existing tested operations, not the legacy startup/bootstrap.
    # All route connections point only at the isolated copy.
    app.router.routes.extend(r for r in legacy.router.routes if getattr(r, "path", "") not in
                             ("/", "/v7/", "/legacy/", "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"))
    return app

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--backup", type=Path, help="Closed named backup only; never flow.db")
    mode.add_argument("--demo", action="store_true", help="Seed a fresh synthetic account")
    parser.add_argument("--lab-parent", type=Path, default=Path.home(), help="Directory for a NEW private lab folder")
    args = parser.parse_args()
    path = make_copy(args.backup, args.lab_parent)
    app = create_app(path, demo=args.demo)
    print("V7 lab (copie indépendante) : http://127.0.0.1:8013/v7/", flush=True)
    import uvicorn
    # Docker publie le port vers l'hôte. Le middleware ci-dessus conserve la restriction
    # d'accès aux hôtes locaux autorisés.
    uvicorn.run(app, host="0.0.0.0", port=8013, access_log=False)

if __name__ == "__main__":
    main()
