from pathlib import Path

from clinical_data_app.fields.build_registry import build_registry

TEMPLATE = Path(__file__).parents[2] / "resources" / "template" / "项目.xlsx"

def test_registry_is_complete_and_matches_approved_counts():
    fields = build_registry(TEMPLATE)
    assert len(fields) == 502
    assert [field.field_code for field in fields] == [f"col_{i:03d}" for i in range(1, 503)]
    assert sum(field.kind.value in {"integer", "decimal", "money", "percentage"} for field in fields) == 224
    assert sum(field.kind.value == "date" for field in fields) == 14
    assert sum(field.kind.value in {"text", "enum"} for field in fields) == 264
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
