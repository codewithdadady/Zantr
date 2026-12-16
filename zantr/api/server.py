"""The web application.

It is private by default: it answers only on this computer, only under a local name, and only to pages it served
itself. Opening it to other devices needs a password.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from dataclasses import replace
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import __version__, db, taxonomy
from ..config import Settings
from . import archive, knowledge, learn, manage, research, study, trades
from .jobs import Jobs

COOKIE = "zantr_session"
SESSION_DAYS = 30
LOCAL = {"localhost", "127.0.0.1", "::1", "[::1]"}
PAGE_POLICY = "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; script-src 'self'; connect-src 'self'; object-src 'none'; frame-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"


class Login(BaseModel):
    password: str


def _secret(settings: Settings) -> bytes:
    """Signs the session cookie. Made once per archive and readable only by its owner."""
    path = settings.data_dir / "session.key"
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(secrets.token_bytes(32))
    return path.read_bytes()


def _sign(key: bytes, password: str, expires: int) -> str:
    return hmac.new(key, f"{expires}:{hashlib.sha256(password.encode()).hexdigest()}".encode(), hashlib.sha256).hexdigest()


def create_app(settings: Settings, jobs=None) -> FastAPI:
    conn = db.connect(settings.db_path)
    db.initialise(conn)
    taxonomy.seed(conn)
    conn.close()
    off = {"auto_configure": False, "tracing": False, "metrics": False, "logs": False, "operation_spans": False}      # nothing about the use of this site is recorded or sent
    app = FastAPI(title="Zantr", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, telemetry=off)
    app.state.settings = settings
    app.state.jobs = jobs or Jobs(settings)
    key = _secret(settings) if settings.password else b""
    allowed = LOCAL | {settings.host.lower()} | {h.strip().lower() for h in os.environ.get("ZANTR_ALLOWED_HOSTS", "").split(",") if h.strip()}
    attempts: dict[str, list[float]] = {}

    def signed_in(request: Request) -> bool:
        if not settings.password:
            return True
        expires, _, signature = request.cookies.get(COOKIE, "").partition(".")
        return expires.isdigit() and int(expires) > time.time() and hmac.compare_digest(signature, _sign(key, settings.password, int(expires)))

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "").rsplit(":", 1)[0].lower() if not request.headers.get("host", "").endswith("]") else request.headers["host"].lower()
        if host not in allowed:                         # stops other websites from reaching this one through a name of their own
            return JSONResponse({"detail": "This address is not allowed. Open the site at http://localhost or add the name to ZANTR_ALLOWED_HOSTS."}, 421)
        path = request.url.path
        if path.startswith("/api/"):
            if request.method not in ("GET", "HEAD"):
                origin = request.headers.get("origin")
                if request.headers.get("x-zantr") != "1" or (origin and origin.split("://", 1)[-1].lower() != request.headers.get("host", "").lower()):
                    return JSONResponse({"detail": "This request did not come from the site itself."}, 403)
            if path not in ("/api/login", "/api/session") and not signed_in(request):
                return JSONResponse({"detail": "Sign in first.", "sign_in": True}, 401)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if path.startswith("/api/files/"):
            response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'self'")
        elif path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        else:
            response.headers.setdefault("Content-Security-Policy", PAGE_POLICY)
        return response

    @app.exception_handler(StarletteHTTPException)
    async def plain(_: Request, exc: StarletteHTTPException):
        return JSONResponse({"detail": exc.detail}, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError):
        first = exc.errors()[0]
        return JSONResponse({"detail": f"{'.'.join(str(x) for x in first['loc'][1:]) or 'The request'}: {first['msg']}"}, 422)

    @app.exception_handler(sqlite3.OperationalError)
    async def busy(_: Request, exc: sqlite3.OperationalError):
        text = "The archive is busy for a moment. Try again." if "locked" in str(exc) else f"The database could not answer: {exc}"
        return JSONResponse({"detail": text}, 503)

    @app.get("/api/session")
    def session(request: Request) -> dict:
        return {"needed": bool(settings.password), "signed_in": signed_in(request)}

    @app.post("/api/login")
    def login(request: Request, body: Login) -> Response:
        who = request.client.host if request.client else "?"
        recent = [t for t in attempts.get(who, []) if t > time.time() - 300]
        if len(recent) >= 10:
            return JSONResponse({"detail": "Too many attempts. Wait five minutes."}, 429)
        if not settings.password or not hmac.compare_digest(body.password.encode(), settings.password.encode()):
            attempts[who] = [*recent, time.time()]
            return JSONResponse({"detail": "That password is not right."}, 401)
        attempts.pop(who, None)
        expires = int(time.time()) + SESSION_DAYS * 86400
        out = JSONResponse({"signed_in": True})
        out.set_cookie(COOKIE, f"{expires}.{_sign(key, settings.password, expires)}", max_age=SESSION_DAYS * 86400, httponly=True, samesite="strict", secure=request.url.scheme == "https")
        return out

    @app.post("/api/logout")
    def logout() -> Response:
        out = JSONResponse({"signed_in": False})
        out.delete_cookie(COOKIE)
        return out

    for module in (manage, archive, trades, knowledge, research, learn, study):
        app.include_router(module.router, prefix="/api")

    @app.get("/api/{rest:path}")
    def unknown(rest: str) -> Response:
        return JSONResponse({"detail": "There is nothing at this address."}, 404)

    dist = settings.web_dist

    @app.get("/{path:path}")
    def site(path: str) -> Response:
        """The built site. Every address without a file is a page of the app."""
        index = dist / "index.html"
        if not index.is_file():
            return HTMLResponse("<p style='font:16px system-ui;margin:4rem'>The site has not been built yet. Run <code>npm --prefix web ci</code> and <code>npm --prefix web run build</code>, then reload.</p>", 503)
        target = (dist / path).resolve()
        if path and target.is_relative_to(dist.resolve()) and target.is_file():
            return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"})
        if Path(path).suffix and "/" not in path.strip("/"):
            return JSONResponse({"detail": "No such file."}, 404)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


def serve(settings: Settings, *, host: str | None = None, port: int | None = None) -> None:
    settings = replace(settings, host=host or settings.host, port=port or settings.port)
    if settings.host not in LOCAL and not settings.password:
        raise SystemExit("Other devices could reach this address, so a password is needed first. Set ZANTR_PASSWORD, or leave the host as 127.0.0.1.")
    print(f"{'SYNTHETIC TEST DATA - not Dan Zanger' if settings.is_synthetic else 'Dan Zanger archive'}: http://{'localhost' if settings.host in LOCAL else settings.host}:{settings.port}")
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning", server_header=False)
