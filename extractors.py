"""File-specific extraction. No cleaning, deduplication or truncation."""
import json
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pymupdf
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

SUPPORTED = {'.pdf', '.xlsx', '.txt'}
MAX_EXCEL_CELLS = 250_000  # Fail explicitly rather than silently truncate.


def quoted(value):
    """Readable, escaped value; preserves embedded tabs/newlines and nulls."""
    if isinstance(value, (date, datetime, time)):
        value = value.isoformat()
    elif isinstance(value, timedelta):
        value = str(value)
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def extract_txt(path):
    data = path.read_bytes()
    data.decode('utf-8')  # Strict check; no replacement or ignored characters.
    warnings = ['Empty TXT file'] if not data else []
    return data, {'bytes': len(data)}, warnings


def extract_pdf(path):
    parts, warnings = [], []
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ValueError('Password-protected PDF; authorized access required')
        pages = len(doc)
        for index, page in enumerate(doc, start=1):
            text = page.get_text('text', sort=True)
            parts.append(f'--- PAGE {index} ---\n' + text + '\n')
            if not text.strip():
                warnings.append(f'Page {index}: no extractable text; blank or OCR required')
            if page.get_image_info():
                warnings.append(f'Page {index}: image content present; manual/OCR review needed')
            if '\ufffd' in text:
                warnings.append(f'Page {index}: replacement character detected; check encoding')
    return ''.join(parts).encode('utf-8'), {'pages': pages}, warnings


def extract_xlsx(path):
    # One workbook preserves formulas, the second exposes cached results.
    workbook = load_workbook(path, data_only=False)
    cached = None
    parts, warnings = [], []
    total_cells = 0
    try:
        cached = load_workbook(path, data_only=True)
        sheets = workbook.worksheets
        if len(workbook.sheetnames) != len(sheets):
            warnings.append('Non-worksheet sheets present; visual content not represented')
        for sheet in sheets:
            rows, cols = sheet.max_row, sheet.max_column
            if total_cells + rows * cols > MAX_EXCEL_CELLS:
                raise ValueError('Excel used range exceeds prototype cell limit; use a streaming approach')
            parts.append(f'--- SHEET {quoted(sheet.title)} ---\n')
            parts.append(f'STATE: {sheet.sheet_state}\nRANGE: A1:{get_column_letter(cols)}{rows}\n')
            parts.append('MERGED: ' + quoted(sorted(str(r) for r in sheet.merged_cells.ranges)) + '\n')
            for row in sheet.iter_rows(min_row=1, max_row=rows, min_col=1, max_col=cols):
                for cell in row:
                    coord = cell.coordinate
                    # MergedCell also supplies row/column; preserve empty locations.
                    value = cell.value
                    line = f'{coord} | {type(value).__name__} | {quoted(value)}'
                    if value is not None:
                        line += f' | format={quoted(cell.number_format)}'
                    if cell.data_type == 'f':
                        result = cached[sheet.title][coord].value
                        line += f' | cached={quoted(result)}'
                        if result is None:
                            warnings.append(f'{sheet.title}!{coord}: formula has no cached result')
                    if getattr(cell, 'comment', None):
                        line += f' | comment={quoted(cell.comment.text)}'
                    hyperlink = getattr(cell, 'hyperlink', None)
                    if hyperlink:
                        line += f' | hyperlink={quoted(hyperlink.target or hyperlink.location)}'
                    parts.append(line + '\n')
                    total_cells += 1
            parts.append('\n')
        return ''.join(parts).encode('utf-8'), {
            'sheets': [s.title for s in sheets], 'cells_in_used_ranges': total_cells
        }, warnings
    finally:
        workbook.close()
        if cached is not None:
            cached.close()


# def extract(path: Path):
#     handlers = {'.pdf': extract_pdf, '.xlsx': extract_xlsx, '.txt': extract_txt}
#     return handlers[path.suffix.lower()](path)


def extract(path: Path):
    handlers = {
        '.pdf': extract_pdf,
        '.xlsx': extract_xlsx,
        '.txt': extract_txt
    }

    extension = path.suffix.lower()

    if extension not in handlers:
        raise ValueError(f"Unsupported file format: {extension}")

    return handlers[extension](path)
