from collections.abc import Callable
from pathlib import Path
from xml.etree.ElementTree import ParseError, iterparse
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.styles.numbers import BUILTIN_FORMATS
from openpyxl.utils.cell import coordinate_from_string
from openpyxl.utils.exceptions import InvalidFileException

from clinical_data_app.fields.columns import EXCLUDED_CONTACT_FIELDS
from clinical_data_app.fields.models import FieldKind
from clinical_data_app.fields.registry import FieldRegistry

from .models import Issue, OriginalCell, ParsedRow, ParsedWorkbook
from .validator import MISSING, ValueValidationError, normalize_cell

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
MAX_ROWS = 10_000
MAX_EXPANDED = 1024**3
MAX_METADATA = 48 * 1024**2
DATE_ORDER = (("col_015", "col_016"), ("col_016", "col_017"),
              ("col_016", "col_018"), ("col_017", "col_018"))


def cell_data(node, sheet) -> OriginalCell:
    kind = node.get("t", "n")
    raw = node.findtext(NS + "v")
    style_id = int(node.get("s", "0"))
    num_id = sheet.parent._cell_styles[style_id].numFmtId
    fmt = (sheet.parent._number_formats[num_id - 164] if num_id >= 164
           else BUILTIN_FORMATS.get(num_id, f"未知格式 {num_id}"))
    if kind == "s" and raw is not None:
        raw = sheet._shared_strings[int(raw)]
    if kind == "inlineStr":
        inline = node.find(NS + "is")
        if inline is not None:
            raw = "".join(
                item.text or "" for child in inline
                for item in ([child] if child.tag == NS + "t" else child.findall(NS + "t"))
            )
    formula = node.find(NS + "f")
    return OriginalCell(raw, kind, fmt, None if formula is None else formula.text or "")


def iter_sheet(archive, sheet, excluded_columns):
    with archive.open(sheet._worksheet_path) as source:
        events = iterparse(source, events=("start", "end"))
        parents = []
        previous = 0
        for event, node in events:
            if event == "start":
                parents.append(node)
                continue
            if node.tag == NS + "row" and len(parents) >= 2 and parents[-2].tag == NS + "sheetData":
                number = int(node.get("r", previous + 1))
                if number <= previous or number > 1_048_576:
                    raise ValueError("invalid row number")
                previous = number
                cells = {}
                for cell in node.findall(NS + "c"):
                    col, reference = coordinate_from_string(cell.attrib["r"])
                    if col in excluded_columns:
                        continue
                    if reference != number or col in cells:
                        raise ValueError("invalid cell address")
                    cells[col] = cell_data(cell, sheet)
                parents[-2].remove(node)
                yield number, cells
            parents.pop()


def make_issue(row, field, raw, reason, severity="error"):
    return Issue(row, field.excel_column, field.original_header, field.display_name,
                 field.group_name, raw, severity, reason)


def general_issue(reason: str, row: int = 0, severity: str = "error") -> Issue:
    return Issue(row, "", "", "", "", None, severity, reason)


def normalized_header(value: str | None) -> str:
    return "".join((value or "").split())


def date_conflicts(values):
    for earlier, later in DATE_ORDER:
        if values.get(earlier) and values.get(later) and values[earlier] > values[later]:
            yield earlier, later


def validate_headers(cells, registry, emit):
    valid = True
    for definition in registry.values():
        if definition.field_code in EXCLUDED_CONTACT_FIELDS:
            continue
        cell = cells.get(definition.excel_column)
        actual = cell.raw if cell else None
        if actual == definition.original_header and cell.formula is None:
            continue
        warning = (
            cell is not None and cell.formula is None
            and normalized_header(actual) == normalized_header(definition.original_header)
        )
        emit(make_issue(1, definition, actual, "表头空白不同" if warning else "表头或列顺序不匹配",
                        "warning" if warning else "error"))
        valid = valid and warning
    return valid


