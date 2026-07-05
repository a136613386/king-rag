from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import fitz

from app.documents.constants import (
    OCR_RISK_BLOCKED,
    OCR_RISK_HIGH,
    OCR_RISK_LOW,
    OCR_RISK_MEDIUM,
)
from app.documents.indexing import StageExecutionError

LOW_CONFIDENCE_THRESHOLD = 0.82
SENSITIVE_PATTERNS = {
    "amount": r"(人民币|元|金额|￥|\b\d+(?:,\d{3})*(?:\.\d{1,2})?\b)",
    "account": r"(账号|账户|卡号|开户|尾号|\b\d{8,20}\b)",
    "date": r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)",
    "contract": r"(合同编号|协议编号|编号[:：]?\s*[A-Za-z0-9\-]{4,})",
}


@dataclass(slots=True)
class OcrLine:
    text: str
    confidence: float


@dataclass(slots=True)
class OcrPage:
    page_no: int
    lines: list[OcrLine]


@dataclass(slots=True)
class OcrResult:
    pages: list[OcrPage]
    avg_confidence: float
    low_conf_line_ratio: float
    blank_page_ratio: float
    sensitive_hit_count: int
    sensitive_low_confidence_hits: int
    risk_level: str
    blocked_reason: str


def _load_paddleocr_engine():
    try:
        from paddleocr import PaddleOCR  # type: ignore
    except Exception as exc:  # pragma: no cover - environment dependent
        raise StageExecutionError(
            "OCR_ENGINE_MISSING",
            f"PaddleOCR is not installed: {exc}",
            retriable=False,
        ) from exc
    return PaddleOCR(use_angle_cls=True, lang="ch", use_gpu=False)


def _parse_ocr_lines(raw_result: object) -> list[OcrLine]:
    lines: list[OcrLine] = []
    if not isinstance(raw_result, list):
        return lines
    page_items = raw_result[0] if raw_result and isinstance(raw_result[0], list) else raw_result
    for item in page_items:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        payload = item[1]
        if not isinstance(payload, (list, tuple)) or len(payload) < 2:
            continue
        text = str(payload[0]).strip()
        try:
            confidence = float(payload[1])
        except Exception:
            confidence = 0.0
        if text:
            lines.append(OcrLine(text=text, confidence=confidence))
    return lines


def _sensitive_counts(lines: list[OcrLine]) -> tuple[int, int]:
    import re

    total_hits = 0
    low_conf_hits = 0
    for line in lines:
        matched = any(re.search(pattern, line.text) for pattern in SENSITIVE_PATTERNS.values())
        if not matched:
            continue
        total_hits += 1
        if line.confidence < LOW_CONFIDENCE_THRESHOLD:
            low_conf_hits += 1
    return total_hits, low_conf_hits


def grade_ocr_result(pages: list[OcrPage]) -> tuple[str, str, int, int, float, float, float]:
    all_lines = [line for page in pages for line in page.lines]
    total_lines = len(all_lines)
    avg_confidence = (
        sum(line.confidence for line in all_lines) / total_lines if total_lines else 0.0
    )
    low_conf_count = sum(1 for line in all_lines if line.confidence < LOW_CONFIDENCE_THRESHOLD)
    low_conf_line_ratio = low_conf_count / total_lines if total_lines else 1.0
    blank_page_ratio = (
        sum(1 for page in pages if not page.lines) / len(pages) if pages else 1.0
    )
    sensitive_hit_count, sensitive_low_conf_hits = _sensitive_counts(all_lines)

    if total_lines == 0 or avg_confidence < 0.78 or blank_page_ratio > 0.4:
        return (
            OCR_RISK_BLOCKED,
            "OCR confidence too low or blank-page ratio too high",
            sensitive_hit_count,
            sensitive_low_conf_hits,
            avg_confidence,
            low_conf_line_ratio,
            blank_page_ratio,
        )
    if sensitive_low_conf_hits > 0 or 0.78 <= avg_confidence < 0.82:
        return (
            OCR_RISK_HIGH,
            "Sensitive fields contain low-confidence OCR text",
            sensitive_hit_count,
            sensitive_low_conf_hits,
            avg_confidence,
            low_conf_line_ratio,
            blank_page_ratio,
        )
    if 0.82 <= avg_confidence < 0.90 or low_conf_line_ratio >= 0.05 or sensitive_hit_count > 0:
        return (
            OCR_RISK_MEDIUM,
            "",
            sensitive_hit_count,
            sensitive_low_conf_hits,
            avg_confidence,
            low_conf_line_ratio,
            blank_page_ratio,
        )
    return (
        OCR_RISK_LOW,
        "",
        sensitive_hit_count,
        sensitive_low_conf_hits,
        avg_confidence,
        low_conf_line_ratio,
        blank_page_ratio,
    )


def run_pdf_ocr(path: Path, *, engine=None) -> OcrResult:
    engine = engine or _load_paddleocr_engine()
    pages: list[OcrPage] = []
    document = fitz.open(path)
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            for page_index, page in enumerate(document, start=1):
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                image_path = tmp_root / f"page-{page_index:04d}.png"
                pix.save(image_path)
                raw_result = engine.ocr(str(image_path), cls=True)
                pages.append(OcrPage(page_no=page_index, lines=_parse_ocr_lines(raw_result)))
    finally:
        document.close()

    (
        risk_level,
        blocked_reason,
        sensitive_hit_count,
        sensitive_low_confidence_hits,
        avg_confidence,
        low_conf_line_ratio,
        blank_page_ratio,
    ) = grade_ocr_result(pages)
    return OcrResult(
        pages=pages,
        avg_confidence=avg_confidence,
        low_conf_line_ratio=low_conf_line_ratio,
        blank_page_ratio=blank_page_ratio,
        sensitive_hit_count=sensitive_hit_count,
        sensitive_low_confidence_hits=sensitive_low_confidence_hits,
        risk_level=risk_level,
        blocked_reason=blocked_reason,
    )


def write_ocr_report(path: Path, result: OcrResult) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "pages": [
            {
                "page_no": page.page_no,
                "lines": [
                    {"text": line.text, "confidence": line.confidence}
                    for line in page.lines
                ],
            }
            for page in result.pages
        ],
        "avg_confidence": result.avg_confidence,
        "low_conf_line_ratio": result.low_conf_line_ratio,
        "blank_page_ratio": result.blank_page_ratio,
        "sensitive_hit_count": result.sensitive_hit_count,
        "sensitive_low_confidence_hits": result.sensitive_low_confidence_hits,
        "risk_level": result.risk_level,
        "blocked_reason": result.blocked_reason,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return sha256(path.read_bytes()).hexdigest()


def load_ocr_report(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))
