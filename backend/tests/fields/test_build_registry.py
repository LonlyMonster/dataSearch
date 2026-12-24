from pathlib import Path

from clinical_data_app.fields.build_registry import build_registry

TEMPLATE = Path(__file__).parents[2] / "resources" / "template" / "项目.xlsx"

def test_registry_is_complete_and_matches_approved_counts():
    fields = build_registry(TEMPLATE)
    assert len(fields) == len({field.field_code for field in fields}) == 630
    assert {field.excel_column for field in fields if field.kind.value == "date"} == {
        "O", "P", "Q", "R", "SW", "WB", "XC",
    }
    assert {field.kind.value for field in fields} == {"date", "text"}
    assert all(field.excel_number_format == ("yyyy-mm-dd" if field.kind.value == "date" else "@")
               for field in fields)
    by_code = {field.field_code: field for field in fields}
    assert "col_111" not in by_code
    assert [by_code[code].excel_column for code in ("col_449", "col_453", "col_457", "col_461")] == [
        "SX", "TB", "TF", "TL",
    ]
    assert {field.excel_column: field.alias_of for field in fields if field.alias_of} == {
        "SU": "col_002", "SV": "col_005", "SW": "col_017",
        "VZ": "col_002", "WA": "col_013", "WB": "col_017",
    }
    assert fields[12].field_code == "col_013"
    assert fields[12].original_header == "A1.住院号"
    assert fields[12].required is True
    assert sum(field.required for field in fields) == 1
    assert len({field.group_code for field in fields}) == 18

def test_ambiguous_time_fields_remain_text():
    fields = build_registry(TEMPLATE)
    by_code = {field.field_code: field for field in fields}
    for code in ("col_044", "col_046", "col_253", "col_258", "col_263"):
        assert by_code[code].kind.value == "text"
