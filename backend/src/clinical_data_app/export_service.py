import json
import math
import re
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from os import environ
from pathlib import Path
from tempfile import TemporaryFile
from xml.sax.saxutils import escape, quoteattr
from zipfile import ZIP_DEFLATED, ZipFile
from zoneinfo import ZoneInfo

from openpyxl.utils.datetime import to_excel

from .fields.columns import EXCLUDED_CONTACT_FIELDS
from .fields.models import FieldKind
from .search import NUMBER_KINDS, build_search_query, compare_decimals

SHEET = "xl/worksheets/sheet1.xml"
STYLES = "xl/styles.xml"
XML_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class ExportError(ValueError):
    pass


class NumberStyles:
    """Append formats to the template while preserving existing style IDs."""

    def __init__(self, styles: bytes):
        self.styles = styles
        self.formats: dict[str, int] = {}
        self.xf_count = int(re.search(rb'<cellXfs\s+count="(\d+)"', styles)[1])
        numbers = [int(value) for value in re.findall(rb'<numFmt\s+numFmtId="(\d+)"', styles)]
        self.first_format_id = max([163, *numbers]) + 1

    def index(self, pattern: str) -> int:
        return self.formats.setdefault(pattern, self.xf_count + len(self.formats))

    def render(self) -> bytes:
        if not self.formats:
            return self.styles
        number_tags, style_tags = [], []
        for offset, pattern in enumerate(self.formats):
            number_id = self.first_format_id + offset
            number_tags.append(f'<numFmt numFmtId="{number_id}" formatCode={quoteattr(pattern)}/>')
            style_tags.append(
                f'<xf numFmtId="{number_id}" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
            )
        styles = self.styles
        if b"</numFmts>" in styles:
            styles = re.sub(
                rb'<numFmts count="(\d+)"',
                lambda match: f'<numFmts count="{int(match[1]) + len(number_tags)}"'.encode(),
                styles, count=1,
            ).replace(b"</numFmts>", "".join(number_tags).encode() + b"</numFmts>", 1)
        else:
            formats = f'<numFmts count="{len(number_tags)}">{"".join(number_tags)}</numFmts>'
            styles = styles.replace(b"<fonts ", formats.encode() + b"<fonts ", 1)
        styles = re.sub(rb'<cellXfs count="\d+"',
                        f'<cellXfs count="{self.xf_count + len(style_tags)}"'.encode(), styles, count=1)
        return styles.replace(b"</cellXfs>", "".join(style_tags).encode() + b"</cellXfs>", 1)


def numeric_xml(raw: str, source_format: str):
    number = Decimal(raw)
    if not number.is_finite() or not math.isfinite(float(number)):
        raise ExportError("数值超出 Excel 范围")
    parts = number.as_tuple()
    significant = "".join(str(digit) for digit in parts.digits).rstrip("0")
    if len(significant) > 15 or Decimal(str(float(number))) != number:
        raise ExportError("无法在 Excel 数值单元格无损保留此精度")
    percent = "%" in source_format
    digits = max(0, -parts.exponent - (2 if percent else 0))
    pattern = "#,##0" if "#,##" in source_format else "0"
    currency = next((symbol for symbol in ("¥", "￥", "$", "€", "£") if symbol in source_format), "")
    if currency:
        pattern = f'"{currency}"' + pattern
    if digits:
        pattern += "." + "0" * digits
    if percent:
        pattern += "%"
    if len(pattern) > 255:
        raise ExportError("小数位超出 Excel 格式长度")
    return format(number, "f"), pattern


def write_cell(field, raw: str, source_format: str, row_number: int, styles: NumberStyles) -> str:
    address = f"{field.excel_column}{row_number}"
    try:
        if field.kind == FieldKind.DATE:
            day = date.fromisoformat(raw)
            if day < date(1900, 1, 1):
                raise ExportError("日期超出模板的 Excel 日期范围")
            value = int(to_excel(datetime.combine(day, time.min)))
            style = styles.index("yyyy-mm-dd")
            return f'<c r="{address}" s="{style}"><v>{value}</v></c>'
        if field.kind in NUMBER_KINDS:
            value, pattern = numeric_xml(raw, source_format)
            return f'<c r="{address}" s="{styles.index(pattern)}"><v>{value}</v></c>'
        if XML_CONTROLS.search(raw):
            raise ExportError("文本含无法写入工作簿的字符")
        # Excel interprets literal sequences such as _x000D_ as encoded characters.
        text = re.sub(r"_(?=x[\da-fA-F]{4}_)", "_x005F_", raw)
        text = escape(text).replace("\r", "&#13;")
        return f'<c r="{address}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'
    except (ValueError, InvalidOperation, OverflowError) as exc:
        raise ExportError(f"{address}（{field.display_name}）{str(exc) if isinstance(exc, ExportError) else '数据格式无效'}") from None


def build_export(database, registry, template: Path, manifest: Path, query, directory: Path):
    template_data = template.read_bytes()
    approved = json.loads(manifest.read_text(encoding="utf-8"))
    if sha256(template_data).hexdigest() != approved["template_sha256"]:
        raise ExportError("导出模板与已批准版本不一致")
    where, params, order = build_search_query(query, registry)
    directory.mkdir(parents=True, exist_ok=True)
    target = TemporaryFile(dir=directory)  # noqa: SIM115 - response closes file
    try:
        with closing(database.connect()) as connection:
            connection.create_collation("EXACT_DECIMAL", compare_decimals)
            connection.execute("BEGIN")
            total = connection.execute(f"SELECT count(*) FROM records{where}", params).fetchone()[0]
            if total > 100_000:
                raise ExportError("导出记录超过 100,000 条上限")
            rows = connection.execute(f"SELECT * FROM records{where} ORDER BY {order}", params)
            write_workbook(template, target, rows, tuple(registry.values()), total)
        target.seek(0)
        timezone_name = environ.get("CLINICAL_BUSINESS_TIMEZONE")
        zone = ZoneInfo(timezone_name) if timezone_name else timezone(timedelta(hours=8))
        name = datetime.now(zone).strftime("住院数据_%Y%m%d_%H%M.xlsx")
        return target, name
    except BaseException:
        target.close()
        raise


def write_workbook(template, target, rows, fields, total):
    with ZipFile(template) as source, ZipFile(target, "w", ZIP_DEFLATED, compresslevel=1) as output:
        before, after = source.read(SHEET).split(b"</sheetData>", 1)
        last = total + 1
        bounds = f"A1:{fields[-1].excel_column}{last}"
        before = re.sub(rb'<dimension ref="[^"]+"', f'<dimension ref="{bounds}"'.encode(), before, 1)
        after = re.sub(rb'<autoFilter ref="[^"]+"', f'<autoFilter ref="{bounds}"'.encode(), after, 1)
        export_fields = [(field, field.alias_of or field.field_code) for field in fields
                         if field.field_code not in EXCLUDED_CONTACT_FIELDS]
        styles = NumberStyles(source.read(STYLES))
        with output.open(SHEET, "w", force_zip64=True) as sheet:
            sheet.write(before)
            for index, row in enumerate(rows, 2):
                formats = json.loads(row["cell_formats_json"])
                cells = [
                    write_cell(field, value, formats.get(code, ""), index, styles)
                    for field, code in export_fields if (value := row[code]) is not None
                ]
                sheet.write((f'<row r="{index}">' + "".join(cells) + "</row>").encode())
            sheet.write(b"</sheetData>" + after)
        output.writestr(STYLES, styles.render())
        for name in source.namelist():
            if name not in {SHEET, STYLES}:
                output.writestr(name, source.read(name))
