import json
import sqlite3
from contextlib import closing
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field

from .database import Database
from .fields.columns import EXCLUDED_CONTACT_FIELDS, TEMPLATE_COLUMN_COUNT
from .fields.models import FieldKind
from .fields.record_layout import RecordGroup
from .fields.registry import FieldRegistry
from .imports.staging import json_text
from .imports.template_reader import date_conflicts
from .imports.validator import MISSING, ValueValidationError, enum_options, normalize_value
from .search import RequestModel


class RecordPatch(RequestModel):
    version: int = Field(ge=1)
    values: dict[str, str | None] = Field(max_length=TEMPLATE_COLUMN_COUNT)


def field_info(field):
    return {
        "fieldCode": field.field_code, "displayName": field.display_name, "kind": field.kind,
        "required": field.required, "groupCode": field.group_code,
        "options": enum_options(field) if field.kind == FieldKind.ENUM or field.field_code == "col_005" else {},
    }


def read_record(connection, record_id):
    record = connection.execute("SELECT * FROM records WHERE id = ?", (record_id,)).fetchone()
    if record is None:
        raise HTTPException(404, "住院记录不存在")
    return record


def changed_record(current, submitted, registry):
    if unknown := submitted.keys() - registry.keys():
        raise HTTPException(422, f"含未定义字段（{len(unknown)} 项）")
    merged = {code: current[code] for code in registry}
    problems = {}
    for code, field in registry.items():
        if code in EXCLUDED_CONTACT_FIELDS:
            if code in submitted:
                problems[code] = "此字段仅保留空白显示"
            continue
        raw = submitted.get(code, current[code])
        try:
            value = normalize_value(field, raw)
            if value is MISSING:
                if field.required:
                    raise ValueValidationError("住院号不能为空")
                value = None
            # Validate existing values without changing any field omitted by the client.
            if code in submitted:
                merged[code] = value
        except ValueValidationError as error:
            problems[code] = str(error)
    for earlier, later in date_conflicts(merged):
        problems[later] = f"不得早于{registry[earlier].display_name}"
    if problems:
        raise HTTPException(422, {"message": "请修正有误字段", "fields": problems})
    return {code: (current[code], merged[code]) for code in submitted if current[code] != merged[code]}


def save_record(database, registry, record_id, patch, actor=None, actor_id=None):
    with database.transaction() as connection:
        current = read_record(connection, record_id)
        if current["version"] != patch.version:
            raise HTTPException(409, "记录已更新，请重新载入后再编辑")
        changes = changed_record(current, patch.values, registry)
        if not changes:
            return {"id": record_id, "version": patch.version, "changed": 0}
        formats = json.loads(current["cell_formats_json"])
        old_formats = {code: formats.pop(code, None) for code in changes}
        # Retain the unit of percentages entered as raw Excel fractions.
        for code, (_, value) in changes.items():
            if registry[code].kind != FieldKind.TEXT and value is not None and (old_formats[code] or "").endswith("%"):
                formats[code] = "0.################%"
        hospital_no = changes.get("col_013", (None, current["col_013"]))[1]
        if "col_013" in changes and connection.execute(
            "SELECT 1 FROM drafts WHERE col_013=?", (hospital_no,)
        ).fetchone():
            raise HTTPException(409, {"message": "住院号已有草稿", "fields": {"col_013": "住院号已有草稿"}})
        assignments = ", ".join(f'"{code}" = ?' for code in changes)
        try:
            connection.execute(
                f"UPDATE records SET {assignments}, cell_formats_json=?, last_source='manual', "
                "updated_at=CURRENT_TIMESTAMP, version=version+1 WHERE id=?",
                (*(value[1] for value in changes.values()), json_text(formats), record_id),
            )
        except sqlite3.IntegrityError as error:
            if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                raise HTTPException(409, {"message": "住院号已存在",
                                          "fields": {"col_013": "住院号已存在"}}) from None
            raise
        connection.executemany(
            "INSERT INTO record_changes(record_id,hospital_no,field_code,field_name,"
            "old_value,new_value,old_format,new_format,source,actor,actor_id) VALUES (?,?,?,?,?,?,?,?,'manual',?,?)",
            ((record_id, hospital_no, code, registry[code].display_name, before, after,
              old_formats[code], formats.get(code), actor, actor_id) for code, (before, after) in changes.items()),
        )
        return {"id": record_id, "version": patch.version + 1, "changed": len(changes)}


