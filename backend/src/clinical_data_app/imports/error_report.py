import json
from tempfile import TemporaryFile

from xlsxwriter import Workbook

HEADERS = ("Excel 行号", "Excel 列", "原始表头", "网页字段名", "字段分组",
           "原始值", "错误级别", "错误原因", "修正建议")
KEYS = ("column", "header", "display_name", "group", "raw", "severity", "reason", "suggestion")


def build_error_report(issues, directory):
    target = TemporaryFile(dir=directory)  # noqa: SIM115 - response owns and closes the file
    try:
        with Workbook(target, {"constant_memory": True, "tmpdir": str(directory)}) as workbook:
            sheet = workbook.add_worksheet("校验问题")
            sheet.write_row(0, 0, HEADERS)
            sheet.freeze_panes(1, 0)
            for position, row in enumerate(issues):
                page, index = divmod(position, 1_048_575)
                if page and index == 0:
                    sheet = workbook.add_worksheet(f"校验问题{page + 1}")
                    sheet.write_row(0, 0, HEADERS)
                    sheet.freeze_panes(1, 0)
                index += 1
                data = json.loads(row["issue_json"])
                sheet.write_number(index, 0, data["row"])
                for col, key in enumerate(KEYS, 1):
                    value = data[key]
                    if value is not None:
                        sheet.write_string(index, col, str(value))
        target.seek(0)
    except BaseException:
        target.close()
        raise
    return target
