import hmac
import os
from asyncio import CancelledError, create_task, sleep, to_thread
from contextlib import asynccontextmanager, closing, suppress
from io import BytesIO
from pathlib import Path
from random import SystemRandom
from threading import Lock
from urllib.parse import quote, urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field
from starlette.staticfiles import StaticFiles

from .api.downloads import TemporaryDownload
from .api.export_settings import export_settings_router
from .api.imports import XLSX, imports_router
from .api.saved_queries import saved_queries_router
from .config import AppConfig
from .database import Database
from .export_service import ExportError, ExportRequest, build_export
from .fields.columns import EXCLUDED_CONTACT_FIELDS
from .fields.record_layout import load_record_layout
from .fields.registry import load_registry
from .imports.coordinator import ImportCoordinator
from .logging_config import record_internal_error
from .record_service import field_info, records_router
from .schema.migrations import migrate
from .search import (
    LIST_FIELDS,
    SearchRequest,
    build_search_query,
    compare_decimals,
)
from .security import AdminCredentials, AuthStore, CapacityExceeded, encode_password

SESSION_COOKIE = "__Host-clinical-session"
CAPTCHA_COOKIE = "__Host-clinical-captcha"
DEFAULT_FIELDS = Path(__file__).resolve().parents[2] / "resources/field_definitions.json"


class LoginRequest(BaseModel):
    username: str = Field(max_length=128)
    password: str = Field(max_length=256)
    captcha: str = Field(max_length=16)


class PasswordChangeRequest(BaseModel):
    currentPassword: str = Field(min_length=1, max_length=256)
    newPassword: str = Field(min_length=8, max_length=256)


