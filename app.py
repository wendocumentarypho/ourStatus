import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import Cookie, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parent
SESSION_SECONDS = 7 * 86400
COOKIE = "story_luna_session"
Status = Literal["available", "studying", "busy", "resting", "chat", "unknown"]


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: Literal["Story", "Luna"]
    password: str = Field(min_length=1, max_length=256)


class Update(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Status
    note: str = Field(default="", max_length=80)
    expires_at: datetime | None = None


def now():
    return datetime.now(timezone.utc)


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    result = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000)
    return f"{salt}:{result.hex()}"


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_app(db_path=None, passwords=None, secure_cookie=None):
    path = Path(db_path or os.environ.get("STORY_LUNA_DB", ROOT / "data" / "story-luna.db"))
    secure = secure_cookie if secure_cookie is not None else os.environ.get("SECURE_COOKIE", "1") == "1"
    attempts = defaultdict(deque)
    attempt_lock = Lock()

    @contextmanager
    def db():
        connection = sqlite3.connect(path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @asynccontextmanager
    async def lifespan(app):
        path.parent.mkdir(parents=True, exist_ok=True)
        with db() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
                    expires_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS statuses (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id), kind TEXT NOT NULL,
                    note TEXT NOT NULL, expires_at TEXT, updated_at TEXT
                );
            """)
            existing = conn.execute("SELECT username FROM users").fetchall()
            if not existing:
                configured = passwords or {"Story": os.getenv("STORY_PASSWORD"), "Luna": os.getenv("LUNA_PASSWORD")}
                if any(not configured.get(name) or len(configured[name]) < 12 for name in ("Story", "Luna")):
                    raise RuntimeError("首次运行请为 STORY_PASSWORD 与 LUNA_PASSWORD 配置至少 12 字符的密码")
                if configured["Story"] == configured["Luna"]:
                    raise RuntimeError("两位用户必须使用不同密码")
                for name in ("Story", "Luna"):
                    user_id = conn.execute("INSERT INTO users(username,password_hash) VALUES (?,?)",
                                           (name, password_hash(configured[name]))).lastrowid
                    conn.execute("INSERT INTO statuses VALUES (?, 'unknown', '', NULL, NULL)", (user_id,))
        yield

    app = FastAPI(title="Story-Luna", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def require_json(request):
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise HTTPException(415, "需要 JSON 请求")
        if request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "拒绝跨站请求")

    def user_from_token(conn, token):
        if not token:
            raise HTTPException(401, "请先登录")
        user = conn.execute("""
            SELECT users.id, users.username FROM sessions JOIN users ON users.id = sessions.user_id
            WHERE token_hash = ? AND expires_at > ?
        """, (digest(token), int(time.time()))).fetchone()
        if user is None:
            raise HTTPException(401, "请重新登录")
        return user

    def panel(conn, user):
        rows = conn.execute("""
            SELECT username, kind, note, expires_at, updated_at
            FROM users JOIN statuses ON users.id = statuses.user_id
            ORDER BY users.id
        """).fetchall()
        result = {}
        for row in rows:
            item = dict(row)
            expires = item["expires_at"]
            item["is_expired"] = bool(expires and datetime.fromisoformat(expires) <= now())
            result["me" if item["username"] == user["username"] else "partner"] = item
        return result

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(ROOT / "static" / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/api/login")
    def login(data: Login, request: Request, response: Response):
        require_json(request)
        key = data.username
        instant = time.monotonic()
        with attempt_lock:
            history = attempts[key]
            while history and instant - history[0] > 60:
                history.popleft()
            if len(history) >= 5:
                raise HTTPException(429, "尝试次数过多，请一分钟后再试")
            history.append(instant)
        with db() as conn:
            user = conn.execute("SELECT * FROM users WHERE username = ?", (data.username,)).fetchone()
            if user is None or not hmac.compare_digest(user["password_hash"], password_hash(data.password, user["password_hash"].split(":")[0])):
                raise HTTPException(401, "账号或密码错误")
            token = secrets.token_urlsafe(32)
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
            conn.execute("INSERT INTO sessions VALUES (?, ?, ?)", (digest(token), user["id"], int(time.time()) + SESSION_SECONDS))
            result = panel(conn, user)
        with attempt_lock:
            attempts[key].clear()
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, secure=secure, samesite="strict")
        return result

    @app.post("/api/logout")
    def logout(request: Request, response: Response, session: str | None = Cookie(None, alias=COOKIE)):
        require_json(request)
        if session:
            with db() as conn:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (digest(session),))
        response.delete_cookie(COOKIE, httponly=True, secure=secure, samesite="strict")
        return {"ok": True}

    @app.get("/api/status")
    def status(session: str | None = Cookie(None, alias=COOKIE)):
        with db() as conn:
            return panel(conn, user_from_token(conn, session))

    @app.put("/api/status/me")
    def update(data: Update, request: Request, session: str | None = Cookie(None, alias=COOKIE)):
        require_json(request)
        expires = data.expires_at
        if expires is not None:
            if expires.tzinfo is None or expires.utcoffset() is None:
                raise HTTPException(422, "结束时间必须包含时区")
            expires = expires.astimezone(timezone.utc)
            if expires <= now():
                raise HTTPException(422, "结束时间必须晚于当前时间")
        with db() as conn:
            user = user_from_token(conn, session)
            conn.execute("UPDATE statuses SET kind=?,note=?,expires_at=?,updated_at=? WHERE user_id=?",
                         (data.kind, data.note.strip(), expires.isoformat() if expires else None, now().isoformat(), user["id"]))
            return panel(conn, user)

    return app


app = create_app()
