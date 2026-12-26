import json
from pathlib import Path

from .columns import ALIAS_BY_POSITION, TEMPLATE_COLUMN_COUNT, field_code_for_position
from .models import FieldDefinition, FieldKind

type FieldRegistry = dict[str, FieldDefinition]


def load_registry(path: Path) -> FieldRegistry:
    entries = json.loads(path.read_text(encoding="utf-8"))
    fields = [FieldDefinition(**(entry | {"kind": FieldKind(entry["kind"])})) for entry in entries]
    expected = [(index, field_code_for_position(index), ALIAS_BY_POSITION.get(index))
                for index in range(1, TEMPLATE_COLUMN_COUNT + 1)]
    if [(field.column_index, field.field_code, field.alias_of) for field in fields] != expected:
        raise ValueError(f"字段字典必须按模板顺序包含 {TEMPLATE_COLUMN_COUNT} 个唯一列")
    return {field.field_code: field for field in fields}
