import json
from contextlib import closing
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from .fields.columns import EXCLUDED_CONTACT_FIELDS, TEMPLATE_COLUMN_COUNT
from .imports.coordinator import MAX_RECORDS
from .imports.template_reader import date_conflicts
from .imports.validator import MISSING, ValueValidationError, normalize_value
from .record_service import field_info
from .search import RequestModel, SearchRequest, build_search_query, compare_decimals


class Number(RequestModel):
    hospital_no: str = Field(max_length=32767)
    draft_id: int | None = None


class DraftSearch(SearchRequest):
    owner: str = Field("", max_length=128)
    sort_field: str = "updated"


class Edit(RequestModel):
    revision: int
    values: dict[str, str | None] = Field(max_length=TEMPLATE_COLUMN_COUNT)


def now():
    return datetime.now(UTC).isoformat()


def draft_row(db, user, draft_id):
    row = db.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if not row or (user["role"] != "admin" and row["owner_id"] != user["id"]):
        raise HTTPException(404, "草稿不存在或已提交")
    return row


def check_number(db, user, number, exclude=None):
    if not number:
        return {"message": "住院号不能为空"}
    if db.execute("SELECT 1 FROM records WHERE col_013=?", (number,)).fetchone():
        return {"message": "该住院号已存在正式记录"}
    row = db.execute("SELECT id,owner_id FROM drafts WHERE col_013=?", (number,)).fetchone()
    if row and row["id"] != exclude:
        if row["owner_id"] == user["id"]:
            return {"message": "已有同号草稿", "draftId": row["id"]}
        return {"message": "该住院号已有其他用户正在录入"}
    return {}


def require_number(db, user, number, exclude=None):
    conflict = check_number(db, user, number, exclude)
    if conflict:
        raise HTTPException(409, {**conflict, "fields": {"col_013": conflict["message"]}})


def validate(values, registry):
    valid, errors, invalid = {}, {}, {}
    for code, raw in values.items():
        try:
            value = normalize_value(registry[code], raw)
            if value is not MISSING:
                valid[code] = value
        except ValueValidationError as error:
            invalid[code] = raw
            errors[code] = str(error)
    for earlier, later in date_conflicts(valid):
        errors[later] = f"不得早于{registry[earlier].display_name}"
    return valid, invalid, errors


