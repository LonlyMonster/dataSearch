from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from clinical_data_app.database import Database
from clinical_data_app.export_service import build_export
from clinical_data_app.fields.registry import load_registry
from clinical_data_app.imports.template_reader import read_and_validate
from clinical_data_app.schema.migrations import migrate
from clinical_data_app.search import SearchRequest
from openpyxl import load_workbook

RESOURCES = Path(__file__).parents[1] / "resources"
TEMPLATE = RESOURCES / "template/项目.xlsx"
MANIFEST = RESOURCES / "template_manifest.json"


def test_filtered_export_keeps_headers_styles_number_formats_and_literal_text(tmp_path):
    registry = load_registry(RESOURCES / "field_definitions.json")
    database = Database(tmp_path / "records.db")
    migrate(database, registry)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO records(col_013,col_002,col_016,col_017,col_027) VALUES (?,?,?,?,?)",
            ("000123", "=不应作为公式", "2026-01-01", "2026-01-02", "68.200"),
        )
        connection.execute(
            "INSERT INTO records(col_013,col_002,col_016) VALUES ('000456','其他','2026-02-01')"
        )
    file, name = build_export(database, registry, TEMPLATE, MANIFEST,
                              SearchRequest(keyword="000123"), tmp_path)
    assert name.startswith("住院数据_") and name.endswith(".xlsx")
    with closing(file):
        exported = tmp_path / "export.xlsx"
        exported.write_bytes(file.read())
    workbook = load_workbook(exported)
    original = load_workbook(TEMPLATE)
    try:
        sheet = workbook["Sheet1"]
        assert (sheet.max_row, sheet.max_column) == (2, 630)
        assert [cell.value for cell in sheet[1]] == [cell.value for cell in original["Sheet1"][1]]
        assert sheet["A1"]._style == original["Sheet1"]["A1"]._style
        assert sheet.row_dimensions[1].height == original["Sheet1"].row_dimensions[1].height
        assert sheet["M2"].value == "000123" and sheet["M2"].data_type == "s"
        assert sheet["B2"].data_type == "s"
        assert sheet["Q2"].is_date
        assert sheet["WA2"].value == sheet["M2"].value
        assert sheet["SU2"].value == sheet["VZ2"].value == sheet["B2"].value
        assert sheet["SW2"].value == sheet["WB2"].value == sheet["Q2"].value
        assert sheet["AA2"].data_type == "s" and sheet["AA2"].value == "68.200"
    finally:
        workbook.close()
        original.close()
    with ZipFile(exported) as archive:
        assert b'<c r="AA2" t="inlineStr">' in archive.read("xl/worksheets/sheet1.xml")
    roundtrip = read_and_validate(exported, registry)
    assert not roundtrip.has_errors
    assert roundtrip.rows[0].values["col_027"] == "68.200"

    full, _ = build_export(database, registry, TEMPLATE, MANIFEST, SearchRequest(page=2), tmp_path)
    with closing(full):
        workbook = load_workbook(full, read_only=True)
        try:
            assert workbook["Sheet1"]["M2"].value == "000456"
            assert workbook["Sheet1"]["M3"].value == "000123"
        finally:
            workbook.close()


def test_export_preserves_long_decimal_as_text(tmp_path):
    registry = load_registry(RESOURCES / "field_definitions.json")
    database = Database(tmp_path / "records.db")
    migrate(database, registry)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO records(col_013,col_027) VALUES ('H001','12.50000000000000100')"
        )
    exported, _ = build_export(database, registry, TEMPLATE, MANIFEST, SearchRequest(), tmp_path)
    with closing(exported), closing(load_workbook(exported)) as book:
        assert book["Sheet1"]["AA2"].value == "12.50000000000000100"
