from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import io
import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import fitz
from docx import Document as DocxDocument

from app.documents.constants import JOB_STATUS_WAITING_REVIEW
from app.documents.indexing import StageExecutionError

PARSER_VERSION = "v1"

MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")
CN_CHAPTER_RE = re.compile(r"^第[一二三四五六七八九十百零〇两]+[章节篇]\s*(.+)?$")
CN_ARTICLE_RE = re.compile(r"^第[一二三四五六七八九十百零〇两]+条\s*(.+)?$")
NUMBER_HEADING_RE = re.compile(r"^(\d+(?:\.\d+){0,4})[\s、.:-]+(.+)$")
BRACKET_HEADING_RE = re.compile(r"^[（(]([一二三四五六七八九十0-9]+)[）)]\s*(.+)$")
CN_CHAPTER_RE = re.compile(r"^\u7b2c[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e\u96f6\u3007\u4e24]+[\u7ae0\u8282\u7bc7]\s*(.+)?$")
CN_ARTICLE_RE = re.compile(r"^\u7b2c[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e\u96f6\u3007\u4e24]+\u6761\s*(.+)?$")
NUMBER_HEADING_RE = re.compile(r"^(\d+(?:\.\d+){0,4})[\s\u3001.:-]+(.+)$")
BRACKET_HEADING_RE = re.compile(r"^[\uff08(]([\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u53410-9]+)[\uff09)]\s*(.+)$")


@dataclass(slots=True)
class ParsedBlock:
    text: str
    page_no: int
    source_index: int


@dataclass(slots=True)
class ParsedDocument:
    parser_name: str
    parse_mode: str
    page_count: int
    blocks: list[ParsedBlock]


@dataclass(slots=True)
class ParsedSection:
    section_key: str
    level: int
    title: str
    section_path: str
    page_start: int
    page_end: int
    char_count: int
    token_count: int
    section_hash: str
    body_text: str
    source_locator_json: str


def _hash_text(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def estimate_token_count(text: str) -> int:
    if not text.strip():
        return 0
    word_like = re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9_]+", text)
    return len(word_like)


def normalize_text(text: str) -> str:
    value = text.replace("\x00", "")
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    lines = []
    previous_blank = False
    for raw_line in value.splitlines():
        line = re.sub(r"[ \t]+", " ", raw_line).strip()
        if not line:
            if previous_blank:
                continue
            previous_blank = True
            continue
        previous_blank = False
        lines.append(line)
    return "\n".join(lines).strip()


def _blocks_from_lines(lines: list[tuple[str, int]]) -> list[ParsedBlock]:
    blocks: list[ParsedBlock] = []
    for index, (text, page_no) in enumerate(lines):
        normalized = normalize_text(text)
        if not normalized:
            continue
        blocks.append(ParsedBlock(text=normalized, page_no=page_no, source_index=index))
    return blocks


def parse_document(path: Path, *, extension: str) -> ParsedDocument:
    extension = extension.lower()
    if extension == ".pdf":
        return _parse_pdf(path)
    if extension == ".docx":
        return _parse_docx(path)
    if extension in {".txt", ".md"}:
        return _parse_text(path)
    if extension == ".csv":
        return _parse_csv(path)
    if extension == ".xlsx":
        return _parse_xlsx(path)
    if extension == ".doc":
        raise StageExecutionError(
            "LEGACY_WORD_NOT_SUPPORTED",
            "Legacy .doc parsing is not implemented yet; convert to .docx before indexing.",
            retriable=False,
            next_status=JOB_STATUS_WAITING_REVIEW,
        )
    raise StageExecutionError("UNSUPPORTED_PARSE_FORMAT", f"Unsupported parse format: {extension}", retriable=False)


def _parse_pdf(path: Path) -> ParsedDocument:
    document = fitz.open(path)
    try:
        lines: list[tuple[str, int]] = []
        for page_index, page in enumerate(document, start=1):
            text = page.get_text("text")
            for line in text.splitlines():
                lines.append((line, page_index))
        blocks = _blocks_from_lines(lines)
        return ParsedDocument(
            parser_name="pymupdf-text",
            parse_mode="DIRECT_TEXT" if blocks else "OCR",
            page_count=document.page_count,
            blocks=blocks,
        )
    finally:
        document.close()


def _parse_docx(path: Path) -> ParsedDocument:
    document = DocxDocument(path)
    lines = [(paragraph.text, 0) for paragraph in document.paragraphs]
    blocks = _blocks_from_lines(lines)
    if not blocks:
        raise StageExecutionError("EMPTY_DOCUMENT", "Word document has no readable text content.", retriable=False)
    return ParsedDocument(
        parser_name="python-docx",
        parse_mode="DIRECT_TEXT",
        page_count=0,
        blocks=blocks,
    )


def _parse_text(path: Path) -> ParsedDocument:
    content = path.read_text(encoding="utf-8")
    lines = [(line, 0) for line in content.splitlines()]
    blocks = _blocks_from_lines(lines)
    if not blocks:
        raise StageExecutionError("EMPTY_DOCUMENT", "Text document has no readable content.", retriable=False)
    return ParsedDocument(
        parser_name="plain-text",
        parse_mode="DIRECT_TEXT",
        page_count=0,
        blocks=blocks,
    )


def _parse_csv(path: Path) -> ParsedDocument:
    content = path.read_text(encoding="utf-8")
    lines = []
    for row_index, raw_line in enumerate(content.splitlines(), start=1):
        line = normalize_text(raw_line.replace(",", " | "))
        if line:
            lines.append((line, 0))
    blocks = _blocks_from_lines(lines)
    if not blocks:
        raise StageExecutionError("EMPTY_DOCUMENT", "CSV document has no readable content.", retriable=False)
    return ParsedDocument(
        parser_name="csv-text",
        parse_mode="DIRECT_TEXT",
        page_count=0,
        blocks=blocks,
    )


