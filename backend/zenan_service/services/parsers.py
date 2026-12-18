"""M1-01 文档解析：txt/md/docx/pdf/xlsx/csv 与导入模板生成（不调用 LLM，按字节确定性解析）。"""
from __future__ import annotations

import csv
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.zenan_service.services.profile_fields import TEMPLATE_COLUMNS

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_S_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"

TEXT_EXTENSIONS = {".txt", ".md"}
# 与 Dify /audio-to-text 支持格式一致（mp3/mp4/mpeg/mpga/m4a/wav/webm）
AUDIO_EXTENSIONS = {".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".wav", ".webm"}
SUPPORTED_EXTENSIONS = {".txt", ".md", ".docx", ".pdf", ".xlsx", ".csv"}
SPREADSHEET_EXTENSIONS = {".xlsx", ".csv"}


class ParseError(Exception):
    """解析失败（调用方映射为 4001）。"""


@dataclass
class Segment:
    index: int
    text: str
    page: int | None = None
    row: int | None = None
    col: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"index": self.index, "text": self.text}
        if self.page is not None:
            out["page"] = self.page
        if self.row is not None:
            out["row"] = self.row
        if self.col is not None:
            out["col"] = self.col
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Segment":
        return cls(
            index=int(data.get("index", 0)),
            text=str(data.get("text", "")),
            page=data.get("page"),
            row=data.get("row"),
            col=data.get("col"),
        )


@dataclass
class ParsedDocument:
    text: str
    segments: list[Segment] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    record: dict[str, Any] | None = None

    def segments_as_dicts(self) -> list[dict[str, Any]]:
        return [seg.to_dict() for seg in self.segments]


@dataclass
class SpreadsheetData:
    headers: list[str]
    rows: list["SpreadsheetRow"]
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class SpreadsheetRow:
    row_number: int
    values: dict[str, str]


