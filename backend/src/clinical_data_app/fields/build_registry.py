from collections import Counter
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from .columns import (
    DATE_COLUMNS,
    GROUP_COLUMNS,
    GROUP_NAMES,
    NUMERIC_COLUMNS,
    SEARCHABLE_COLUMNS,
    SENSITIVE_COLUMNS,
)
from .models import FieldDefinition, FieldKind

COLUMN_GROUPS = {
    index: group for group, indexes in GROUP_COLUMNS.items() for index in indexes
}


def classify_column(index: int, header: str) -> FieldKind:
    if index in DATE_COLUMNS:
        return FieldKind.DATE
    if index == 5:
        return FieldKind.ENUM
    if index not in NUMERIC_COLUMNS:
        return FieldKind.TEXT
    if index == 25:
        return FieldKind.MONEY
    if any(token in header for token in ("%", "％", "百分比", "塌陷率", "狭窄程度")):
        return FieldKind.PERCENTAGE
    if any(token in header for token in ("计数", "天数", "次数", "吻合口数")):
        return FieldKind.INTEGER
    return FieldKind.DECIMAL


def build_from_sheet(sheet: Worksheet) -> list[FieldDefinition]:
    if sheet.title != "Sheet1" or (sheet.max_row, sheet.max_column) != (1, 502):
        raise ValueError("模板必须为仅包含 502 列表头的 Sheet1")
    headers = [cell.value for cell in sheet[1]]
    if any(cell.data_type != "s" or not cell.value.strip() for cell in sheet[1]):
        raise ValueError("模板的每一列表头必须为非空文本")
    if headers[12] != "A1.住院号":
        raise ValueError("模板第 13 列必须为 A1.住院号")

    normalized = [" ".join(header.split()) for header in headers]
    counts = Counter(normalized)
    group_counts = Counter(zip((COLUMN_GROUPS[index] for index in range(1, 503)), normalized))
    definitions = []
    for index, (cell, label) in enumerate(zip(sheet[1], normalized, strict=True), 1):
        group = COLUMN_GROUPS[index]
        name = f"{GROUP_NAMES[group]} / {label}" if counts[label] > 1 else label
        if group_counts[group, label] > 1:
            name += f" ({cell.column_letter})"
        definitions.append(
            FieldDefinition(
                field_code=f"col_{index:03d}",
                column_index=index,
                excel_column=cell.column_letter,
                original_header=cell.value,
                display_name=name,
                group_code=group,
                group_name=GROUP_NAMES[group],
                kind=classify_column(index, cell.value),
                required=index == 13,
                sensitive=index in SENSITIVE_COLUMNS,
                searchable=index in SEARCHABLE_COLUMNS,
                filterable=True,
                decimal_places=None,
                excel_number_format=cell.number_format,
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
