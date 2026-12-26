from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from clinical_data_app.imports.coordinator import ImportConflict, ImportCoordinator

from .downloads import TemporaryDownload

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class CommitRequest(BaseModel):
    warningsConfirmed: bool = False


def imports_router(coordinator: ImportCoordinator, template: Path) -> APIRouter:
    router = APIRouter(prefix="/api/imports")

    def protect(operation, *args):
        try:
            return operation(*args)
        except KeyError:
            raise HTTPException(404, "导入任务不存在或已过期") from None
        except ImportConflict as exc:
            raise HTTPException(409, str(exc)) from None

    def public(job):
        return {key: value for key, value in asdict(job).items() if key not in {"file_hash", "touched", "actor_id"}}

    @router.get("/template.xlsx")
    def download_template():
        if not template.is_file():
            raise HTTPException(503, "模板资源尚未配置")
        return FileResponse(template, filename="项目.xlsx", media_type=XLSX)

    @router.post("/preflight", status_code=202)
    def preflight(file: UploadFile):
        name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not name.lower().endswith(".xlsx") or len(name) > 255:
            raise HTTPException(422, "请选择 .xlsx 文件")
        return public(protect(coordinator.start, name, file.file))

    @router.get("/{preflight_id}")
    def status(preflight_id: str):
        return public(protect(coordinator.get, preflight_id))

    @router.get("/{preflight_id}/errors.xlsx")
    def errors(preflight_id: str):
        report = protect(coordinator.report, preflight_id)
        return TemporaryDownload(
            report, media_type=XLSX, disposition='attachment; filename="validation-issues.xlsx"',
        )

    @router.post("/{preflight_id}/commit", status_code=202)
    def commit(request: Request, preflight_id: str, body: CommitRequest):
        user = request.state.user
        return public(protect(coordinator.commit, preflight_id, body.warningsConfirmed,
                              user["username"], user["id"]))

    @router.delete("/{preflight_id}", status_code=204)
    def cancel(preflight_id: str):
        protect(coordinator.cancel, preflight_id)

    return router
