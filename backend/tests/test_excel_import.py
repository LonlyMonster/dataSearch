import json
import time
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

import pytest
from clinical_data_app.database import Database
from clinical_data_app.fields.registry import load_registry
from clinical_data_app.imports.coordinator import ImportConflict, ImportCoordinator
from clinical_data_app.imports.template_reader import read_and_validate
from clinical_data_app.schema.migrations import migrate
from openpyxl import Workbook, load_workbook

RESOURCES = Path(__file__).parents[1] / "resources"


@pytest.fixture
def registry():
    return load_registry(RESOURCES / "field_definitions.json")


def make_workbook(path, registry, rows, *, warning=False):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sheet1"
    sheet.append([field.original_header for field in registry.values()])
    if warning:
        sheet["M1"] = " " + sheet["M1"].value
    for row_number, values in enumerate(rows, 2):
        for col, value in values.items():
            sheet[f"{col}{row_number}"] = value
    sheet["AA2"].number_format = "0.000"
    workbook.save(path)
    workbook.close()


def wait_for(coordinator, job, status):
    until = time.monotonic() + 5
    while time.monotonic() < until:
        result = coordinator.get(job.preflightId)
        if result.status not in {"running", "queued", "committing"}:
            assert result.status == status, result
            return result
        time.sleep(0.01)
    pytest.fail(f"等待 {status} 超时")


def test_raw_numeric_xml_is_preserved(tmp_path, registry):
    source = tmp_path / "source.xlsx"
    path = tmp_path / "precise.xlsx"
    make_workbook(source, registry, [{"M": "H1", "AA": 12.5}])
    with ZipFile(source) as original, ZipFile(path, "w") as modified:
        for name in original.namelist():
            data = original.read(name)
            if name == "xl/worksheets/sheet1.xml":
                data = data.replace(b"<v>12.5</v>", b"<v>12.50000000000000100</v>")
            modified.writestr(name, data)
    parsed = read_and_validate(path, registry)
    assert not parsed.has_errors
    row = parsed.rows[0]
    assert row.values["col_027"] == "12.50000000000000100"
    assert row.originals["col_027"].raw == "12.50000000000000100"
    assert row.originals["col_027"].number_format == "0.000"


def test_bad_headers_missing_id_and_duplicate_ids_are_reported(tmp_path, registry):
    source = tmp_path / "source.xlsx"
    make_workbook(source, registry, [{"M": "H1"}, {"M": "H1"}, {"B": "测试"}])
    result = read_and_validate(source, registry)
    assert {(issue.row, issue.column) for issue in result.issues} == {(2, "M"), (3, "M"), (4, "M")}

    workbook = load_workbook(source)
    workbook.active["M1"] = "错误表头"
    workbook.save(source)
    workbook.close()
    result = read_and_validate(source, registry)
    assert result.has_errors
    assert result.issues[0].row == 1


def test_new_template_aliases_and_followup_mapping(tmp_path, registry):
    path = tmp_path / "new.xlsx"
    make_workbook(path, registry, [{"M": "H1", "WA": "H1", "SX": "窦性心律", "TB": "房颤"}])
    parsed = read_and_validate(path, registry)
    assert not parsed.issues
    assert parsed.rows[0].values == {"col_013": "H1", "col_449": "窦性心律", "col_453": "房颤"}
    assert parsed.rows[0].originals.keys().isdisjoint({code for code, field in registry.items() if field.alias_of})

    make_workbook(path, registry, [{"M": "H1", "WA": "H2"}])
    parsed = read_and_validate(path, registry)
    assert [(issue.row, issue.column) for issue in parsed.issues] == [(2, "WA")]

    workbook = load_workbook(path)
    workbook.active.delete_cols(503, 128)
    workbook.save(path)
    workbook.close()
    parsed = read_and_validate(path, registry)
    assert parsed.has_errors and not parsed.rows


def test_only_selected_fields_require_dates(tmp_path, registry):
    path = tmp_path / "types.xlsx"
    row = {"M": "001", "A": "待随访", "LH": "术后第 1 天", "AA": "未测", "E": "自定义手术"}
    make_workbook(path, registry, [row | {column: "待确认" for column in ("O", "P", "Q", "R", "XC")}])
    parsed = read_and_validate(path, registry)
    assert {issue.column for issue in parsed.issues} == {"O", "P", "Q", "R", "XC"}
    make_workbook(path, registry, [row | {"P": "2026-01-02", "Q": "2026-01-01"}])
    parsed = read_and_validate(path, registry)
    assert [(issue.column, issue.reason) for issue in parsed.issues] == [("Q", "日期不得早于A4. 入院日期")]
    make_workbook(path, registry, [row | {"P": "2026-01-01", "Q": "2026-01-02"}])
    parsed = read_and_validate(path, registry)
    assert not parsed.issues
    assert [parsed.rows[0].values[code] for code in ("col_001", "col_254", "col_027", "col_005")] == [
        "待随访", "术后第 1 天", "未测", "自定义手术",
    ]


