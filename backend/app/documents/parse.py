"""Turn an uploaded file into citable segments.

PDF   -> one segment per text line, ref "p2:l14", with a page-relative box
Excel -> one segment per non-empty cell, ref "Schedule!F7"
Agents only ever see these segments and must cite their refs, which is what makes
every extracted value traceable and checkable.
"""
import io
import os
import shutil

import pdfplumber
import pypdfium2
import pytesseract
from openpyxl import load_workbook

from ..config import get_settings

MIN_TEXT_CHARS = 25  # below this a page is treated as scanned
OCR_DPI = 250
MAX_PAGES = 150
MAX_CELLS = 40_000


class UnsupportedFile(ValueError):
    pass


def sniff_kind(content: bytes) -> str:
    if content[:1024].lstrip().startswith(b"%PDF"):
        return "pdf"
    if content[:4] == b"PK\x03\x04":
        return "xlsx"
    raise UnsupportedFile("Only PDF and Excel (.xlsx) files are supported")


def parse(kind: str, content: bytes) -> dict:
    """Returns {segments, notes, pages, status, grid?}. Never raises for a damaged file."""
    try:
        return _parse_pdf(content) if kind == "pdf" else _parse_xlsx(content)
    except Exception as exc:  # damaged or encrypted files must stay visible, not crash intake
        return {"segments": [], "pages": 0, "status": "failed",
                "notes": [f"File could not be read: {type(exc).__name__}: {exc}"]}


# One thread: on a small server, Tesseract's four spend most of the time waiting for each other.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")


def _tesseract() -> bool:
    cmd = get_settings().tesseract_cmd
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
    return bool(cmd or shutil.which("tesseract"))


def _ocr_lines(content: bytes, index: int) -> list[dict]:
    pdf = pypdfium2.PdfDocument(content)
    image = pdf[index].render(scale=OCR_DPI / 72).to_pil()
    pdf.close()
    data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
    lines: dict[tuple, list[int]] = {}
    for i, word in enumerate(data["text"]):
        if word.strip():
            lines.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(i)
    out = []
    for idx in lines.values():
        x0, y0 = min(data["left"][i] for i in idx), min(data["top"][i] for i in idx)
        x1 = max(data["left"][i] + data["width"][i] for i in idx)
        y1 = max(data["top"][i] + data["height"][i] for i in idx)
        out.append({"text": " ".join(data["text"][i] for i in idx),
                    "bbox": [x0 / image.width, y0 / image.height, x1 / image.width, y1 / image.height]})
    return out


def _parse_pdf(content: bytes) -> dict:
    segments, notes, status = [], [], "parsed"
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        total = len(pdf.pages)
        if total > MAX_PAGES:
            notes.append(f"Only the first {MAX_PAGES} of {total} pages were read")
            status = "partial"
        for n, page in enumerate(pdf.pages[:MAX_PAGES], 1):
            w, h = page.width, page.height
            lines = [{"text": ln["text"], "bbox": [ln["x0"] / w, ln["top"] / h, ln["x1"] / w, ln["bottom"] / h]}
                     for ln in page.extract_text_lines(return_chars=False)]
            if sum(len(ln["text"]) for ln in lines) < MIN_TEXT_CHARS:
                if _tesseract():
                    lines = _ocr_lines(content, n - 1)
                    notes.append(f"Page {n} is a scan and was read with OCR")
                else:
                    notes.append(f"Page {n} is a scan and OCR is not available on this server")
                    status = "partial"
            for i, ln in enumerate(lines, 1):
                segments.append({"ref": f"p{n}:l{i}", "page": n, "text": ln["text"],
                                 "bbox": [round(v, 4) for v in ln["bbox"]]})
    if not segments:
        status = "failed"
        notes.append("No readable text was found")
    return {"segments": segments, "notes": notes, "pages": total, "status": status}


def _display(value) -> str:
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _parse_xlsx(content: bytes) -> dict:
    values = load_workbook(io.BytesIO(content), data_only=True)
    formulas = load_workbook(io.BytesIO(content))
    segments, notes, grid, status = [], [], [], "parsed"
    for ws in values.worksheets:
        rows, hidden = [], ws.sheet_state != "visible"
        if hidden:
            notes.append(f'Sheet "{ws.title}" is hidden in the original workbook')
        for row in ws.iter_rows():
            cells = []
            for c in row:
                raw = formulas[ws.title][c.coordinate].value
                formula = raw if isinstance(raw, str) and raw.startswith("=") else None
                if formula and c.value is None:
                    notes.append(f"{ws.title}!{c.coordinate} holds a formula with no saved result; not used")
                    status = "partial"
                text = "" if c.value is None else _display(c.value)
                cells.append({"c": c.coordinate, "v": text, "f": formula})
                if text:
                    segments.append({"ref": f"{ws.title}!{c.coordinate}", "sheet": ws.title,
                                     "cell": c.coordinate, "row": c.row, "text": text})
            rows.append(cells)
        grid.append({"sheet": ws.title, "hidden": hidden, "rows": rows})
        if len(segments) > MAX_CELLS:
            notes.append(f"Workbook is very large; reading stopped after {MAX_CELLS} cells")
            status = "partial"
            break
    if not segments:
        status = "failed"
        notes.append("The workbook is empty")
    return {"segments": segments, "notes": notes[:30], "pages": len(grid), "status": status, "grid": grid}


def render_page(content: bytes, page: int) -> bytes:
    pdf = pypdfium2.PdfDocument(content)
    try:
        buf = io.BytesIO()
        pdf[page - 1].render(scale=1.8).to_pil().save(buf, "PNG", optimize=True)
        return buf.getvalue()
    finally:
        pdf.close()


def agent_chunks(label: str, parsed: dict, limit: int = 24_000) -> list[str]:
    """Text handed to the extraction agent. Spreadsheet rows stay on one line, and later
    chunks repeat the first rows of the sheet so column headings are never lost."""
    lines: list[tuple[str, str]] = []  # (sheet, line)
    row_key = None
    for s in parsed["segments"]:
        cell = f"[{label}:{s['ref']}] {s['text']}"
        if "cell" in s:
            if (s["sheet"], s["row"]) == row_key:
                lines[-1] = (s["sheet"], lines[-1][1] + " | " + cell)
            else:
                lines.append((s["sheet"], cell))
                row_key = (s["sheet"], s["row"])
        else:
            lines.append(("", cell))
    chunks, current, size = [], [], 0
    for i, (sheet, line) in enumerate(lines):
        if size + len(line) > limit and current:
            chunks.append("\n".join(current))
            current, size = [], 0
            header = [ln for sh, ln in lines[:i] if sheet and sh == sheet][:8]
            if header:
                current = ["(Headings repeated for context only. Do not extract from these rows.)", *header,
                           "(End of repeated headings)"]
        current.append(line)
        size += len(line)
    if current:
        chunks.append("\n".join(current))
    return chunks
