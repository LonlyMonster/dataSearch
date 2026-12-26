import json
import sqlite3
from contextlib import closing

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field

from ..export_service import ExportError, export_field_name, selectable_fields, selected_fields
from ..fields.columns import TEMPLATE_COLUMN_COUNT
from ..imports.staging import json_text
from ..search import RequestModel


class ExportPresetRequest(RequestModel):
    name: str = Field(max_length=60)
    field_codes: list[str] = Field(min_length=1, max_length=TEMPLATE_COLUMN_COUNT)


def export_settings_router(database, registry, groups):
    router = APIRouter(prefix="/api/export-settings")
    allowed = selectable_fields(registry)
    fields = [
        {"code": code, "name": export_field_name(allowed[code]), "group": group.name, "subgroup": subgroup}
        for group in groups.values()
        for code, subgroup in group.fields.items()
        if code in allowed
    ]

    @router.get("")
    def settings(request: Request):
        with closing(database.connect()) as connection:
            rows = connection.execute(
                "SELECT id, name, field_codes_json FROM export_presets WHERE owner_id=? ORDER BY id DESC",
                (request.state.user["id"],),
            )
            presets = [
                {"id": row["id"], "name": row["name"], "fieldCodes": json.loads(row["field_codes_json"])}
                for row in rows
            ]
        return {"fields": fields, "presets": presets}

    @router.post("/presets", status_code=201)
    def save_preset(request: Request, body: ExportPresetRequest):
        name = body.name.strip()
        if not name:
            raise HTTPException(422, "请输入常用导出字段名称")
        try:
            codes = [field.field_code for field in selected_fields(registry, body.field_codes)]
        except ExportError as error:
            raise HTTPException(422, str(error)) from None
        with database.transaction() as connection:
            try:
                identifier = connection.execute(
                    "INSERT INTO export_presets (owner_id, name, field_codes_json) VALUES (?, ?, ?)",
                    (request.state.user["id"], name, json_text(codes)),
                ).lastrowid
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                    raise HTTPException(409, "已有同名常用导出字段，请换一个名称") from None
                raise
        return {"id": identifier, "name": name, "fieldCodes": codes}

    @router.delete("/presets/{preset_id:int}", status_code=204)
    def delete_preset(request: Request, preset_id: int):
        with database.transaction() as connection:
            connection.execute("DELETE FROM export_presets WHERE id=? AND owner_id=?",
                               (preset_id, request.state.user["id"]))
        return Response(status_code=204)

    return router
