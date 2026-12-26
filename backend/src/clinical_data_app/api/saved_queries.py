import json
import sqlite3
from contextlib import closing
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field

from clinical_data_app.imports.staging import json_text
from clinical_data_app.search import RequestModel, SearchRequest, build_search_query

Scope = Literal["drafts", "records"]


class Conditions(SearchRequest):
    owner: str = Field("", max_length=128)


class SavedQueryRequest(RequestModel):
    name: str = Field(max_length=60)
    conditions: Conditions


def saved_queries_router(database, registry):
    router = APIRouter(prefix="/api/saved-queries")

    @router.get("")
    def list_saved(request: Request, scope: Scope = "records"):
        with closing(database.connect()) as connection:
            rows = connection.execute(
                "SELECT id, name, conditions_json FROM saved_queries "
                "WHERE owner_id=? AND scope=? ORDER BY id DESC", (request.state.user["id"], scope)
            )
            return {"items": [
                {"id": row["id"], "name": row["name"], "conditions": json.loads(row["conditions_json"])}
                for row in rows
            ]}

    @router.post("", status_code=201)
    def save(request: Request, body: SavedQueryRequest, scope: Scope = "records"):
        name = body.name.strip()
        query = body.conditions
        if not name:
            raise HTTPException(422, "请输入常用查询名称")
        if not (query.owner.strip() or query.keyword.strip() or query.surgery_date_from or query.surgery_date_to or query.filters):
            raise HTTPException(422, "请先填写查询条件")
        if scope != "drafts" or query.sort_field not in {"updated", "editor", "owner", "invalid", "filled"}:
            build_search_query(query, registry)
        else:
            build_search_query(query.model_copy(update={"sort_field": "col_016"}), registry)
        conditions = query.model_dump(mode="json", by_alias=True, exclude={"page", "page_size"})
        with database.transaction() as connection:
            try:
                identifier = connection.execute(
                    "INSERT INTO saved_queries (name, conditions_json, owner_id, scope) VALUES (?, ?, ?, ?)",
                    (name, json_text(conditions), request.state.user["id"], scope),
                ).lastrowid
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                    raise HTTPException(409, "已有同名常用查询，请换一个名称") from None
                raise
        return {"id": identifier, "name": name, "conditions": conditions}

    @router.delete("/{query_id:int}", status_code=204)
    def delete_saved(request: Request, query_id: int, scope: Scope = "records"):
        with database.transaction() as connection:
            connection.execute("DELETE FROM saved_queries WHERE id = ? AND owner_id=? AND scope=?",
                               (query_id, request.state.user["id"], scope))
        return Response(status_code=204)

    return router
