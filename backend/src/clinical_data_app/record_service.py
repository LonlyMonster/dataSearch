import json
import sqlite3
from contextlib import closing
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field

from .database import Database
from .fields.columns import EXCLUDED_CONTACT_FIELDS, GROUP_NAMES, TEMPLATE_COLUMN_COUNT
from .fields.models import FieldKind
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


def save_record(database, registry, record_id, patch):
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
            "old_value,new_value,old_format,new_format,source) VALUES (?,?,?,?,?,?,?,?,'manual')",
            ((record_id, hospital_no, code, registry[code].display_name, before, after,
              old_formats[code], formats.get(code)) for code, (before, after) in changes.items()),
        )
        return {"id": record_id, "version": patch.version + 1, "changed": len(changes)}


def history_rows(connection, *, limit, cursor, filters, params):
    where = list(filters)
    args = list(params)
    if cursor is not None:
        anchor = connection.execute("SELECT changed_at FROM record_changes WHERE id=?", (cursor,)).fetchone()
        if anchor is None:
            raise HTTPException(422, "历史分页位置无效")
        where.append("(changed_at, id) < (?, ?)")
        args.extend((anchor[0], cursor))
    clause = " WHERE " + " AND ".join(where) if where else ""
    keys = {
        "id": "id", "recordId": "record_id", "hospitalNo": "hospital_no", "fieldCode": "field_code",
        "fieldName": "field_name", "oldValue": "old_value", "newValue": "new_value",
        "oldFormat": "old_format", "newFormat": "new_format",
        "source": "source", "batchId": "batch_id", "changedAt": "changed_at",
    }
    results = connection.execute(
        f"SELECT * FROM record_changes{clause} ORDER BY changed_at DESC, id DESC LIMIT ?",
        (*args, limit + 1),
    ).fetchall()
    return {
        "items": [{key: row[name] for key, name in keys.items()} for row in results[:limit]],
        "nextCursor": results[limit - 1]["id"] if len(results) > limit else None,
    }


def records_router(database: Database, registry: FieldRegistry):
    router = APIRouter()
    registry = {code: field for code, field in registry.items() if field.alias_of is None}
    groups = {
        code: [field for field in registry.values() if field.group_code == code] for code in GROUP_NAMES
    }

    @router.get("/api/records/{record_id:int}")
    def detail(record_id: int):
        with closing(database.connect()) as connection:
            row = read_record(connection, record_id)
            return {
                "id": row["id"], "version": row["version"], "hospitalNo": row["col_013"],
                "name": row["col_002"],
                "groups": [{"code": code, "name": name, "size": len(groups[code])}
                           for code, name in GROUP_NAMES.items()],
            }

    @router.get("/api/records/{record_id:int}/groups/{group_code}")
    def group(record_id: int, group_code: str):
        if group_code not in groups:
            raise HTTPException(404, "字段分组不存在")
        with closing(database.connect()) as connection:
            row = read_record(connection, record_id)
            formats = json.loads(row["cell_formats_json"])
            return {"version": row["version"], "items": [
                field_info(field) | (
                    {"value": None, "format": None, "readOnly": True}
                    if field.field_code in EXCLUDED_CONTACT_FIELDS else
                    {"value": row[field.field_code], "format": (
                        formats.get(field.field_code) if field.kind != FieldKind.TEXT else None
                    )}
                )
                for field in groups[group_code]
            ]}

    @router.patch("/api/records/{record_id:int}")
    def update(record_id: int, patch: RecordPatch):
        return save_record(database, registry, record_id, patch)

    @router.get("/api/records/{record_id:int}/history")
    def history(record_id: int, limit: int = Query(100, ge=1, le=100),
                cursor: int | None = Query(None, ge=1)):
        with closing(database.connect()) as connection:
            read_record(connection, record_id)
            return history_rows(connection, limit=limit, cursor=cursor,
                                filters=["record_id=?"], params=[record_id])

    @router.get("/api/history")
    def all_history(hospitalNo: str = Query("", max_length=256),
                    source: Literal["manual", "import"] | None = None,
                    limit: int = Query(100, ge=1, le=100), cursor: int | None = Query(None, ge=1)):
        conditions, params = [], []
        for name, value in (("hospital_no", hospitalNo.strip()), ("source", source)):
            if value:
                conditions.append(f"{name} = ?")
                params.append(value)
        with closing(database.connect()) as connection:
            return history_rows(connection, limit=limit, cursor=cursor,
                                filters=conditions, params=params)

    @router.get("/api/records/{record_id:int}/originals")
    def originals(record_id: int, before: int | None = Query(None, ge=1)):
        with closing(database.connect()) as connection:
            read_record(connection, record_id)
            rows = connection.execute(
                "SELECT o.batch_id, o.row_number, b.filename, b.completed_at "
                "FROM import_originals o JOIN import_batches b ON b.id=o.batch_id "
                "WHERE o.record_id=? AND (? IS NULL OR o.batch_id<?) "
                "ORDER BY o.batch_id DESC LIMIT 101", (record_id, before, before),
            ).fetchall()
            return {
                "items": [{"batchId": row[0], "rowNumber": row[1], "filename": row[2],
                           "importedAt": row[3]} for row in rows[:100]],
                "nextCursor": rows[99]["batch_id"] if len(rows) > 100 else None,
            }

    @router.get("/api/records/{record_id:int}/originals/{batch_id:int}/{group_code}")
    def original_group(record_id: int, batch_id: int, group_code: str):
        if group_code not in groups:
            raise HTTPException(404, "字段分组不存在")
        with closing(database.connect()) as connection:
            row = connection.execute(
                "SELECT original_cells_json FROM import_originals WHERE record_id=? AND batch_id=?",
                (record_id, batch_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "未找到该记录在此批次的原值")
            original = json.loads(row[0])
            return {"items": [
                field_info(field) | {
                    "original": None if field.field_code in EXCLUDED_CONTACT_FIELDS else original.get(field.field_code),
                    "readOnly": field.field_code in EXCLUDED_CONTACT_FIELDS,
                }
                for field in groups[group_code]
            ]}

    return router