def _parse_xlsx(path: Path) -> ParsedDocument:
    rows = _read_xlsx_rows(path)
    lines = []
    for row in rows:
        line = normalize_text(" | ".join(cell for cell in row if cell.strip()))
        if line:
            lines.append((line, 0))
    blocks = _blocks_from_lines(lines)
    if not blocks:
        raise StageExecutionError("EMPTY_DOCUMENT", "XLSX document has no readable content.", retriable=False)
    return ParsedDocument(
        parser_name="xlsx-text",
        parse_mode="DIRECT_TEXT",
        page_count=0,
        blocks=blocks,
    )


def _read_xlsx_rows(path: Path) -> list[list[str]]:
    ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            for item in root.findall("main:si", ns):
                shared_strings.append("".join(node.text or "" for node in item.findall(".//main:t", ns)))
        sheet_names = sorted(name for name in names if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"))
        if not sheet_names:
            return []
        root = ET.fromstring(archive.read(sheet_names[0]))
        rows: list[list[str]] = []
        for row in root.findall(".//main:sheetData/main:row", ns):
            cells: list[str] = []
            for cell in row.findall("main:c", ns):
                value_node = cell.find("main:v", ns)
                inline_node = cell.find("main:is/main:t", ns)
                value = value_node.text if value_node is not None else inline_node.text if inline_node is not None else ""
                if cell.attrib.get("t") == "s" and value.isdigit():
                    index = int(value)
                    value = shared_strings[index] if index < len(shared_strings) else ""
                cells.append(normalize_text(value or ""))
            if any(cells):
                rows.append(cells)
        return rows


def _classify_heading(text: str) -> tuple[int, str] | None:
    match = MD_HEADING_RE.match(text)
    if match:
        return len(match.group(1)), match.group(2).strip()

    if CN_CHAPTER_RE.match(text):
        return 1, text.strip()
    if CN_ARTICLE_RE.match(text):
        return 2, text.strip()

    match = NUMBER_HEADING_RE.match(text)
    if match:
        level = match.group(1).count(".") + 1
        return min(level, 6), text.strip()

    match = BRACKET_HEADING_RE.match(text)
    if match:
        return 3, text.strip()

    return None


def extract_sections(parsed: ParsedDocument) -> list[ParsedSection]:
    sections: list[dict[str, object]] = []
    hierarchy: list[str] = []

    def start_section(title: str, level: int, block: ParsedBlock) -> dict[str, object]:
        while len(hierarchy) >= level:
            hierarchy.pop()
        hierarchy.append(title)
        return {
            "title": title,
            "level": level,
            "page_start": block.page_no,
            "page_end": block.page_no,
            "blocks": [block],
            "path": "/".join(hierarchy),
        }

    current: dict[str, object] | None = None
    for block in parsed.blocks:
        heading = _classify_heading(block.text)
        if heading is not None:
            title_level, title = heading
            if current is not None:
                sections.append(current)
            current = start_section(title, title_level, block)
            continue

        if current is None:
            current = start_section("全文", 1, block)
        else:
            current["blocks"].append(block)
            current["page_end"] = block.page_no

    if current is not None:
        sections.append(current)

    result: list[ParsedSection] = []
    for index, item in enumerate(sections, start=1):
        section_blocks: list[ParsedBlock] = item["blocks"]  # type: ignore[assignment]
        body_text = "\n".join(block.text for block in section_blocks).strip()
        result.append(
            ParsedSection(
                section_key=f"s{index:04d}",
                level=int(item["level"]),
                title=str(item["title"]),
                section_path=str(item["path"]),
                page_start=int(item["page_start"]),
                page_end=int(item["page_end"]),
                char_count=len(body_text),
                token_count=estimate_token_count(body_text),
                section_hash=_hash_text(body_text),
                body_text=body_text,
                source_locator_json=(
                    '{"source_indexes": [%s], "page_start": %s, "page_end": %s}'
                    % (
                        ", ".join(str(block.source_index) for block in section_blocks),
                        int(item["page_start"]),
                        int(item["page_end"]),
                    )
                ),
            )
        )
    return result


def create_pdf_bytes(lines: list[str]) -> bytes:
    document = fitz.open()
    try:
        page = document.new_page()
        y = 72
        for line in lines:
            page.insert_text((72, y), line, fontsize=12)
            y += 20
        return document.tobytes()
    finally:
        document.close()


def create_docx_bytes(lines: list[str]) -> bytes:
    document = DocxDocument()
    for line in lines:
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def parsed_document_from_ocr_payload(payload: dict[str, object]) -> ParsedDocument:
    pages = payload.get("pages", [])
    blocks: list[ParsedBlock] = []
    source_index = 0
    for page in pages if isinstance(pages, list) else []:
        page_no = int(page.get("page_no", 0)) if isinstance(page, dict) else 0
        line_items = page.get("lines", []) if isinstance(page, dict) else []
        for line in line_items if isinstance(line_items, list) else []:
            if not isinstance(line, dict):
                continue
            text = normalize_text(str(line.get("text", "")))
            if not text:
                continue
            blocks.append(ParsedBlock(text=text, page_no=page_no, source_index=source_index))
            source_index += 1
    return ParsedDocument(
        parser_name="paddleocr-pipeline",
        parse_mode="OCR",
        page_count=len(pages) if isinstance(pages, list) else 0,
        blocks=blocks,
    )
