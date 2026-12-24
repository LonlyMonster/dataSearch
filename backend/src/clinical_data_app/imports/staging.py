import json
import re
from dataclasses import asdict
from pathlib import Path

from clinical_data_app.database import Database

from .models import Issue, ParsedRow


def json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def calculate_diff(row: ParsedRow, existing) -> dict:
    old_formats = json.loads(existing["cell_formats_json"]) if existing is not None else {}
    return {
        code: (existing[code] if existing is not None else None, value,
               old_formats.get(code), row.formats.get(code))
        for code, value in row.values.items()
        if existing is None or existing[code] != value or old_formats.get(code) != row.formats.get(code)
    }


class PreflightStore:
    def __init__(self, directory: Path):
        self.directory = directory

    def path_for(self, job_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}", job_id):
            raise ValueError("invalid preflight id")
        return self.directory / f"{job_id}.sqlite3"

    def database(self, job_id: str) -> Database:
        return Database(self.path_for(job_id))

    def remove(self, job_id: str) -> None:
        path = self.path_for(job_id)
        for artifact in (path, path.with_suffix(".sqlite3-wal"), path.with_suffix(".sqlite3-shm")):
            artifact.unlink(missing_ok=True)

    def initialize(self, connection) -> None:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS preflight_meta (key TEXT PRIMARY KEY, value_json TEXT NOT NULL)
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS staged_rows (
                row_number INTEGER PRIMARY KEY, hospital_no TEXT NOT NULL,
                original_cells_json TEXT NOT NULL, values_json TEXT NOT NULL,
                formats_json TEXT NOT NULL, provided_fields_json TEXT NOT NULL,
                action TEXT NOT NULL, changes_json TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS issues (id INTEGER PRIMARY KEY, issue_json TEXT NOT NULL)
        """)

    def insert_row(self, connection, row: ParsedRow, action: str, changes: dict) -> None:
        connection.execute(
            "INSERT INTO staged_rows VALUES (?,?,?,?,?,?,?,?)",
            (
                row.number, row.values["col_013"],
                json_text({code: asdict(cell) for code, cell in row.originals.items()}),
                json_text(row.values), json_text(row.formats), json_text(sorted(row.values)),
                action, json_text(changes),
            ),
        )

    def insert_issue(self, connection, issue: Issue) -> None:
        connection.execute("INSERT INTO issues (issue_json) VALUES (?)", (json_text(asdict(issue)),))
