from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from .fields.columns import SEARCHABLE_COLUMNS
from .fields.models import FieldKind
from .fields.registry import FieldRegistry
from .imports.validator import enum_options

LIST_FIELDS = ("col_002", "col_013", "col_005", "col_449", "col_453", "col_457", "col_461")
NUMBER_KINDS = {FieldKind.INTEGER, FieldKind.DECIMAL, FieldKind.PERCENTAGE, FieldKind.MONEY}
COMPARISONS = {"eq": "=", "ne": "!=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}


class RequestModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class FilterCondition(RequestModel):
    field_code: str
    operator: Literal["eq", "ne", "gt", "gte", "lt", "lte", "between", "in", "contains",
                      "starts_with", "is_empty"]
    value: str | int | list[str | int] | None = None


class SearchRequest(RequestModel):
    keyword: str = Field("", max_length=256)
    surgery_date_from: date | None = None
    surgery_date_to: date | None = None
    filters: list[FilterCondition] = Field(default_factory=list, max_length=32)
    sort_field: str = "col_016"
    sort_direction: Literal["asc", "desc"] = "desc"
    page: int = Field(1, ge=1, le=100_000)
    page_size: Literal[20, 50, 100] = 20


def decimal_value(value: str) -> Decimal:
    result = Decimal(value)
    if not result.is_finite():
        raise InvalidOperation
    return result


def compare_decimals(left: str, right: str) -> int:
    a, b = decimal_value(left), decimal_value(right)
    return (a > b) - (a < b)


def predicate(condition: FilterCondition, registry: FieldRegistry) -> tuple[str, list[str]]:
    field = registry.get(condition.field_code)
    op, value = condition.operator, condition.value
    if field is None or not field.filterable or field.sensitive:
        raise HTTPException(422, "筛选字段无效")
    col = f'"{field.field_code}"'
    if op == "is_empty":
        return f"({col} IS NULL OR {col} = '')", []

    numeric = field.kind in NUMBER_KINDS
    dated = field.kind == FieldKind.DATE
    try:
        if numeric or dated:
            values = value if isinstance(value, list) else [value]
            if any(v is None for v in values):
                raise ValueError
            args = [str(item) for item in values]
            parsed = [decimal_value(v) if numeric else date.fromisoformat(v) for v in args]
            if dated:
                args = [item.isoformat() for item in parsed]
            if numeric:
                col += " COLLATE EXACT_DECIMAL"
            if op in COMPARISONS and len(args) == 1:
                return f"{col} {COMPARISONS[op]} ?", args
            if op == "between" and len(args) == 2 and parsed[0] <= parsed[1]:
                return f"{col} BETWEEN ? AND ?", args
        elif op == "in" and field.kind == FieldKind.ENUM and isinstance(value, list):
            if 1 <= len(value) <= 20:
                marks = ", ".join("?" for _ in value)
                return f"{col} IN ({marks})", [str(item) for item in value]
        elif isinstance(value, (str, int)):
            if op == "eq":
                return f"{col} = ?", [str(value)]
            if field.kind == FieldKind.TEXT and op in {"contains", "starts_with"}:
                compare = "> 0" if op == "contains" else "= 1"
                return f"instr(lower({col}), lower(?)) {compare}", [str(value)]
    except (ValueError, InvalidOperation):
        pass
    raise HTTPException(422, "筛选值或运算符无效")


def build_search_query(request: SearchRequest, registry: FieldRegistry):
    clauses, parameters = [], []
    keyword = request.keyword.strip()
    if keyword:
        columns = [f"col_{index:03d}" for index in sorted(SEARCHABLE_COLUMNS)]
        keyword_clauses = [f"instr(lower({c}), lower(?)) > 0" for c in columns]
        parameters.extend([keyword] * len(columns))
        codes = [
            code for code, label in enum_options(registry["col_005"]).items()
            if keyword.casefold() in label.casefold()
        ]
        if codes:
            keyword_clauses.append("col_005 IN (" + ", ".join("?" for _ in codes) + ")")
            parameters.extend(codes)
        clauses.append("(" + " OR ".join(keyword_clauses) + ")")
    start, end = request.surgery_date_from, request.surgery_date_to
    if start and end and start > end:
        raise HTTPException(422, "手术日期开始不能晚于结束")
    for bound, operator in [(start, ">="), (end, "<=")]:
        if bound:
            clauses.append(f"col_017 {operator} ?")
            parameters.append(bound.isoformat())
    for condition in request.filters:
        sql, args = predicate(condition, registry)
        clauses.append(sql)
        parameters.extend(args)
    field = registry.get(request.sort_field)
    if field is None or field.sensitive:
        raise HTTPException(422, "排序字段无效")
    order = f'"{field.field_code}"'
    if field.kind in NUMBER_KINDS:
        order += " COLLATE EXACT_DECIMAL"
    order += f" {request.sort_direction.upper()}, id DESC"
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    return where, parameters, order


def mask_list_value(value: str | None, code: str) -> str | None:
    if not value:
        return value
    if code == "col_002":
        return value[0] + "*"
    if code == "col_013":
        return value[:4] + "****" + value[-2:] if len(value) > 6 else "*" * len(value)
    return value
