import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field, replace
from hashlib import file_digest
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

from clinical_data_app.database import Database
from clinical_data_app.fields.registry import FieldRegistry
from clinical_data_app.logging_config import record_internal_error

from .error_report import build_error_report
from .models import ParsedRow
from .staging import PreflightStore, calculate_diff, json_text
from .template_reader import date_conflicts, general_issue, make_issue, read_and_validate

MAX_RECORDS = 100_000
TTL = 1800
BUSY = {"queued", "running", "committing"}


class ImportConflict(ValueError):
    pass


@dataclass
class Job:
    preflightId: str
    filename: str
    touched: float
    status: str = "queued"
    totalRows: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    errors: int = 0
    warnings: int = 0
    file_hash: str = ""
    message: str | None = None
    actor: str | None = None
    actor_id: int | None = None
    batchId: int | None = None
    issuePreview: list[dict[str, str | int]] = field(default_factory=list)


class ImportCoordinator:
    def __init__(self, database: Database, registry: FieldRegistry, directory: Path):
        self.database = database
        self.registry = registry
        self.store = PreflightStore(directory)
        self.directory = directory
        self.lock = Lock()
        self.jobs: dict[str, Job] = {}
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="excel-import")

    def cleanup(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.lock:
            for path in self.directory.iterdir():
                job_id = path.name.split(".", 1)[0]
                if (
                    job_id not in self.jobs and len(job_id) == 32
                    and all(char in "0123456789abcdef" for char in job_id)
                    and path.name[len(job_id):] in {".sqlite3", ".sqlite3-wal", ".sqlite3-shm", ".xlsx"}
                ):
                    path.unlink(missing_ok=True)
            cutoff = monotonic() - TTL
            for job_id, job in list(self.jobs.items()):
                if job.status not in BUSY and job.touched < cutoff:
                    self.store.remove(job_id)
                    del self.jobs[job_id]

    def close(self):
        self.executor.shutdown(wait=True)
        with self.lock:
            for job_id in self.jobs:
                self.store.remove(job_id)
            self.jobs.clear()

    def start(self, filename: str, upload) -> Job:
        self.directory.mkdir(parents=True, exist_ok=True)
        job_id = uuid4().hex
        job = Job(job_id, filename, monotonic())
        with self.lock:
            if len(self.jobs) >= 16 or any(item.status in BUSY for item in self.jobs.values()):
                raise ImportConflict("已有导入任务正在处理，或待处理任务过多")
            self.jobs[job_id] = job
        path = self.directory / f"{job_id}.xlsx"
        try:
            with path.open("xb") as output:
                total = 0
                while chunk := upload.read(1024 * 1024):
                    total += len(chunk)
                    if total > 128 * 1024**2:
                        raise ImportConflict("上传文件超过 128 MB")
                    output.write(chunk)
            self.executor.submit(self._preflight, job, path)
        except BaseException:
            path.unlink(missing_ok=True)
            with self.lock:
                self.jobs.pop(job_id, None)
            raise
        return self.get(job_id)

    def get(self, job_id: str) -> Job:
        with self.lock:
            return replace(self.jobs[job_id])

    def cancel(self, job_id: str) -> None:
        with self.lock:
            job = self.jobs[job_id]
            if job.status in BUSY:
                raise ImportConflict("任务正在运行，请等待处理结束")
            self.store.remove(job_id)
            del self.jobs[job_id]

    def report(self, job_id: str):
        with self.lock:
            job = self.jobs[job_id]
            if job.status not in {"blocked", "ready"} or not (job.errors or job.warnings):
                raise ImportConflict("当前任务没有可下载的问题清单")
            with closing(self.store.database(job_id).connect()) as connection:
                return build_error_report(
                    connection.execute("SELECT issue_json FROM issues ORDER BY id"), self.directory,
                )

    def commit(self, job_id: str, warnings_confirmed: bool, actor: str | None = None,
               actor_id: int | None = None) -> Job:
        with self.lock:
            job = self.jobs[job_id]
            if job.status in {"committing", "committed"}:
                return replace(job)
            if job.status != "ready":
                raise ImportConflict("只有校验通过的任务可以提交")
            if job.warnings and not warnings_confirmed:
                raise ImportConflict("请先确认校验警告")
            job.actor = actor
            job.actor_id = actor_id
            job.status = "committing"
            self.executor.submit(self._commit_worker, job)
            return replace(job)

    def _publish(self, job: Job, **changes):
        with self.lock:
            for name, value in changes.items():
                setattr(job, name, value)
            job.touched = monotonic()

    def _preflight(self, job: Job, path: Path):
        self._publish(job, status="running")
        try:
            with path.open("rb") as uploaded:
                checksum = file_digest(uploaded, "sha256").hexdigest()
            counters = {"created": 0, "updated": 0, "unchanged": 0, "errors": 0, "warnings": 0}
            examples = []
            with closing(self.database.connect()) as live, self.store.database(job.preflightId).transaction() as staged:
                self.store.initialize(staged)
                live.execute("BEGIN")

                def stage(row):
                    old = live.execute("SELECT * FROM records WHERE col_013=?",
                                       (row.values["col_013"],)).fetchone()
                    if old is not None:
                        incoming_conflicts = set(date_conflicts(row.values))
                        for earlier, later in date_conflicts(dict(old) | row.values):
                            if (earlier, later) not in incoming_conflicts and (
                                earlier in row.values or later in row.values
                            ):
                                field = self.registry[later if later in row.values else earlier]
                                issue(make_issue(row.number, field, row.values.get(field.field_code),
                                                 "该日期与保留的已有日期顺序冲突"))
                    diff = calculate_diff(row, old)
                    action = "created" if old is None else "updated" if diff else "unchanged"
                    counters[action] += 1
                    self.store.insert_row(staged, row, action, diff)

                def issue(item):
                    counters["errors" if item.severity == "error" else "warnings"] += 1
                    self.store.insert_issue(staged, item)
                    if item.severity == "error" and len(examples) < 5:
                        examples.append({
                            "row": item.row, "column": item.column,
                            "reason": item.reason, "fieldName": item.display_name,
                        })

                result = read_and_validate(path, self.registry, on_row=stage, on_issue=issue)
                current_count = live.execute("SELECT COUNT(*) FROM records").fetchone()[0]
                if current_count + counters["created"] > MAX_RECORDS:
                    issue(general_issue("提交后将超过 100,000 条记录上限"))
                status = "blocked" if counters["errors"] else "ready"
                staged.execute("INSERT INTO preflight_meta VALUES (?,?)", (
                    "summary", json_text({"fileHash": checksum, "filename": job.filename,
                                         "status": status, "totalRows": result.total, **counters}),
                ))
            self._publish(
                job, status=status, file_hash=checksum, totalRows=result.total,
                issuePreview=examples, **counters,
            )
        except Exception as exc:  # noqa: BLE001 - worker reports only sanitized metadata
            self._failed(job, exc)
        finally:
            path.unlink(missing_ok=True)

    def _failed(self, job: Job, exc: Exception):
        diagnostic = record_internal_error(exc)
        self.store.remove(job.preflightId)
        message = str(exc) if isinstance(exc, ImportConflict) else f"处理失败（{diagnostic}）"
        self._publish(job, status="failed", message=message)

    def _commit_worker(self, job: Job):
        try:
            counters = {"created": 0, "updated": 0, "unchanged": 0}
            with closing(self.store.database(job.preflightId).connect()) as staged, self.database.transaction() as live:
                new_count = live.execute("SELECT COUNT(*) FROM records").fetchone()[0]
                batch_id = live.execute(
                    "INSERT INTO import_batches(filename,file_hash,total_rows,warnings,actor,actor_id,status) "
                    "VALUES (?,?,?,?,?,?,'committed')",
                    (job.filename, job.file_hash, job.totalRows, job.warnings, job.actor, job.actor_id),
                ).lastrowid
                rows = staged.execute(
                    "SELECT row_number, values_json, formats_json, action, changes_json "
                    "FROM staged_rows ORDER BY row_number"
                )
                for entry in rows:
                    row = ParsedRow(entry["row_number"], json.loads(entry["values_json"]),
                                    json.loads(entry["formats_json"]))
                    result = self._merge(live, row, batch_id, entry, counters)
                    if result == "created" and new_count + counters["created"] > MAX_RECORDS:
                        raise ImportConflict("提交后将超过 100,000 条记录上限")
                live.execute(
                    "UPDATE import_batches SET created=?,updated=?,unchanged=? WHERE id=?",
                    (counters["created"], counters["updated"], counters["unchanged"], batch_id),
                )
            self._publish(job, status="committed", batchId=batch_id, **counters)
        except Exception as exc:  # noqa: BLE001 - rollback handled by Database.transaction
            self._failed(job, exc)
        else:
            self.store.remove(job.preflightId)

    def _merge(self, connection, row, batch_id, entry, counters):
        hospital = row.values["col_013"]
        old = connection.execute("SELECT * FROM records WHERE col_013=?", (hospital,)).fetchone()
        changes = calculate_diff(row, old)
        if old is not None and any(
            earlier in row.values or later in row.values
            for earlier, later in date_conflicts(dict(old) | row.values)
        ):
            raise ImportConflict("预检后相关日期已变化，请重新上传校验")
        # Conditions can have changed since preflight. Never commit a different preview silently.
        action = "created" if old is None else "updated" if changes else "unchanged"
        if action != entry["action"] or json.loads(json_text(changes)) != json.loads(entry["changes_json"]):
            raise ImportConflict("预检后相关记录已变化，请重新上传校验")
        formats = json.loads(old["cell_formats_json"]) if old else {}
        if changes:
            for code, (_, _, _, new_format) in changes.items():
                if new_format is None:
                    formats.pop(code, None)
                else:
                    formats[code] = new_format
        if old is None:
            columns = ",".join(f'"{name}"' for name in row.values if name in self.registry)
            placeholders = ",".join("?" for _ in row.values)
            connection.execute(
                f"INSERT INTO records({columns},cell_formats_json,last_source,creator) "
                f"VALUES ({placeholders},?,'import',(SELECT actor FROM import_batches WHERE id=?))",
                (*row.values.values(), json_text(formats), batch_id),
            )
        else:
            record_id = old["id"]
            if changes:
                assignments = ",".join(f'"{code}"=?' for code in changes if code in self.registry)
                connection.execute(
                    f"UPDATE records SET {assignments},cell_formats_json=?,last_source='import',"
                    "updated_at=CURRENT_TIMESTAMP,version=version+1 WHERE id=?",
                    (*(value[1] for value in changes.values()), json_text(formats), record_id),
                )
                connection.executemany(
                    "INSERT INTO record_changes(record_id,hospital_no,field_code,field_name,"
                    "old_value,new_value,old_format,new_format,source,batch_id) VALUES (?,?,?,?,?,?,?,?,'import',?)",
                    ((record_id, hospital, code, self.registry[code].display_name, *change, batch_id)
                     for code, change in changes.items()),
                )
        counters[action] += 1
        return action
