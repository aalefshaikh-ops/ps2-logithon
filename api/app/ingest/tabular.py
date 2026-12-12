"""xlsx/csv -> text table with exact cell references, so the LLM can cite 'Sheet!B7'."""
import csv
import io

from openpyxl import load_workbook

from ..llm.base import DocInput


def _fmt(v) -> str:
    return "" if v is None else str(v)


def ingest_xlsx(data: bytes) -> DocInput:
    wb = load_workbook(io.BytesIO(data), data_only=True, read_only=False)
    lines = []
    for ws in wb.worksheets:
        lines.append(f"## Sheet: {ws.title}")
        for row in ws.iter_rows():
            cells = [f"{c.coordinate}={_fmt(c.value)}" for c in row if c.value is not None]
            if cells:
                lines.append(" | ".join(cells))
    return DocInput(text="\n".join(lines))


def ingest_csv(data: bytes) -> DocInput:
    rows = csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace")))
    lines = []
    for r, row in enumerate(rows, start=1):
        cells = [f"{_col(c)}{r}={v}" for c, v in enumerate(row) if v.strip()]
        if cells:
            lines.append(" | ".join(cells))
    return DocInput(text="\n".join(lines))


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, rem = divmod(i - 1, 26)
        s = chr(65 + rem) + s
    return s