def test_commit_preserves_blank_fields_and_originals_and_requires_warning_confirmation(
    tmp_path, registry
):
    database = Database(tmp_path / "data.sqlite3")
    migrate(database, registry)
    coordinator = ImportCoordinator(database, registry, tmp_path / "staging")
    source = tmp_path / "source.xlsx"
    try:
        make_workbook(source, registry, [{"M": "H1", "AA": 68.2}, {"M": "H2"}], warning=True)
        with source.open("rb") as upload:
            job = coordinator.start(source.name, upload)
        preview = wait_for(coordinator, job, "ready")
        assert (preview.created, preview.warnings) == (2, 1)
        with pytest.raises(ImportConflict, match="请先确认"):
            coordinator.commit(job.preflightId, False)
        coordinator.commit(job.preflightId, True)
        wait_for(coordinator, job, "committed")
        make_workbook(source, registry, [{"M": "H1", "B": "补充姓名"}, {"M": "H2"}, {"M": "H3", "B": "新增姓名"}])
        with source.open("rb") as upload:
            next_job = coordinator.start(source.name, upload)
        preview = wait_for(coordinator, next_job, "ready")
        assert (preview.created, preview.updated, preview.unchanged) == (1, 1, 1)
        coordinator.commit(next_job.preflightId, False)
        wait_for(coordinator, next_job, "committed")
        with closing(database.connect()) as connection:
            result = connection.execute("SELECT col_002,col_027,version FROM records WHERE col_013='H1'").fetchone()
            assert tuple(result) == ("补充姓名", "68.2", 2)
            original = connection.execute(
                "SELECT original_cells_json FROM import_originals ORDER BY batch_id,row_number"
            ).fetchall()
            assert len(original) == 5
            assert json.loads(original[0][0])["col_027"]["raw"] == "68.2"
            changes = connection.execute(
                "SELECT hospital_no,field_code,old_value,new_value,source FROM record_changes"
            ).fetchall()
            assert [tuple(change) for change in changes] == [("H1", "col_002", None, "补充姓名", "import")]
    finally:
        coordinator.close()


def test_blocked_batch_and_failed_commit_do_not_write_records(tmp_path, registry, monkeypatch):
    database = Database(tmp_path / "data.sqlite3")
    migrate(database, registry)
    coordinator = ImportCoordinator(database, registry, tmp_path / "staging")
    source = tmp_path / "source.xlsx"
    try:
        make_workbook(source, registry, [{"M": "H1"}, {"M": "H1"}])
        with source.open("rb") as upload:
            job = coordinator.start(source.name, upload)
        blocked = wait_for(coordinator, job, "blocked")
        assert blocked.errors == 2
        assert {item["row"] for item in blocked.issuePreview} == {2, 3}
        assert all(item["reason"] == "文件内住院号重复" for item in blocked.issuePreview)
        with closing(coordinator.report(job.preflightId)) as report:
            workbook = load_workbook(report)
            assert workbook.active.max_row == 3
            workbook.close()
        with pytest.raises(ImportConflict):
            coordinator.commit(job.preflightId, True)
        coordinator.cancel(job.preflightId)
        assert not coordinator.store.path_for(job.preflightId).exists()
        make_workbook(source, registry, [{"M": "H2"}, {"M": "H3"}])
        with source.open("rb") as upload:
            job = coordinator.start(source.name, upload)
        wait_for(coordinator, job, "ready")
        original_merge = coordinator._merge

        def failing_merge(connection, row, *args):
            result = original_merge(connection, row, *args)
            if row.number == 3:
                raise RuntimeError("injected failure")
            return result

        monkeypatch.setattr(coordinator, "_merge", failing_merge)
        coordinator.commit(job.preflightId, False)
        wait_for(coordinator, job, "failed")
        with closing(database.connect()) as connection:
            for table in ["records", "import_batches", "record_changes", "import_originals"]:
                assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    finally:
        coordinator.close()
