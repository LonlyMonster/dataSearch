import argparse
import json
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from xml.etree.ElementTree import tostring

from clinical_data_app.fields.build_registry import build_from_sheet
from openpyxl import load_workbook


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def build_resources(template: Path, fields: Path, manifest: Path) -> None:
    workbook = load_workbook(template)
    try:
        if workbook.sheetnames != ["Sheet1"]:
            raise ValueError("模板只能包含 Sheet1")
        sheet = workbook["Sheet1"]
        definitions = build_from_sheet(sheet)
        style_attributes = ("font", "fill", "border", "alignment")
        header_cells = [
            {
                "column": cell.column_letter,
                "value": cell.value,
                "number_format": cell.number_format,
                "wrap_text": cell.alignment.wrap_text,
                **{
                    name: tostring(getattr(cell, name).to_tree(), encoding="unicode")
                    for name in style_attributes
                },
            }
            for cell in sheet[1]
        ]
        template_manifest = {
            "sheet_name": sheet.title,
            "template_sha256": sha256(template.read_bytes()).hexdigest(),
            "column_widths": {key: dim.width for key, dim in sheet.column_dimensions.items()},
            "column_dimensions": {
                key: dict(dim) for key, dim in sheet.column_dimensions.items()
            },
            "header_row_height": sheet.row_dimensions[1].height,
            "freeze_panes": sheet.freeze_panes,
            "autofilter_ref": sheet.auto_filter.ref,
            "header_cells": header_cells,
        }
        write_json(fields, [asdict(field) for field in definitions])
        write_json(manifest, template_manifest)
    finally:
        workbook.close()
    print(f"{len(definitions)} fields written")
    print("template manifest written")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate resources from the approved template")
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--fields", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    build_resources(args.template, args.fields, args.manifest)


if __name__ == "__main__":
    main()
