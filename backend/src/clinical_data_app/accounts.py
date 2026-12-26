import sqlite3
from contextlib import closing
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from .search import RequestModel
from .security import encode_password


class Account(RequestModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=8, max_length=256)
    role: Literal["admin", "user"]


class Update(RequestModel):
    password: str | None = Field(None, min_length=8, max_length=256)
    role: Literal["admin", "user"] | None = None
    enabled: bool | None = None


def seed_admin(database, credentials, force_change):
    with database.transaction() as db:
        if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return
        saved = db.execute("SELECT username,password_hash FROM admin_password "
                           "ORDER BY username=? DESC, rowid LIMIT 1", (credentials.username,)).fetchone()
        username = saved["username"] if saved else credentials.username
        encoded = saved["password_hash"] if saved else f"{credentials.salt.hex()}:{credentials.digest.hex()}"
        db.execute("INSERT INTO users(username,password_hash,role,must_change) VALUES (?,?,'admin',?)",
                   (username, encoded, force_change and not saved))
        db.execute("DELETE FROM admin_password")


def password_hash(password):
    if not password.strip():
        raise HTTPException(422, "密码不能全为空白")
    return encode_password(password)


def users_router(database):
    router = APIRouter(prefix="/api/users")

    @router.get("")
    def users():
        with closing(database.connect()) as db:
            rows = db.execute("SELECT id,username,role,enabled,must_change AS mustChange "
                              "FROM users WHERE deleted=0 ORDER BY id")
            return {"items": [dict(row) for row in rows]}

    @router.post("", status_code=201)
    def create(body: Account):
        name = body.username.strip()
        if not name:
            raise HTTPException(422, "请输入账号")
        try:
            with database.transaction() as db:
                row = db.execute("INSERT INTO users(username,password_hash,role) VALUES (?,?,?)",
                                 (name, password_hash(body.password), body.role))
                return {"id": row.lastrowid}
        except sqlite3.IntegrityError:
            raise HTTPException(409, "账号已存在") from None

    def modify(request, user_id, changes):
        if user_id == request.state.user["id"]:
            raise HTTPException(409, "请通过修改密码管理当前账号")
        with database.transaction() as db:
            assignments = ", ".join(f"{key}=?" for key in changes)
            result = db.execute(f"UPDATE users SET {assignments},generation=generation+1 "
                                "WHERE id=? AND deleted=0", (*changes.values(), user_id))
            if not result.rowcount:
                raise HTTPException(404, "账号不存在")
            if not db.execute("SELECT 1 FROM users WHERE enabled=1 AND deleted=0 AND role='admin'").fetchone():
                raise HTTPException(409, "至少保留一个启用的管理员账号")

    @router.patch("/{user_id:int}", status_code=204)
    def update(request: Request, user_id: int, body: Update):
        changes = body.model_dump(exclude_none=True, exclude={"password"})
        if body.password:
            changes.update(password_hash=password_hash(body.password), must_change=1)
        if not changes:
            raise HTTPException(422, "请选择修改内容")
        modify(request, user_id, changes)

    @router.delete("/{user_id:int}", status_code=204)
    def delete(request: Request, user_id: int):
        modify(request, user_id, {"deleted": 1, "enabled": 0, "password_hash": ""})

    return router
