import json
from pathlib import Path

from .models import FieldDefinition, FieldKind

type FieldRegistry = dict[str, FieldDefinition]


def load_registry(path: Path) -> FieldRegistry:
    entries = json.loads(path.read_text(encoding="utf-8"))
    fields = [FieldDefinition(**(entry | {"kind": FieldKind(entry["kind"])})) for entry in entries]
    expected = [f"col_{index:03d}" for index in range(1, 503)]
    if [field.field_code for field in fields] != expected:
        raise ValueError("字段字典必须按顺序包含 502 个唯一字段")
    return {field.field_code: field for field in fields}
