from dataclasses import dataclass
from enum import StrEnum


class FieldKind(StrEnum):
    TEXT = "text"
    ENUM = "enum"
    INTEGER = "integer"
    DECIMAL = "decimal"
    MONEY = "money"
    PERCENTAGE = "percentage"
    DATE = "date"

@dataclass(frozen=True)
class FieldDefinition:
    field_code: str
    column_index: int
    excel_column: str
    original_header: str
    display_name: str
    group_code: str
    group_name: str
    kind: FieldKind
    required: bool
    sensitive: bool
    searchable: bool
    filterable: bool
    decimal_places: int | None
    excel_number_format: str
    alias_of: str | None = None
