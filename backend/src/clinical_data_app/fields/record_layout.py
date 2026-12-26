import json
from dataclasses import dataclass, replace
from pathlib import Path

from .registry import FieldRegistry


@dataclass(frozen=True)
class RecordGroup:
    name: str
    fields: dict[str, str | None]


def load_record_layout(path: Path, registry: FieldRegistry) -> tuple[dict[str, RecordGroup], FieldRegistry]:
    """Apply display labels and ordering without modifying the Excel template registry."""
    layout = json.loads(path.read_text(encoding="utf-8"))
    visible = {code for code, field in registry.items() if field.alias_of is None}
    updates = {}
    groups = {}
    for group_code, group in layout.items():
        fields = {}
        for section in group["sections"]:
            for code, name in section["fields"].items():
                if code not in visible or code in updates or not name.strip():
                    raise ValueError(f"住院记录展示字段无效或重复：{code}")
                fields[code] = section["name"]
                updates[code] = replace(
                    registry[code], display_name=name, group_code=group_code, group_name=group["name"],
                )
        if not fields:
            raise ValueError(f"住院记录展示分组没有字段：{group_code}")
        groups[group_code] = RecordGroup(group["name"], fields)
    if missing := visible - updates.keys():
        raise ValueError(f"住院记录展示配置缺少 {len(missing)} 个字段")
    return groups, registry | updates