def read_and_validate(
    path: Path,
    registry: FieldRegistry,
    *,
    on_row: Callable[[ParsedRow], None] | None = None,
    on_issue: Callable[[Issue], None] | None = None,
) -> ParsedWorkbook:
    result = ParsedWorkbook()
    emit = on_issue if on_issue is not None else result.issues.append
    write_row = on_row if on_row is not None else result.rows.append
    columns = {item.excel_column: item for item in registry.values()}
    excluded_columns = {col for col, field in columns.items() if field.field_code in EXCLUDED_CONTACT_FIELDS}
    try:
        with ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > 1000 or sum(info.file_size for info in infos) > MAX_EXPANDED:
                emit(general_issue("工作簿展开体积超出读取上限"))
                return result
            if any(
                info.file_size > MAX_METADATA
                for info in infos if not info.filename.startswith("xl/worksheets/")
            ):
                emit(general_issue("工作簿元数据超出读取上限"))
                return result
            workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
            try:
                if "Sheet1" not in workbook.sheetnames:
                    emit(general_issue("缺少工作表 Sheet1"))
                    return result
                if len(workbook.sheetnames) > 1:
                    emit(general_issue("只读取 Sheet1，其他工作表已忽略", severity="warning"))
                _parse_sheet(
                    iter_sheet(archive, workbook["Sheet1"], excluded_columns), columns, registry, workbook.epoch,
                    result, emit, write_row,
                )
            finally:
                workbook.close()
    except (BadZipFile, ParseError, InvalidFileException, KeyError, IndexError, ValueError, OSError):
        emit(general_issue("无法读取有效的 XLSX 工作簿"))
    return result


def _parse_sheet(rows, columns, registry, epoch, result, emit, write_row):
    first = next(rows, None)
    if first is None or first[0] != 1:
        emit(general_issue("缺少首行表头", 1))
        return
    if any(cell.raw is not None or cell.formula is not None
           for col, cell in first[1].items() if col not in columns):
        emit(general_issue(f"表头超过模板的 {len(columns)} 列", 1))
        return
    if not validate_headers(first[1], registry, emit):
        return
    seen: dict[str, int] = {}
    repeated = set()
    for number, cells in rows:
        if not any(cell.raw is not None or cell.formula is not None for cell in cells.values()):
            continue
        result.total += 1
        if result.total > MAX_ROWS:
            emit(general_issue("单次导入最多 10,000 行数据", number))
            break
        values, formats, originals = {}, {}, {}
        aliases = []
        for col, cell in cells.items():
            definition = columns.get(col)
            if definition is None:
                if cell.raw is not None or cell.formula is not None:
                    emit(general_issue("数据超出模板列范围", number))
                continue
            code = definition.field_code
            if definition.alias_of is not None:
                aliases.append((definition, cell))
                continue
            originals[code] = cell
            try:
                value = normalize_cell(definition, cell, epoch)
            except ValueValidationError as error:
                emit(make_issue(number, definition, cell.raw, str(error)))
                continue
            if value is not MISSING:
                values[code] = value
                if definition.kind != FieldKind.TEXT and cell.number_format != "General":
                    formats[code] = cell.number_format
                if definition.kind.value == "enum" and value != cell.raw:
                    emit(make_issue(number, definition, cell.raw, "手术种类已转换为模板编码", "warning"))
        for definition, cell in aliases:
            primary = registry[definition.alias_of]
            try:
                value = normalize_cell(primary, cell, epoch)
            except ValueValidationError as error:
                emit(make_issue(number, definition, None, str(error)))
                continue
            if value is not MISSING and primary.field_code in values and value != values[primary.field_code]:
                emit(make_issue(number, definition, None, f"与 {primary.excel_column} 列的主字段值不一致"))
        hospital = values.get("col_013")
        key_field = registry["col_013"]
        if hospital is None:
            emit(make_issue(number, key_field, None, "住院号不能为空"))
            continue
        if hospital in seen:
            if hospital not in repeated:
                emit(make_issue(seen[hospital], key_field, hospital, "文件内住院号重复"))
                repeated.add(hospital)
            emit(make_issue(number, key_field, hospital, "文件内住院号重复"))
            continue
        seen[hospital] = number
        for earlier, later in date_conflicts(values):
            emit(make_issue(number, registry[later], originals[later].raw,
                            f"日期不得早于{registry[earlier].display_name}"))
        write_row(ParsedRow(number, values, formats, originals))
    if result.total == 0:
        emit(general_issue("工作簿没有可导入的数据行"))