def drafts_router(database, registry, groups):
    router = APIRouter(prefix="/api/drafts")
    codes = {code for group in groups.values() for code in group.fields} - EXCLUDED_CONTACT_FIELDS

    def state(row):
        values = {code: row[code] for code in codes if row[code] is not None}
        values.update(json.loads(row["invalid_values"]))
        return {"values": values, "errors": json.loads(row["errors"]),
                "revisions": json.loads(row["revisions"]), "version": row["version"],
                "updated": row["updated"], "editor": row["editor"]}

    @router.post("/check")
    def check(request: Request, body: Number):
        user = request.state.user
        with closing(database.connect()) as db:
            if body.draft_id is not None:
                draft_row(db, user, body.draft_id)
            return check_number(db, user, body.hospital_no.strip(), body.draft_id)

    @router.post("", status_code=201)
    def create(request: Request, body: Number):
        number = body.hospital_no.strip()
        user = request.state.user
        with database.transaction() as db:
            require_number(db, user, number)
            result = db.execute("INSERT INTO drafts(owner_id, editor, updated, col_013, filled) "
                                "VALUES (?,?,?,?,1)", (user["id"], user["username"], now(), number))
            return {"id": result.lastrowid}

    @router.post("/search")
    def search(request: Request, body: DraftSearch):
        user = request.state.user
        metadata = {"updated", "owner", "editor", "filled", "invalid"}
        query = body.model_copy(update={"sort_field": "col_016"}) if body.sort_field in metadata else body
        where, args, order = build_search_query(query, registry)
        if body.sort_field in metadata:
            order = f"{body.sort_field} {body.sort_direction.upper()}, id DESC"
        if user["role"] != "admin":
            where += (" AND " if where else " WHERE ") + "owner_id=?"
            args.append(user["id"])
        elif body.owner.strip():
            where += (" AND " if where else " WHERE ") + "username=?"
            args.append(body.owner.strip())
        source = ("(SELECT d.*,u.username,u.username || CASE WHEN u.deleted THEN '（已删除）' "
                  "ELSE '' END AS owner FROM drafts d JOIN users u ON d.owner_id=u.id)")
        with closing(database.connect()) as db:
            db.create_collation("EXACT_DECIMAL", compare_decimals)
            db.execute("BEGIN")
            total = db.execute(f"SELECT count(*) FROM {source}{where}", args).fetchone()[0]
            rows = db.execute(f"SELECT id,version,col_002,col_013,col_016,owner,editor,updated,filled,invalid "
                              f"FROM {source}{where} ORDER BY {order} LIMIT ? OFFSET ?",
                              (*args, body.page_size, (body.page - 1) * body.page_size))
            items = []
            for row in rows:
                values = dict(row)
                values["filled"] = f"{row['filled']}/{len(groups)}"
                items.append({"id": values.pop("id"), "version": values.pop("version"), "values": values})
            return {"items": items, "total": total}

    @router.get("/{draft_id:int}")
    def detail(request: Request, draft_id: int):
        with closing(database.connect()) as db:
            data = state(draft_row(db, request.state.user, draft_id))
            data["groups"] = [
                {"code": key, "name": group.name, "items": [
                    field_info(registry[code]) | {"subgroup": subgroup, "readOnly": code not in codes}
                    for code, subgroup in group.fields.items()
                ]} for key, group in groups.items()
            ]
            return data

    @router.patch("/{draft_id:int}/groups/{group}")
    def save(request: Request, draft_id: int, group: str, body: Edit):
        if group not in groups or body.values.keys() - (groups[group].fields.keys() & codes):
            raise HTTPException(422, "大类或字段无效")
        user = request.state.user
        with database.transaction() as db:
            row = draft_row(db, user, draft_id)
            data = state(row)
            revisions = data["revisions"]
            if revisions.get(group, 0) != body.revision:
                raise HTTPException(409, "当前大类已在其他窗口修改，请重新载入后核对")
            values = data["values"] | body.values
            number = (values["col_013"] or "").strip()
            if number != row["col_013"]:
                if len(number) > 32767:
                    raise HTTPException(422, "住院号过长")
                require_number(db, user, number, draft_id)
            valid, invalid, errors = validate(values, registry)
            occupied = valid.keys() | invalid.keys()
            filled = sum(bool(g.fields.keys() & occupied) for g in groups.values())
            problems = sum(bool(g.fields.keys() & errors.keys()) for g in groups.values())
            revisions[group] = body.revision + 1
            changes = {code: valid.get(code) for code in body.values}
            changes.update(editor=user["username"], updated=now(), filled=filled, invalid=problems,
                           invalid_values=json.dumps(invalid), errors=json.dumps(errors),
                           revisions=json.dumps(revisions))
            assignments = ", ".join(f"{key}=?" for key in changes)
            db.execute(f"UPDATE drafts SET {assignments},version=version+1 WHERE id=?",
                       (*changes.values(), draft_id))
            return state(draft_row(db, user, draft_id))

    @router.post("/{draft_id:int}/submit")
    def submit(request: Request, draft_id: int, version: int):
        user = request.state.user
        with database.transaction() as db:
            row = draft_row(db, user, draft_id)
            if version != row["version"]:
                raise HTTPException(409, "草稿已更新，请重新载入后核对")
            valid, _, errors = validate(state(row)["values"], registry)
            require_number(db, user, row["col_013"], draft_id)
            if errors:
                raise HTTPException(422, {"message": "请修正标记的大类后再提交", "fields": errors})
            if db.execute("SELECT count(*) FROM records").fetchone()[0] >= MAX_RECORDS:
                raise HTTPException(409, "提交后将超过 100,000 条记录上限")
            columns = ",".join(valid)
            marks = ",".join("?" for _ in valid)
            result = db.execute(f"INSERT INTO records({columns},creator,last_source) "
                                f"VALUES ({marks},?,'manual')", (*valid.values(), user["username"]))
            db.execute("DELETE FROM drafts WHERE id=?", (draft_id,))
            return {"id": result.lastrowid, "hospitalNo": row["col_013"]}

    @router.delete("/{draft_id:int}", status_code=204)
    def delete(request: Request, draft_id: int, version: int):
        user = request.state.user
        with database.transaction() as db:
            row = draft_row(db, user, draft_id)
            if version != row["version"]:
                raise HTTPException(409, "草稿已更新，请重新查询后确认")
            db.execute("INSERT INTO draft_deletions(draft_id,hospital_no,owner_id,actor) VALUES (?,?,?,?)",
                       (draft_id, row["col_013"], row["owner_id"], user["username"]))
            db.execute("DELETE FROM drafts WHERE id=?", (draft_id,))

    return router
