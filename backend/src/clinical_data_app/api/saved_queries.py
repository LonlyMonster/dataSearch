import json
import sqlite3
from contextlib import closing

from clinical_data_app.imports.staging import json_text
from clinical_data_app.search import RequestModel, SearchRequest, build_search_query
from fastapi import APIRouter, HTTPException, Response
from pydantic import Field


class SavedQueryRequest(RequestModel):
    name: str = Field(max_length=60)
    conditions: SearchRequest


def saved_queries_router(database, registry):
    router = APIRouter(prefix="/api/saved-queries")

    @router.get("")
    def list_saved():
        with closing(database.connect()) as connection:
            rows = connection.execute(
                "SELECT id, name, conditions_json FROM saved_queries ORDER BY id DESC"
            )
            return {"items": [
                {"id": row["id"], "name": row["name"], "conditions": json.loads(row["conditions_json"])}
                for row in rows
            ]}

    @router.post("", status_code=201)
    def save(body: SavedQueryRequest):
        name = body.name.strip()
        query = body.conditions
        if not name:
            raise HTTPException(422, "请输入常用查询名称")
        if not (query.keyword.strip() or query.surgery_date_from or query.surgery_date_to or query.filters):
            raise HTTPException(422, "请先填写查询条件")
        build_search_query(query, registry)
        conditions = query.model_dump(mode="json", by_alias=True, exclude={"page", "page_size"})
        with database.transaction() as connection:
            try:
                identifier = connection.execute(
                    "INSERT INTO saved_queries (name, conditions_json) VALUES (?, ?)",
                    (name, json_text(conditions)),
                ).lastrowid
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                    raise HTTPException(409, "已有同名常用查询，请换一个名称") from None
                raise
        return {"id": identifier, "name": name, "conditions": conditions}

    @router.delete("/{query_id:int}", status_code=204)
    def delete_saved(query_id: int):
        with database.transaction() as connection:
            connection.execute("DELETE FROM saved_queries WHERE id = ?", (query_id,))
        return Response(status_code=204)

    return router