def render_captcha(code: str) -> bytes:
    rng = SystemRandom()
    image = Image.new("RGB", (156, 54), "#eef2f7")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=28)
    for _ in range(7):
        points = [(rng.randrange(156), rng.randrange(54)) for _ in range(2)]
        draw.line(points, fill="#bec8d7", width=1)
    for index, character in enumerate(code):
        draw.text((12 + index * 34, rng.randrange(6, 16)), character, font=font, fill="#20334e")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def create_app(
    config: AppConfig | None = None,
    auth_provider: AdminCredentials | None = None,
    *,
    origin: str | None = None,
    store: AuthStore | None = None,
    registry_path: Path = DEFAULT_FIELDS,
    frontend_dir: Path | None = None,
) -> FastAPI:
    config = config or AppConfig.from_environment()
    if config.host != "127.0.0.1":
        raise ValueError("应用仅允许绑定 127.0.0.1")
    auth_provider = auth_provider or AdminCredentials.from_environment()
    origin = origin or os.environ["CLINICAL_HTTPS_ORIGIN"]
    url = urlsplit(origin)
    if (
        url.scheme != "https" or not url.hostname or origin != f"https://{url.netloc}"
        or url.username is not None
    ):
        raise ValueError("CLINICAL_HTTPS_ORIGIN 必须为 HTTPS 源")
    store = store or AuthStore()
    database = Database(config.database_path)
    registry = load_registry(registry_path)
    record_groups, display_registry = load_record_layout(registry_path.with_name("record_layout.json"), registry)

    imports = ImportCoordinator(database, registry, config.preflight_dir)
    export_lock = Lock()
    credential_lock = Lock()
    credentials = auth_provider

    async def expire_staging():
        while True:
            await sleep(60)
            await to_thread(imports.cleanup)

    @asynccontextmanager
    async def lifespan(_app):
        nonlocal credentials
        migrate(database, registry)
        with closing(database.connect()) as connection:
            saved = connection.execute(
                "SELECT password_hash FROM admin_password WHERE username = ?", (auth_provider.username,),
            ).fetchone()
            if saved is not None:
                credentials = AdminCredentials.from_hash(auth_provider.username, saved[0])
        imports.cleanup()
        expiry = create_task(expire_staging())
        try:
            yield
        finally:
            expiry.cancel()
            with suppress(CancelledError):
                await expiry
            await to_thread(imports.close)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(imports_router(imports, registry_path.parent / "template/项目.xlsx"))
    app.include_router(records_router(database, display_registry, record_groups))
    app.include_router(saved_queries_router(database, registry))
    app.include_router(export_settings_router(database, display_registry, record_groups))

    def verify_origin(request: Request) -> None:
        if request.headers.get("origin") != origin:
            raise HTTPException(403, "请求来源不受信任")

    @app.middleware("http")
    async def protect_api(request: Request, call_next):
        try:
            path = request.url.path
            if path.startswith("/api/") and path not in {
                "/api/health", "/api/auth/captcha", "/api/auth/login"
            }:
                token = request.cookies.get(SESSION_COOKIE, "")
                session = store.get_session(token)
                if session is None:
                    raise HTTPException(401, "会话已失效，请重新登录")
                if request.method not in {"GET", "HEAD", "OPTIONS"}:
                    verify_origin(request)
                    supplied = request.headers.get("x-csrf-token", "")
                    if not hmac.compare_digest(supplied.encode(), session[0].encode()):
                        raise HTTPException(403, "请求校验失败")
            response = await call_next(request)
        except HTTPException as error:
            response = JSONResponse({"detail": error.detail}, status_code=error.status_code)
        except Exception as error:  # noqa: BLE001 - HTTP boundary logs only safe metadata
            diagnostic = record_internal_error(error)
            response = JSONResponse({"detail": "服务器处理失败", "diagnosticId": diagnostic}, 500)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, _error: RequestValidationError):
        if request.url.path == "/api/auth/login":
            store.consume_challenge(request.cookies.get(CAPTCHA_COOKIE, ""), "")
        return JSONResponse({"detail": "请求字段或格式无效"}, 422)

    @app.get("/api/health")
    def health():
        with closing(database.connect()) as connection:
            connection.execute("SELECT 1").fetchone()
        return {"status": "ok", "storage": "server"}

    @app.post("/api/auth/captcha", dependencies=[Depends(verify_origin)])
    def captcha(request: Request):
        try:
            token, code = store.issue_challenge(request.cookies.get(CAPTCHA_COOKIE, ""))
        except CapacityExceeded:
            raise HTTPException(429, "验证码请求过多，请稍后重试") from None
        response = Response(render_captcha(code), media_type="image/png")
        response.set_cookie(CAPTCHA_COOKIE, token, max_age=60, secure=True, httponly=True,
                            samesite="strict")
        return response

    @app.post("/api/auth/login", dependencies=[Depends(verify_origin)])
    def login(body: LoginRequest, request: Request, response: Response):
        if not store.consume_challenge(request.cookies.get(CAPTCHA_COOKIE, ""), body.captcha):
            raise HTTPException(401, "账号、密码或验证码无效")
        with credential_lock:
            if not credentials.verify(body.username, body.password):
                raise HTTPException(401, "账号、密码或验证码无效")
            try:
                token = store.start_session(request.cookies.get(SESSION_COOKIE, ""))
            except CapacityExceeded:
                raise HTTPException(429, "登录请求过多，请稍后重试") from None
        response.set_cookie(SESSION_COOKIE, token, secure=True, httponly=True, samesite="strict")
        response.delete_cookie(CAPTCHA_COOKIE, secure=True, httponly=True, samesite="strict")
        return {"authenticated": True}

    def current_session(request: Request, *, active: bool = False):
        session = store.get_session(request.cookies.get(SESSION_COOKIE, ""), active=active)
        if session is None:
            raise HTTPException(401, "会话已失效，请重新登录")
        return {"csrfToken": session[0], "remainingMs": session[1]}

    @app.get("/api/session")
    def session(request: Request):
        return current_session(request)

    @app.post("/api/session/activity")
    def activity(request: Request):
        return current_session(request, active=True)

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response):
        store.end_session(request.cookies.get(SESSION_COOKIE, ""))
        response.delete_cookie(SESSION_COOKIE, secure=True, httponly=True, samesite="strict")
        return {"authenticated": False}

    @app.post("/api/auth/password", status_code=204)
    def change_password(body: PasswordChangeRequest, request: Request, response: Response):
        nonlocal credentials
        if not body.newPassword.strip() or body.newPassword == body.currentPassword:
            raise HTTPException(422, "新密码不能全为空白，也不能与当前密码相同")
        with credential_lock:
            current_session(request)
            if not credentials.verify(credentials.username, body.currentPassword):
                raise HTTPException(422, "当前密码不正确")
            encoded = encode_password(body.newPassword)
            with database.transaction() as connection:
                connection.execute(
                    "INSERT INTO admin_password(username, password_hash) VALUES (?, ?) "
                    "ON CONFLICT(username) DO UPDATE SET password_hash=excluded.password_hash",
                    (credentials.username, encoded),
                )
            credentials = AdminCredentials.from_hash(credentials.username, encoded)
            store.end_all_sessions()
        response.delete_cookie(SESSION_COOKIE, secure=True, httponly=True, samesite="strict")

    @app.get("/api/fields")
    def fields():
        return {"items": [
            field_info(f)
            for f in registry.values() if f.filterable and not f.sensitive
        ]}

    @app.get("/api/field-mapping")
    def field_mapping():
        return {"items": [{
            "column": field.excel_column,
            "header": field.original_header,
            "fieldCode": field.field_code,
            "displayName": display_registry[field.alias_of or field.field_code].display_name,
            "aliasOf": field.alias_of,
            "ignored": field.field_code in EXCLUDED_CONTACT_FIELDS,
        } for field in registry.values()]}

    @app.post("/api/records/search")
    def search(body: SearchRequest):
        where, parameters, order = build_search_query(body, registry)
        with closing(database.connect()) as connection:
            connection.create_collation("EXACT_DECIMAL", compare_decimals)
            connection.execute("BEGIN")
            total = connection.execute(f"SELECT count(*) FROM records{where}", parameters).fetchone()[0]
            columns = ", ".join(LIST_FIELDS)
            rows = connection.execute(
                f"SELECT id, version, {columns} FROM records{where} ORDER BY {order} LIMIT ? OFFSET ?",
                [*parameters, body.page_size, (body.page - 1) * body.page_size],
            ).fetchall()
        return {
            "items": [
                {"id": row["id"], "version": row["version"],
                 "values": {code: row[code] for code in LIST_FIELDS}}
                for row in rows
            ],
            "total": total, "page": body.page, "pageSize": body.page_size,
            "sortField": body.sort_field, "sortDirection": body.sort_direction,
        }

    @app.post("/api/exports")
    def export(body: ExportRequest):
        with export_lock:
            try:
                file, filename = build_export(
                    database, display_registry if body.field_codes is not None else registry,
                    registry_path.parent / "template/项目.xlsx",
                    registry_path.parent / "template_manifest.json", body, config.data_dir / "exports",
                    field_codes=body.field_codes,
                )
            except ExportError as exc:
                raise HTTPException(422, str(exc)) from None
        return TemporaryDownload(
            file, media_type=XLSX, disposition=f"attachment; filename*=UTF-8''{quote(filename)}",
        )

    configured_frontend = os.environ.get("CLINICAL_FRONTEND_DIR")
    if frontend_dir is None and configured_frontend:
        frontend_dir = Path(configured_frontend)
    if frontend_dir is not None:
        index = frontend_dir / "index.html"
        if not index.is_file():
            raise ValueError("客户端构建目录缺少 index.html")
        app.mount("/assets", StaticFiles(directory=frontend_dir / "assets"), name="assets")

        @app.get("/")
        def index_page():
            return FileResponse(index)

    return app


def run() -> None:
    import uvicorn

    config = AppConfig.from_environment()
    app = create_app(config)
    uvicorn.run(app, host=config.host, port=config.port, access_log=False)


if __name__ == "__main__":
    run()