def history_rows(connection, *, limit, cursor, filters, params):
    where = list(filters)
    args = list(params)
    if cursor is not None:
        anchor = connection.execute("SELECT changed_at FROM record_changes WHERE id=?", (cursor,)).fetchone()
        if anchor is None:
            raise HTTPException(422, "历史分页位置无效")
        where.append("(c.changed_at, c.id) < (?, ?)")
        args.extend((anchor[0], cursor))
    clause = " WHERE " + " AND ".join(where) if where else ""
    keys = {
        "id": "id", "recordId": "record_id", "hospitalNo": "hospital_no", "fieldCode": "field_code",
        "fieldName": "field_name", "oldValue": "old_value", "newValue": "new_value",
        "oldFormat": "old_format", "newFormat": "new_format",
        "source": "source", "batchId": "batch_id", "changedAt": "changed_at",
        "importFilename": "import_filename", "actor": "operator_name", "actorId": "operator_id",
    }
    results = connection.execute(
        "SELECT c.*, b.filename AS import_filename, COALESCE(c.actor,b.actor) AS operator_name, "
        "COALESCE(c.actor_id,b.actor_id,legacy.user_id) AS operator_id FROM record_changes AS c "
        "LEFT JOIN import_batches AS b ON c.source = 'import' AND b.id = c.batch_id "
        "LEFT JOIN legacy_actors AS legacy ON legacy.username = COALESCE(c.actor,b.actor)"
        f"{clause} ORDER BY c.changed_at DESC, c.id DESC LIMIT ?",
        (*args, limit + 1),
    ).fetchall()
    return {
        "items": [{key: row[name] for key, name in keys.items()} for row in results[:limit]],
        "nextCursor": results[limit - 1]["id"] if len(results) > limit else None,
    }


def records_router(database: Database, registry: FieldRegistry, groups: dict[str, RecordGroup]):
    router = APIRouter()
    registry = {code: field for code, field in registry.items() if field.alias_of is None}

    @router.get("/api/records/{record_id:int}")
    def detail(record_id: int):
        with closing(database.connect()) as connection:
            row = read_record(connection, record_id)
            return {
                "id": row["id"], "version": row["version"], "hospitalNo": row["col_013"],
                "name": row["col_002"], "creator": row["creator"], "createdAt": row["created_at"],
                "groups": [{"code": code, "name": group.name, "size": len(group.fields)}
                           for code, group in groups.items()],
            }

    @router.get("/api/records/{record_id:int}/groups/{group_code}")
    def group(record_id: int, group_code: str):
        if group_code not in groups:
            raise HTTPException(404, "字段分组不存在")
        with closing(database.connect()) as connection:
            row = read_record(connection, record_id)
            formats = json.loads(row["cell_formats_json"])
            return {"version": row["version"], "items": [
                field_info(registry[code]) | {"subgroup": subgroup} | (
                    {"value": None, "format": None, "readOnly": True} if code in EXCLUDED_CONTACT_FIELDS else
                    {"value": row[code], "format": formats.get(code) if registry[code].kind != FieldKind.TEXT else None}
                )
                for code, subgroup in groups[group_code].fields.items()
            ]}

    @router.patch("/api/records/{record_id:int}")
    def update(request: Request, record_id: int, patch: RecordPatch):
        user = request.state.user
        return save_record(database, registry, record_id, patch, user["username"], user["id"])

    @router.get("/api/records/{record_id:int}/history")
    def history(record_id: int, limit: int = Query(100, ge=1, le=100),
                cursor: int | None = Query(None, ge=1)):
        with closing(database.connect()) as connection:
            read_record(connection, record_id)
            return history_rows(connection, limit=limit, cursor=cursor,
                                filters=["c.record_id=?"], params=[record_id])

    @router.get("/api/history")
    def all_history(actor: str = "", actorId: int | None = Query(None, ge=1),
                    hospitalNo: str = Query("", max_length=256),
                    source: Literal["manual", "import"] | None = None,
                    limit: int = Query(100, ge=1, le=100), cursor: int | None = Query(None, ge=1)):
        conditions, params = [], []
        if actorId is not None:
            conditions.append("COALESCE(c.actor_id,b.actor_id,legacy.user_id) = ?")
            params.append(actorId)
        if actor.strip():
            conditions.append("COALESCE(c.actor,b.actor) = ?")
            params.append(actor.strip())
        for name, value in (("hospital_no", hospitalNo.strip()), ("source", source)):
            if value:
                conditions.append(f"c.{name} = ?")
                params.append(value)
        with closing(database.connect()) as connection:
            return history_rows(connection, limit=limit, cursor=cursor,
                                filters=conditions, params=params)

    return router
