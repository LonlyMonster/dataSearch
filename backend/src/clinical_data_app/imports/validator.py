import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from openpyxl.utils.datetime import WINDOWS_EPOCH, from_excel

from clinical_data_app.fields.models import FieldDefinition, FieldKind

from .models import WorkbookCell

NUMBER_KINDS = {FieldKind.INTEGER, FieldKind.DECIMAL, FieldKind.MONEY, FieldKind.PERCENTAGE}
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")
MISSING = object()


class ValueValidationError(ValueError):
    pass


def enum_options(field: FieldDefinition) -> dict[str, str]:
    return dict(re.findall(r"([1-7])=([^\s)]+)", field.original_header))


def date_value(raw: str, numeric: bool, epoch: datetime) -> str:
    try:
        if numeric:
            value = Decimal(raw)
            serial = int(value)
            if not 1 <= serial <= 2_958_465 or (epoch == WINDOWS_EPOCH and serial == 60):
                raise ValueError
            return from_excel(serial, epoch).date().isoformat()
        normalized = raw.strip().replace("/", "-").replace("年", "-").replace("月", "-").rstrip("日")
        if match := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", normalized):
            return date(*map(int, match.groups())).isoformat()
        return datetime.fromisoformat(normalized).date().isoformat()
    except (ValueError, TypeError, OverflowError, InvalidOperation):
        raise ValueValidationError("日期无效，请填写明确的年月日") from None


def exact_number(text: str, integer: bool, number_format: str) -> str:
    try:
        if not NUMBER.fullmatch(text) or len(text) > 512:
            raise InvalidOperation
        value = Decimal(text)
        if abs(value.adjusted()) > 308 or value.as_tuple().exponent < -512:
            raise InvalidOperation
        if integer and value != value.to_integral_value():
            raise ValueValidationError("此字段要求整数")
    except InvalidOperation:
        raise ValueValidationError("数值格式无效") from None

    if number_format.lower() in {"general", "@"}:
        return format(value, "f")
    # Support unambiguous numeric, currency, accounting and percent display formats.
    cleaned = re.sub(r'"[^"]*"|\\.|\[\$[^\]]*\]|\[[A-Za-z]+\]|[_*].', "", number_format)
    sections = cleaned.split(";")
    section = sections[1] if value < 0 and len(sections) > 1 else sections[0]
    if value == 0 and len(sections) > 2:
        section = sections[2]
    section = re.sub(r"[\s()$¥￥€£+\-]", "", section)
    match = re.fullmatch(r"([#0?]+(?:,[#0?]+)*)(?:\.([#0?]+))?(%)?", section)
    if match is None:
        raise ValueValidationError("无法无损解释数值显示格式")
    decimals = match[2] or ""
    required = decimals.rfind("0") + 1 + (2 if match[3] else 0)
    fixed = format(value, "f")
    precision = max(0, -value.as_tuple().exponent)
    if required > precision:
        if "." not in fixed:
            fixed += "."
        fixed += "0" * (required - precision)
    return fixed


def normalize_cell(field: FieldDefinition, cell: WorkbookCell, epoch=WINDOWS_EPOCH):
    raw = cell.raw
    if cell.kind == "e" or (cell.formula is not None and not raw):
        raise ValueValidationError("单元格包含 Excel 错误或没有公式缓存值")
    if raw is None or not raw.strip():
        return MISSING
    if len(raw) > 32767:
        raise ValueValidationError("单元格内容超过 Excel 长度上限")
    if field.kind == FieldKind.DATE:
        return date_value(raw, cell.kind == "n", epoch)
    if field.kind in NUMBER_KINDS:
        if cell.kind == "b":
            raise ValueValidationError("数值字段不能填写布尔值")
        return exact_number(raw.strip(), field.kind == FieldKind.INTEGER, cell.number_format)
    if field.kind == FieldKind.ENUM:
        values = enum_options(field)
        value = raw.strip()
        if value in values:
            return value
        if value in values.values():
            return next(code for code, label in values.items() if label == value)
        raise ValueValidationError("请选择模板中列出的手术种类")
    if cell.kind == "n" and field.field_code in {
        "col_007", "col_009", "col_010", "col_013", "col_014"
    }:
        integer = re.fullmatch(r"([+-]?[0-9]+)(?:\.0+)?", raw)
        if integer:
            value = integer[1]
            if re.fullmatch(r"0+", cell.number_format):
                value = value.zfill(len(cell.number_format))
            return value
    return raw.strip() if field.required else raw


def normalize_value(field: FieldDefinition, raw: object):
    if isinstance(raw, float):
        raise ValueValidationError("请使用精确数值原串")
    kind = "n" if isinstance(raw, (int, Decimal)) else "s"
    return normalize_cell(field, WorkbookCell(None if raw is None else str(raw), kind))