def decode_bytes(content: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ParseError("无法识别文本编码（仅支持 UTF-8 / GB18030 / GBK）")


def _segments_from_lines(text: str) -> list[Segment]:
    lines = [ln.strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln]
    if not lines:
        lines = [text.strip()] if text.strip() else []
    return [Segment(index=i, text=ln) for i, ln in enumerate(lines)]


def parse_text(raw: str) -> ParsedDocument:
    if raw is None or not str(raw).strip():
        raise ParseError("文本内容为空")
    text = str(raw)
    return ParsedDocument(text=text, segments=_segments_from_lines(text), meta={"format": "text"})


def _parse_docx(content: bytes) -> ParsedDocument:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            if "word/document.xml" not in zf.namelist():
                raise ParseError("docx 文件缺少 word/document.xml")
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
    except ParseError:
        raise
    except (zipfile.BadZipFile, ET.ParseError, KeyError) as exc:
        raise ParseError(f"docx 解析失败: {exc}") from exc
    paragraphs: list[str] = []
    for para in root.iter(f"{_W_NS}p"):
        text = "".join(t.text or "" for t in para.iter(f"{_W_NS}t")).strip()
        if text:
            paragraphs.append(text)
    if not paragraphs:
        raise ParseError("docx 中未提取到文本")
    text = "\n".join(paragraphs)
    segments = [Segment(index=i, text=p) for i, p in enumerate(paragraphs)]
    return ParsedDocument(text=text, segments=segments, meta={"format": "docx"})


def _parse_pdf(content: bytes) -> ParsedDocument:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            try:
                if reader.decrypt("") == 0:
                    raise ParseError("PDF 已加密，无法解析")
            except ParseError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ParseError("PDF 已加密，无法解析") from exc
        page_texts: list[tuple[int, str]] = []
        for page_no, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                page_texts.append((page_no, text))
    except ParseError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ParseError(f"PDF 解析失败: {exc}") from exc
    if not page_texts:
        raise ParseError("PDF 未提取到文本（可能是扫描件；当前不支持 OCR，请提供文字版）")
    text = "\n\n".join(t for _, t in page_texts)
    segments = [Segment(index=i, text=t, page=page_no) for i, (page_no, t) in enumerate(page_texts)]
    return ParsedDocument(text=text, segments=segments, meta={"format": "pdf", "page_count": len(reader.pages)})


def _col_letters_to_index(letters: str) -> int:
    value = 0
    for ch in letters.upper():
        value = value * 26 + (ord(ch) - ord("A") + 1)
    return value - 1


def _parse_xlsx(content: bytes) -> SpreadsheetData:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            names = zf.namelist()
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sroot.iter(f"{_S_NS}si"):
                    shared.append("".join(t.text or "" for t in si.iter(f"{_S_NS}t")))
            sheet_files = sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
            if not sheet_files:
                raise ParseError("xlsx 中没有工作表")
            root = ET.fromstring(zf.read(sheet_files[0]))
    except ParseError:
        raise
    except (zipfile.BadZipFile, ET.ParseError, KeyError) as exc:
        raise ParseError(f"xlsx 解析失败: {exc}") from exc

    raw_rows: list[tuple[int, list[str]]] = []
    for row_el in root.iter(f"{_S_NS}row"):
        row_no = int(row_el.get("r") or (len(raw_rows) + 1))
        cells: dict[int, str] = {}
        for c_el in row_el.iter(f"{_S_NS}c"):
            ref = c_el.get("r") or ""
            m = re.match(r"([A-Za-z]+)", ref)
            col_idx = _col_letters_to_index(m.group(1)) if m else (max(cells.keys()) + 1 if cells else 0)
            ctype = c_el.get("t") or ""
            if ctype == "inlineStr":
                value = "".join(t.text or "" for t in c_el.iter(f"{_S_NS}t"))
            else:
                v_el = c_el.find(f"{_S_NS}v")
                value = v_el.text if v_el is not None and v_el.text is not None else ""
                if ctype == "s":
                    try:
                        value = shared[int(value)]
                    except (ValueError, IndexError):
                        value = ""
                elif ctype == "b":
                    value = "true" if value == "1" else "false"
            cells[col_idx] = str(value).strip()
        if cells:
            width = max(cells.keys()) + 1
            raw_rows.append((row_no, [cells.get(i, "") for i in range(width)]))

    if not raw_rows:
        raise ParseError("xlsx 没有任何数据")
    header_idx = next((i for i, (_, vals) in enumerate(raw_rows) if any(v for v in vals)), None)
    if header_idx is None:
        raise ParseError("xlsx 没有任何数据")
    header_row = raw_rows[header_idx][1]
    headers = [h.strip() for h in header_row]
    while headers and not headers[-1]:
        headers.pop()
    if not headers or not any(headers):
        raise ParseError("xlsx 缺少表头")
    seen = set()
    for h in headers:
        if not h:
            continue
        if h in seen:
            raise ParseError(f"xlsx 表头存在重复列名: {h}")
        seen.add(h)
    rows: list[SpreadsheetRow] = []
    for row_no, vals in raw_rows[header_idx + 1:]:
        if not any((v or "").strip() for v in vals):
            continue
        values: dict[str, str] = {}
        for i, h in enumerate(headers):
            if not h:
                continue
            values[h] = (vals[i] if i < len(vals) else "").strip()
        rows.append(SpreadsheetRow(row_number=row_no, values=values))
    if not rows:
        raise ParseError("xlsx 只有表头，没有数据行")
    return SpreadsheetData(headers=headers, rows=rows, meta={"format": "xlsx", "sheet": sheet_files[0]})


def _parse_csv(content: bytes) -> SpreadsheetData:
    text = decode_bytes(content)
    reader = csv.reader(io.StringIO(text))
    raw_rows: list[tuple[int, list[str]]] = []
    for idx, row in enumerate(reader, start=1):
        vals = [(c or "").strip() for c in row]
        if any(vals):
            raw_rows.append((idx, vals))
    if not raw_rows:
        raise ParseError("CSV 没有任何数据")
    header_idx = next((i for i, (_, vals) in enumerate(raw_rows) if any(vals)), None)
    if header_idx is None:
        raise ParseError("CSV 没有任何数据")
    headers = [h.strip() for h in raw_rows[header_idx][1]]
    while headers and not headers[-1]:
        headers.pop()
    if not headers or not any(headers):
        raise ParseError("CSV 缺少表头")
    seen = set()
    for h in headers:
        if not h:
            continue
        if h in seen:
            raise ParseError(f"CSV 表头存在重复列名: {h}")
        seen.add(h)
    rows: list[SpreadsheetRow] = []
    for row_no, vals in raw_rows[header_idx + 1:]:
        values: dict[str, str] = {}
        for i, h in enumerate(headers):
            if not h:
                continue
            values[h] = (vals[i] if i < len(vals) else "").strip()
        rows.append(SpreadsheetRow(row_number=row_no, values=values))
    if not rows:
        raise ParseError("CSV 只有表头，没有数据行")
    return SpreadsheetData(headers=headers, rows=rows, meta={"format": "csv"})


def parse_spreadsheet(content: bytes, filename: str) -> SpreadsheetData:
    ext = Path(filename or "").suffix.lower()
    if ext == ".xlsx":
        return _parse_xlsx(content)
    if ext == ".csv":
        return _parse_csv(content)
    raise ParseError(f"不支持的表格格式: {ext or '无扩展名'}")


def parse_document(content: bytes, filename: str) -> ParsedDocument:
    """解析非表格文档（txt/md/docx/pdf）。"""
    ext = Path(filename or "").suffix.lower()
    if ext in TEXT_EXTENSIONS:
        text = decode_bytes(content)
        doc = parse_text(text)
        doc.meta["format"] = ext.lstrip(".")
        return doc
    if ext == ".docx":
        return _parse_docx(content)
    if ext == ".pdf":
        return _parse_pdf(content)
    raise ParseError(f"不支持的文档格式: {ext or '无扩展名'}")


def row_to_document(row: SpreadsheetRow) -> ParsedDocument:
    """把一行表格数据转成可解析的文档（每个非空单元格一个 segment，便于定位列）。"""
    segments: list[Segment] = []
    lines: list[str] = []
    for col, val in row.values.items():
        if val is None or not str(val).strip():
            continue
        line = f"{col}：{val}"
        segments.append(Segment(index=len(segments), text=line, row=row.row_number, col=col))
        lines.append(line)
    text = "\n".join(lines)
    if not text.strip():
        raise ParseError("行内容为空")
    record = {col: val for col, val in row.values.items() if val is not None and str(val).strip()}
    return ParsedDocument(text=text, segments=segments, meta={"format": "row", "row": row.row_number}, record=record)


def _col_letter(index: int) -> str:
    letters = ""
    n = index + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


def _xml_escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def template_csv_bytes() -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(TEMPLATE_COLUMNS)
    return buf.getvalue().encode("utf-8-sig")


def template_xlsx_bytes() -> bytes:
    """用标准库 zipfile 手写最小可用 xlsx（inlineStr 单元格）。"""
    cells = []
    for c_idx, col_name in enumerate(TEMPLATE_COLUMNS):
        cells.append(
            f'<c r="{_col_letter(c_idx)}1" t="inlineStr">'
            f"<is><t>{_xml_escape(col_name)}</t></is></c>"
        )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData><row r="1">{"".join(cells)}</row></sheetData></worksheet>'
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="客户信息" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()
