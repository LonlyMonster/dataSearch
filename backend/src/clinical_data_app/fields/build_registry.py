from collections import Counter
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from .columns import (
    DATE_COLUMNS,
    GROUP_COLUMNS,
    GROUP_NAMES,
    SEARCHABLE_COLUMNS,
    SENSITIVE_COLUMNS,
    ALIAS_BY_POSITION,
    LEGACY_INDEX_BY_POSITION,
    TEMPLATE_COLUMN_COUNT,
    field_code_for_position,
)
from .models import FieldDefinition, FieldKind

COLUMN_GROUPS = {
    index: group for group, indexes in GROUP_COLUMNS.items() for index in indexes
}


def group_for_position(position: int) -> str:
    legacy = LEGACY_INDEX_BY_POSITION.get(position)
    if legacy in range(104, 110):
        return "postop_labs"
    if legacy is not None:
        return COLUMN_GROUPS[legacy]
    return "postop_labs" if position < 180 else "ecg_followup"


def kind_for_position(position: int) -> FieldKind:
    alias = ALIAS_BY_POSITION.get(position)
    legacy = int(alias[4:]) if alias else LEGACY_INDEX_BY_POSITION.get(position)
    return FieldKind.DATE if legacy in DATE_COLUMNS else FieldKind.TEXT


def build_from_sheet(sheet: Worksheet) -> list[FieldDefinition]:
    if sheet.title != "Sheet1" or (sheet.max_row, sheet.max_column) != (1, TEMPLATE_COLUMN_COUNT):
        raise ValueError(f"模板必须为仅包含 {TEMPLATE_COLUMN_COUNT} 列表头的 Sheet1")
    headers = [cell.value for cell in sheet[1]]
    if any(cell.data_type != "s" or not cell.value.strip() for cell in sheet[1]):
        raise ValueError("模板的每一列表头必须为非空文本")
    if headers[12] != "A1.住院号":
        raise ValueError("模板第 13 列必须为 A1.住院号")

    normalized = [" ".join(header.split()) for header in headers]
    visible_labels = [(group_for_position(index), label) for index, label in enumerate(normalized, 1)
                      if index not in ALIAS_BY_POSITION]
    counts = Counter(label for _, label in visible_labels)
    group_counts = Counter(visible_labels)
    definitions = []
    for index, (cell, label) in enumerate(zip(sheet[1], normalized, strict=True), 1):
        group = group_for_position(index)
        alias = ALIAS_BY_POSITION.get(index)
        legacy = LEGACY_INDEX_BY_POSITION.get(index)
        dimension = sheet.column_dimensions.get(cell.column_letter)
        name = f"{GROUP_NAMES[group]} / {label}" if counts[label] > 1 else label
        if group_counts[group, label] > 1:
            name += f" ({cell.column_letter})"
        definitions.append(
            FieldDefinition(
                field_code=field_code_for_position(index),
                column_index=index,
                excel_column=cell.column_letter,
                original_header=cell.value,
                display_name=name,
                group_code=group,
                group_name=GROUP_NAMES[group],
                kind=kind_for_position(index),
                required=index == 13,
                sensitive=legacy in SENSITIVE_COLUMNS or alias is not None,
                searchable=legacy in SEARCHABLE_COLUMNS,
                filterable=alias is None,
                decimal_places=None,
                excel_number_format=dimension.number_format if dimension is not None else cell.number_format,
                alias_of=alias,
            )
        )
    return definitions


def build_registry(template_path: Path) -> list[FieldDefinition]:
    workbook = load_workbook(template_path)
    try:
        if workbook.sheetnames != ["Sheet1"]:
            raise ValueError("模板只能包含 Sheet1")
        return build_from_sheet(workbook["Sheet1"])
    finally:
        workbook.close()
