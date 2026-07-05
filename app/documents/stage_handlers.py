from __future__ import annotations

import csv
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import uuid4

from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.documents.chunking import build_parent_child_chunk_plan
from app.documents.constants import (
    JOB_STATUS_MYSQL_COMMIT_FAILED,
    JOB_STATUS_WAITING_REVIEW,
    OCR_RISK_BLOCKED,
    OCR_RISK_HIGH,
    OCR_RISK_NA,
    STAGE_CHUNK_SPLIT,
    STAGE_EMBEDDING,
    STAGE_HARNESS_EVAL,
    STAGE_MILVUS_INDEX,
    STAGE_METADATA_BUILD,
    STAGE_MYSQL_COMMIT,
    STAGE_OCR_RECOGNIZE,
    STAGE_PARSE_DOCUMENT,
    STAGE_STATUS_SUCCEEDED,
    STAGE_STATUS_SKIPPED,
)
from app.documents.embedding import encode_sparse_texts, encode_texts
from app.documents.indexing import StageExecutionError, utcnow
from app.documents.milvus import (
    collection_name_for,
    delete_document_version_chunks,
    ensure_chunk_collection,
    ensure_partition,
    get_milvus_client,
    partition_name_for,
)
from app.documents.models import KnowledgeIndexJob, KnowledgeIndexJobStage
from app.documents.ocr import load_ocr_report, run_pdf_ocr, write_ocr_report
from app.documents.parsing import (
    extract_sections,
    normalize_text,
    parse_document,
    parsed_document_from_ocr_payload,
    estimate_token_count,
    _read_xlsx_rows,
)
from app.kb.models import (
    KnowledgeBase,
    KnowledgeChunkManifest,
    KnowledgeDiffAudit,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeHarnessRun,
    KnowledgeOcrReport,
    KnowledgeQualityGateResult,
    KnowledgeSectionManifest,
)
from app.kb.constants import (
    CONTENT_TYPE_AUTO,
    CONTENT_TYPE_FAQ_DOCUMENT,
    CONTENT_TYPE_NORMAL_DOCUMENT,
    CONTENT_TYPE_TABLE_QA,
    DOCUMENT_VERSION_STATUS_INDEX_FAILED,
    DOCUMENT_VERSION_STATUS_INDEXING,
    DOCUMENT_VERSION_STATUS_STAGED,
    HARNESS_STATUS_FAILED,
    HARNESS_STATUS_PASSED,
    HARNESS_STATUS_PENDING,
    KB_TYPE_FAQ,
)

FAQ_SECTION_KEYWORDS = ("faq", "q&a", "问答", "常见问题", "常见问答")
FAQ_QUESTION_PREFIX_RE = re.compile(r"^(?:q(?:uestion)?\s*[:：]|问\s*[:：]|问题\s*[:：])\s*(.+)$", re.IGNORECASE)
FAQ_ANSWER_PREFIX_RE = re.compile(r"^(?:a(?:nswer)?\s*[:：]|答\s*[:：]|答案\s*[:：])\s*(.+)$", re.IGNORECASE)
FAQ_QUESTION_SUFFIX_RE = re.compile(r"[?？]$")
AMOUNT_RE = re.compile(r"\d+(?:\.\d+)?(?:万|万元|元|亿元|%)")
DATE_RE = re.compile(r"\d{4}[年/-]\d{1,2}[月/-]\d{1,2}日?")
RISK_GRADE_RE = re.compile(r"\bR[1-5]\b", re.IGNORECASE)
RISK_WORD_RE = re.compile(r"(低风险|中低风险|中风险|中高风险|高风险|保守型|稳健型|平衡型|进取型|激进型)")
PROHIBIT_RE = re.compile(r"(禁止|不得|不可|不能|严禁)")
ALLOW_RE = re.compile(r"(允许|可以|可进行|可销售|可办理)")
FAQ_SECTION_KEYWORDS = ("faq", "q&a", "\u95ee\u7b54", "\u5e38\u89c1\u95ee\u9898", "\u5e38\u89c1\u95ee\u7b54")
FAQ_QUESTION_PREFIX_RE = re.compile(r"^(?:q(?:uestion)?\s*[:\uff1a]|\u95ee\s*[:\uff1a]|\u95ee\u9898\s*[:\uff1a])\s*(.*)$", re.IGNORECASE)
FAQ_ANSWER_PREFIX_RE = re.compile(r"^(?:a(?:nswer)?\s*[:\uff1a]|\u7b54\s*[:\uff1a]|\u7b54\u6848\s*[:\uff1a])\s*(.*)$", re.IGNORECASE)
FAQ_QUESTION_SUFFIX_RE = re.compile(r"[?\uff1f]$")
AMOUNT_RE = re.compile(r"\d+(?:\.\d+)?(?:\u4e07\u5143|\u5143|\u4ebf\u5143|%)")
DATE_RE = re.compile(r"\d{4}[\u5e74/-]\d{1,2}[\u6708/-]\d{1,2}\u65e5?")
RISK_WORD_RE = re.compile(r"(\u4f4e\u98ce\u9669|\u4e2d\u4f4e\u98ce\u9669|\u4e2d\u98ce\u9669|\u4e2d\u9ad8\u98ce\u9669|\u9ad8\u98ce\u9669|\u4fdd\u5b88\u578b|\u7a33\u5065\u578b|\u5e73\u8861\u578b|\u8fdb\u53d6\u578b|\u6fc0\u8fdb\u578b)")
PROHIBIT_RE = re.compile(r"(\u7981\u6b62|\u4e0d\u5f97|\u4e0d\u53ef|\u4e0d\u80fd|\u4e25\u7981)")
ALLOW_RE = re.compile(r"(\u5141\u8bb8|\u53ef\u4ee5|\u53ef\u8fdb\u884c|\u53ef\u9500\u552e|\u53ef\u529e\u7406)")

QUESTION_HEADERS = {"question", "q", "\u95ee\u9898", "\u6807\u51c6\u95ee\u9898"}
ANSWER_HEADERS = {"answer", "a", "\u7b54\u6848", "\u6807\u51c6\u7b54\u6848"}
CATEGORY_HEADERS = {"category", "\u5206\u7c7b"}
TAGS_HEADERS = {"tags", "tag", "\u6807\u7b7e"}
SOURCE_HEADERS = {"source", "\u6765\u6e90", "\u51fa\u5904"}
MIN_FAQ_ANSWER_CHARS = 4


def _resolve_storage_path(version: KnowledgeDocumentVersion) -> Path:
    root = Path(get_settings().upload_root)
    path = root / version.storage_uri
    if not path.exists():
        raise StageExecutionError("RAW_FILE_NOT_FOUND", f"Raw file not found: {version.storage_uri}", retriable=False)
    return path


def _report_storage_path(version: KnowledgeDocumentVersion, job: KnowledgeIndexJob) -> Path:
    root = Path(get_settings().upload_root).parent
    return root / "ocr_reports" / version.tenant_id / str(version.kb_id) / f"{version.id}_{job.id}_{uuid4().hex}.json"


def _artifact_storage_path(kind: str, version: KnowledgeDocumentVersion, job: KnowledgeIndexJob) -> Path:
    root = Path(get_settings().upload_root).parent
    return root / "index_artifacts" / kind / version.tenant_id / str(version.kb_id) / f"{version.id}_{job.id}.json"


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_stage_summary(job: KnowledgeIndexJob, stage_name: str) -> dict[str, object]:
    for stage in job.stages:
        if stage.stage_name == stage_name and stage.output_summary:
            return json.loads(stage.output_summary)
    raise StageExecutionError(
        "STAGE_SUMMARY_MISSING",
        f"Stage summary not found for {stage_name}.",
        retriable=True,
    )


def _build_milvus_entities(version: KnowledgeDocumentVersion, payload: dict[str, object]) -> tuple[list[dict[str, object]], int]:
    entities: list[dict[str, object]] = []
    vector_dim = 0

    for bucket in ("parent_chunks", "child_chunks"):
        chunk_items = payload.get(bucket, [])
        if not isinstance(chunk_items, list):
            continue
        for item in chunk_items:
            if not isinstance(item, dict):
                continue
            permission_scope = json.loads(str(item.get("permission_scope_json", "{}")))
            source_locator = json.loads(str(item.get("source_locator_json", "{}")))
            entity_id = str(item.get("milvus_entity_id") or f"{version.id}:{item.get('chunk_type')}:{item.get('chunk_index')}")
            dense_vector = item.get("dense_vector")
            if isinstance(dense_vector, list) and dense_vector and vector_dim == 0:
                vector_dim = len(dense_vector)
            item["milvus_entity_id"] = entity_id
            entities.append(
                {
                    "id": entity_id,
                    "tenant_id": version.tenant_id,
                    "kb_id": version.kb_id,
                    "document_id": version.document_id,
                    "document_version_id": version.id,
                    "section_id": int(item.get("section_id", 0)),
                    "chunk_type": str(item.get("chunk_type", "")),
                    "chunk_index": int(item.get("chunk_index", 0)),
                    "visibility_scope": str(permission_scope.get("visibility_scope", "TENANT")),
                    "permission_scope": permission_scope,
                    "source_locator": source_locator,
                    "chunk_text": str(item.get("chunk_text", "")),
                    "dense_vector": dense_vector,
                    "sparse_vector": item.get("sparse_vector"),
                }
            )

    return entities, vector_dim


def _upsert_milvus_payload(version: KnowledgeDocumentVersion, payload: dict[str, object]) -> tuple[str, str, int]:
    collection_name = collection_name_for(version.tenant_id, version.kb_id)
    partition_name = partition_name_for(version.id)
    entities, vector_dim = _build_milvus_entities(version, payload)
    if vector_dim <= 0:
        raise StageExecutionError("VECTOR_DIM_MISSING", "Dense vector dimension is missing.", retriable=False)

    client = get_milvus_client()
    ensure_chunk_collection(client, collection_name, vector_dim=vector_dim)
    ensure_partition(client, collection_name, partition_name)
    client.insert(collection_name=collection_name, data=entities, partition_name=partition_name)
    return collection_name, partition_name, len(entities)


def _quality_ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator, 4)


def _is_low_quality_chunk(chunk: KnowledgeChunkManifest) -> bool:
    compact = "".join((chunk.chunk_text or "").split())
    if not compact:
        return True
    if chunk.chunk_type == "CHILD":
        return len(compact) < 20 or chunk.token_count < 8
    return len(compact) < 40 or chunk.token_count < 12


def _is_quality_gate_chunk(chunk: KnowledgeChunkManifest) -> bool:
    compact = "".join((chunk.chunk_text or "").split())
    if not compact:
        return False
    if chunk.chunk_type == "CHILD":
        return len(compact) >= 20 and chunk.token_count >= 8
    return len(compact) >= 40 and chunk.token_count >= 12


def _is_faq_section_title(title: str) -> bool:
    lowered = title.strip().lower()
    return any(keyword in lowered for keyword in FAQ_SECTION_KEYWORDS)


def _normalize_compare_text(text: str) -> str:
    return "".join(normalize_text(text).lower().split())


def _extract_faq_pairs(sections) -> list[dict[str, str]]:
    pairs: list[dict[str, str]] = []
    for section in sections:
        if not _is_faq_section_title(section.title):
            continue
        lines = [line.strip() for line in section.body_text.splitlines() if line.strip()]
        current_question = ""
        current_answer_lines: list[str] = []
        for line in lines:
            question_match = FAQ_QUESTION_PREFIX_RE.match(line)
            answer_match = FAQ_ANSWER_PREFIX_RE.match(line)
            if question_match or FAQ_QUESTION_SUFFIX_RE.search(line):
                if current_question:
                    pairs.append(
                        {
                            "section_key": section.section_key,
                            "question": current_question.strip(),
                            "answer": normalize_text("\n".join(current_answer_lines)),
                        }
                    )
                current_question = (question_match.group(1) if question_match else line).strip()
                current_answer_lines = []
                continue
            if answer_match:
                current_answer_lines.append(answer_match.group(1).strip())
                continue
            if current_question:
                current_answer_lines.append(line)

        if current_question:
            pairs.append(
                {
                    "section_key": section.section_key,
                    "question": current_question.strip(),
                    "answer": normalize_text("\n".join(current_answer_lines)),
                }
            )
    return pairs


def _hash_text(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def _normalized_header(value: str) -> str:
    return normalize_text(value).strip().lower().replace(" ", "").replace("_", "")


def _split_tags(value: str) -> list[str]:
    return [item.strip() for item in re.split(r"[,，;；|/]", value or "") if item.strip()]


def _row_value(row: dict[str, str], headers: set[str]) -> str:
    for key, value in row.items():
        if _normalized_header(key) in headers:
            return normalize_text(value)
    return ""


def _read_table_rows(path: Path, extension: str) -> list[dict[str, str]]:
    extension = extension.lower()
    if extension == ".csv":
        content = path.read_text(encoding="utf-8-sig")
        return [dict(row) for row in csv.DictReader(content.splitlines())]
    if extension == ".xlsx":
        rows = _read_xlsx_rows(path)
        if not rows:
            return []
        headers = [normalize_text(item) for item in rows[0]]
        result: list[dict[str, str]] = []
        for row in rows[1:]:
            result.append({headers[index]: row[index] if index < len(row) else "" for index in range(len(headers))})
        return result
    return []


def _extract_table_qa_pairs(path: Path, extension: str) -> list[dict[str, object]]:
    pairs: list[dict[str, object]] = []
    for index, row in enumerate(_read_table_rows(path, extension), start=1):
        question = _row_value(row, QUESTION_HEADERS)
        answer = _row_value(row, ANSWER_HEADERS)
        category = _row_value(row, CATEGORY_HEADERS)
        tags = _split_tags(_row_value(row, TAGS_HEADERS))
        source = _row_value(row, SOURCE_HEADERS)
        pairs.append(
            {
                "section_key": "s0001",
                "question": question,
                "answer": answer,
                "category": category,
                "tags": tags,
                "source": source,
                "confidence": 0.95 if question and answer else 0.0,
                "source_locator": {"row_index": index, "source": source, "hit_type": "table_header"},
            }
        )
    return pairs


def _structured_faq_pairs(sections) -> list[dict[str, object]]:
    pairs: list[dict[str, object]] = []
    for pair in _extract_faq_pairs(sections):
        pairs.append(
            {
                "section_key": pair["section_key"],
                "question": pair["question"],
                "answer": pair["answer"],
                "category": "",
                "tags": [],
                "source": "",
                "confidence": 0.9 if pair["question"] and pair["answer"] else 0.0,
                "source_locator": {"section_key": pair["section_key"], "hit_type": "faq_section"},
            }
        )
    return pairs


def _is_valid_faq_pair(pair: dict[str, object]) -> bool:
    question = str(pair.get("question", "")).strip()
    answer = str(pair.get("answer", "")).strip()
    return bool(question and answer and len(answer) >= MIN_FAQ_ANSWER_CHARS)


def _detect_parse_profile(
    *,
    kb: KnowledgeBase | None,
    document: KnowledgeDocument | None,
    sections,
    path: Path,
    extension: str,
) -> tuple[str, str]:
    content_type = str(document.content_type if document is not None else CONTENT_TYPE_AUTO).upper()
    if content_type != CONTENT_TYPE_AUTO:
        return content_type, "explicit_content_type"
    if kb is not None and str(kb.kb_type or "").upper() == KB_TYPE_FAQ:
        if extension in {".csv", ".xlsx"}:
            return CONTENT_TYPE_TABLE_QA, "faq_kb_table_extension"
        return CONTENT_TYPE_FAQ_DOCUMENT, "faq_kb_default"
    if extension in {".csv", ".xlsx"}:
        rows = _read_table_rows(path, extension)
        if rows:
            headers = {_normalized_header(key) for key in rows[0].keys()}
            if headers.intersection(QUESTION_HEADERS) and headers.intersection(ANSWER_HEADERS):
                return CONTENT_TYPE_TABLE_QA, "auto_table_headers"
    if _structured_faq_pairs(sections):
        return CONTENT_TYPE_FAQ_DOCUMENT, "auto_faq_section"
    return CONTENT_TYPE_NORMAL_DOCUMENT, "auto_normal_document"


def _faq_chunk_text(pair: dict[str, object]) -> str:
    question = normalize_text(str(pair.get("question", "")))
    answer = normalize_text(str(pair.get("answer", "")))
    return f"Question: {question}\nAnswer: {answer}"


def _append_faq_chunks(
    plan_payload: dict[str, object],
    *,
    pairs: list[dict[str, object]],
    sections,
) -> dict[str, int]:
    section_keys = {section.section_key for section in sections}
    parent_chunks = plan_payload.setdefault("parent_chunks", [])
    if not isinstance(parent_chunks, list):
        return {"faq_pair_count": len(pairs), "valid_faq_pair_count": 0}
    next_index = max((int(item.get("chunk_index", 0)) for item in parent_chunks if isinstance(item, dict)), default=0)
    valid_count = 0
    for pair in pairs:
        if not _is_valid_faq_pair(pair):
            continue
        section_key = str(pair.get("section_key") or "s0001")
        if section_key not in section_keys:
            section_key = "s0001"
        next_index += 1
        valid_count += 1
        chunk_text = _faq_chunk_text(pair)
        source_locator = {
            **(pair.get("source_locator") if isinstance(pair.get("source_locator"), dict) else {}),
            "chunk_type": "FAQ",
            "faq_question": str(pair.get("question", "")),
            "faq_answer": str(pair.get("answer", "")),
            "faq_category": str(pair.get("category", "")),
            "faq_tags": pair.get("tags", []),
            "faq_confidence": float(pair.get("confidence", 0.0) or 0.0),
            "faq_hit_type": "semantic",
            "quality_level": "HIGH",
        }
        parent_chunks.append(
            {
                "chunk_type": "FAQ",
                "chunk_index": next_index,
                "parent_chunk_index": None,
                "section_key": section_key,
                "section_title": "FAQ",
                "section_path": "FAQ",
                "page_start": 0,
                "page_end": 0,
                "chunk_text": chunk_text,
                "chunk_hash": _hash_text(chunk_text),
                "char_count": len(chunk_text),
                "token_count": estimate_token_count(chunk_text),
                "source_start_offset": 0,
                "source_end_offset": len(chunk_text),
                "source_locator_json": json.dumps(source_locator, ensure_ascii=False),
            }
        )
    plan_payload["parent_chunk_count"] = len(parent_chunks)
    child_chunks = plan_payload.get("child_chunks", [])
    plan_payload["total_chunk_count"] = len(parent_chunks) + (len(child_chunks) if isinstance(child_chunks, list) else 0)
    return {"faq_pair_count": len(pairs), "valid_faq_pair_count": valid_count}


def _faq_summary_from_pairs(pairs: list[dict[str, object]], valid_count: int, *, parse_profile: str, reason: str) -> dict[str, object]:
    empty_count = sum(1 for pair in pairs if not str(pair.get("question", "")).strip() or not str(pair.get("answer", "")).strip())
    short_answer_count = sum(
        1
        for pair in pairs
        if str(pair.get("answer", "")).strip() and len(str(pair.get("answer", "")).strip()) < MIN_FAQ_ANSWER_CHARS
    )
    return {
        "parse_profile": parse_profile,
        "profile_reason": reason,
        "pair_count": len(pairs),
        "valid_pair_count": valid_count,
        "empty_pair_count": empty_count,
        "short_answer_count": short_answer_count,
    }


def _extract_body_claims(text: str) -> dict[str, set[str]]:
    normalized = normalize_text(text)
    risk_grades = {item.upper() for item in RISK_GRADE_RE.findall(normalized)}
    risk_grades.update(RISK_WORD_RE.findall(normalized))
    policy_flags: set[str] = set()
    if PROHIBIT_RE.search(normalized):
        policy_flags.add("PROHIBIT")
    if ALLOW_RE.search(normalized):
        policy_flags.add("ALLOW")
    return {
        "amounts": set(AMOUNT_RE.findall(normalized)),
        "dates": set(DATE_RE.findall(normalized)),
        "risk_grades": risk_grades,
        "policy_flags": policy_flags,
    }


def _find_faq_body_conflicts(faq_answer: str, body_text: str) -> list[str]:
    faq_claims = _extract_body_claims(faq_answer)
    body_claims = _extract_body_claims(body_text)
    conflict_types: list[str] = []

    for key in ("amounts", "dates", "risk_grades"):
        faq_values = faq_claims[key]
        body_values = body_claims[key]
        if faq_values and body_values and faq_values.isdisjoint(body_values):
            conflict_types.append(key)

    faq_policy = faq_claims["policy_flags"]
    body_policy = body_claims["policy_flags"]
    if faq_policy and body_policy and faq_policy != body_policy:
        if ("PROHIBIT" in faq_policy and "ALLOW" in body_policy) or ("ALLOW" in faq_policy and "PROHIBIT" in body_policy):
            conflict_types.append("policy_flags")

    return conflict_types


def _evaluate_faq_quality(sections) -> dict[str, object] | None:
    faq_pairs = _extract_faq_pairs(sections)
    if not faq_pairs:
        return None

    empty_pairs = [pair for pair in faq_pairs if not pair["question"].strip() or not pair["answer"].strip()]
    short_answer_pairs = [
        pair
        for pair in faq_pairs
        if pair["answer"].strip() and len(pair["answer"].strip()) < MIN_FAQ_ANSWER_CHARS
    ]
    question_buckets: dict[str, list[dict[str, str]]] = {}
    for pair in faq_pairs:
        question_buckets.setdefault(_normalize_compare_text(pair["question"]), []).append(pair)
    duplicate_pairs = [item for group in question_buckets.values() if len(group) > 1 for item in group[1:]]
    similar_duplicate_pairs: list[dict[str, str]] = []
    normalized_pairs = [
        (pair, _normalize_compare_text(pair["question"]))
        for pair in faq_pairs
        if _normalize_compare_text(pair["question"])
    ]
    for index, (left_pair, left_question) in enumerate(normalized_pairs):
        for right_pair, right_question in normalized_pairs[index + 1 :]:
            if left_question == right_question:
                continue
            shorter, longer = sorted((left_question, right_question), key=len)
            is_contained = len(shorter) >= 6 and shorter in longer
            is_similar = SequenceMatcher(a=left_question, b=right_question).ratio() >= 0.85
            if is_contained or is_similar:
                similar_duplicate_pairs.append(right_pair)
                break

    body_text = "\n".join(section.body_text for section in sections if not _is_faq_section_title(section.title))
    conflict_details: list[dict[str, object]] = []
    key_conflict = False
    for pair in faq_pairs:
        if not pair["answer"].strip():
            continue
        conflict_types = _find_faq_body_conflicts(pair["answer"], body_text)
        if not conflict_types:
            continue
        key_conflict = key_conflict or any(
            item in {"amounts", "dates", "risk_grades", "policy_flags"} for item in conflict_types
        )
        conflict_details.append(
            {
                "section_key": pair["section_key"],
                "question": pair["question"],
                "conflict_types": conflict_types,
            }
        )

    total_pairs = len(faq_pairs)
    return {
        "pair_count": total_pairs,
        "faq_empty_ratio": _quality_ratio(len(empty_pairs), total_pairs),
        "faq_duplicate_ratio": _quality_ratio(len(duplicate_pairs) + len(similar_duplicate_pairs), total_pairs),
        "short_answer_count": len(short_answer_pairs),
        "short_answer_ratio": _quality_ratio(len(short_answer_pairs), total_pairs),
        "similar_duplicate_count": len(similar_duplicate_pairs),
        "faq_body_conflict_count": len(conflict_details),
        "has_key_conflict": key_conflict,
        "sample_conflicts": conflict_details[:10],
    }


def _resolve_previous_version(db: Session, version: KnowledgeDocumentVersion) -> KnowledgeDocumentVersion | None:
    return db.scalar(
        select(KnowledgeDocumentVersion)
        .where(
            KnowledgeDocumentVersion.document_id == version.document_id,
            KnowledgeDocumentVersion.version_no < version.version_no,
            KnowledgeDocumentVersion.deleted_at.is_(None),
        )
        .order_by(KnowledgeDocumentVersion.version_no.desc())
        .limit(1)
    )


def _apply_section_diffs(
    current_sections: list[KnowledgeSectionManifest],
    previous_sections: list[KnowledgeSectionManifest],
) -> dict[str, int]:
    unmatched_previous = {item.id: item for item in previous_sections}
    stats = {"ADDED": 0, "MODIFIED": 0, "DELETED": 0, "MOVED": 0, "UNCHANGED": 0}

    for current in current_sections:
        match: KnowledgeSectionManifest | None = None
        status = "ADDED"

        for candidate in list(unmatched_previous.values()):
            if candidate.section_hash == current.section_hash and candidate.section_path == current.section_path:
                match = candidate
                status = "UNCHANGED"
                break
        if match is None:
            for candidate in list(unmatched_previous.values()):
                if candidate.section_hash == current.section_hash:
                    match = candidate
                    status = "MOVED"
                    break
        if match is None:
            for candidate in list(unmatched_previous.values()):
                if candidate.section_path == current.section_path or candidate.title == current.title:
                    match = candidate
                    status = "MODIFIED"
                    break

        current.section_diff_status = status
        current.previous_section_id = match.id if match is not None else None
        stats[status] += 1
        if match is not None:
            unmatched_previous.pop(match.id, None)

    stats["DELETED"] = len(unmatched_previous)
    return stats


def _apply_chunk_diffs(
    plan_payload: dict[str, object],
    *,
    current_sections: list[KnowledgeSectionManifest],
    previous_chunks: list[KnowledgeChunkManifest],
    embedding_model_version: str,
    chunk_schema_version: str,
) -> dict[str, int]:
    current_section_by_key = {item.section_key: item for item in current_sections}
    previous_chunks_by_section_type: dict[tuple[int, str], list[KnowledgeChunkManifest]] = {}
    for chunk in previous_chunks:
        previous_chunks_by_section_type.setdefault((chunk.section_id, chunk.chunk_type), []).append(chunk)

    stats = {"ADDED": 0, "MODIFIED": 0, "DELETED": 0, "UNCHANGED": 0, "REUSED": 0, "REEMBED": 0}

    for bucket in ("parent_chunks", "child_chunks"):
        chunk_items = plan_payload.get(bucket, [])
        if not isinstance(chunk_items, list):
            continue

        for item in chunk_items:
            if not isinstance(item, dict):
                continue
            section = current_section_by_key.get(str(item.get("section_key", "")))
            previous_section_id = section.previous_section_id if section is not None else None
            item["reused_from_chunk_id"] = None
            item["diff_status"] = "ADDED"
            item["embedding_action"] = "REEMBED"

            if section is None or previous_section_id is None or section.section_diff_status == "ADDED":
                stats["ADDED"] += 1
                stats["REEMBED"] += 1
                continue

            candidates = previous_chunks_by_section_type.get((previous_section_id, str(item.get("chunk_type", ""))), [])
            reusable: KnowledgeChunkManifest | None = None
            same_index: KnowledgeChunkManifest | None = None

            for candidate in candidates:
                if getattr(candidate, "_diff_matched", False):
                    continue
                if candidate.chunk_index == int(item.get("chunk_index", 0)):
                    same_index = candidate
                if (
                    candidate.chunk_hash == str(item.get("chunk_hash", ""))
                    and candidate.embedding_model_version == embedding_model_version
                    and candidate.chunk_schema_version == chunk_schema_version
                ):
                    reusable = candidate
                    break

            if reusable is not None:
                setattr(reusable, "_diff_matched", True)
                item["reused_from_chunk_id"] = reusable.id
                item["diff_status"] = "UNCHANGED"
                item["embedding_action"] = "REUSE"
                stats["UNCHANGED"] += 1
                stats["REUSED"] += 1
                continue

            if same_index is not None:
                setattr(same_index, "_diff_matched", True)
                item["diff_status"] = "MODIFIED"
                stats["MODIFIED"] += 1
            else:
                stats["ADDED"] += 1
            stats["REEMBED"] += 1

    stats["DELETED"] = sum(1 for chunk in previous_chunks if not getattr(chunk, "_diff_matched", False))
    for chunk in previous_chunks:
        if hasattr(chunk, "_diff_matched"):
            delattr(chunk, "_diff_matched")
    return stats


def _load_effective_document(version: KnowledgeDocumentVersion, db: Session):
    if version.parse_mode == "OCR":
        report_uri = ""
        ocr_pages = None
        ocr_stage = db.scalar(
            select(KnowledgeIndexJobStage)
            .where(
                KnowledgeIndexJobStage.document_version_id == version.id,
                KnowledgeIndexJobStage.stage_name == STAGE_OCR_RECOGNIZE,
                KnowledgeIndexJobStage.status == STAGE_STATUS_SUCCEEDED,
            )
            .order_by(KnowledgeIndexJobStage.id.desc())
        )
        if ocr_stage is not None and ocr_stage.output_summary:
            try:
                stage_summary = json.loads(ocr_stage.output_summary)
                report_uri = str(stage_summary.get("report_uri", "")).strip()
                pages = stage_summary.get("ocr_pages")
                if isinstance(pages, list) and pages:
                    ocr_pages = {"pages": pages}
            except json.JSONDecodeError:
                report_uri = ""
                ocr_pages = None
        if ocr_pages is not None:
            return parsed_document_from_ocr_payload(ocr_pages)
        if not report_uri:
            report = db.scalar(
                select(KnowledgeOcrReport)
                .where(KnowledgeOcrReport.document_version_id == version.id)
                .order_by(KnowledgeOcrReport.id.desc())
            )
            if report is not None:
                report_uri = str(report.report_uri or "").strip()
        if not report_uri:
            raise StageExecutionError("OCR_REPORT_MISSING", "OCR report not found for OCR document.", retriable=True)
        payload = load_ocr_report(Path(get_settings().upload_root).parent / report_uri)
        return parsed_document_from_ocr_payload(payload)

    path = _resolve_storage_path(version)
    return parse_document(path, extension=Path(version.safe_file_name or version.file_name).suffix.lower())


def parse_document_stage(
    db: Session,
    job: KnowledgeIndexJob,
    version: KnowledgeDocumentVersion,
) -> dict[str, object]:
    path = _resolve_storage_path(version)
    parsed = parse_document(path, extension=Path(version.safe_file_name or version.file_name).suffix.lower())
    version.parse_mode = parsed.parse_mode
    version.parser_name = parsed.parser_name
    version.parser_version = "v1"
    db.flush()
    return {
        "parser_name": parsed.parser_name,
        "parse_mode": parsed.parse_mode,
        "page_count": parsed.page_count,
        "block_count": len(parsed.blocks),
        "requires_ocr": parsed.parse_mode == "OCR",
    }


def ocr_recognize_stage(
    db: Session,
    job: KnowledgeIndexJob,
    version: KnowledgeDocumentVersion,
) -> dict[str, object]:
    extension = Path(version.safe_file_name or version.file_name).suffix.lower()
    if extension != ".pdf":
        version.ocr_risk_level = OCR_RISK_NA
        return {"__stage_status__": STAGE_STATUS_SKIPPED, "reason": "non_pdf_document"}
    if version.parse_mode != "OCR":
        version.ocr_risk_level = OCR_RISK_NA
        return {"__stage_status__": STAGE_STATUS_SKIPPED, "reason": "direct_text_pdf"}

    path = _resolve_storage_path(version)
    result = run_pdf_ocr(path)
    report_path = _report_storage_path(version, job)
    write_ocr_report(report_path, result)

    db.execute(delete(KnowledgeOcrReport).where(KnowledgeOcrReport.document_version_id == version.id))
    db.flush()
    db.add(
        KnowledgeOcrReport(
            tenant_id=version.tenant_id,
            kb_id=version.kb_id,
            document_id=version.document_id,
            document_version_id=version.id,
            job_id=job.id,
            engine_name="PaddleOCR",
            engine_version="default",
            page_count=len(result.pages),
            recognized_page_count=sum(1 for page in result.pages if page.lines),
            avg_confidence=result.avg_confidence,
            low_conf_line_ratio=result.low_conf_line_ratio,
            risk_level=result.risk_level,
            sensitive_hit_count=result.sensitive_hit_count,
            blocked_reason=result.blocked_reason,
            report_uri=report_path.relative_to(Path(get_settings().upload_root).parent).as_posix(),
            page_metrics_json=(
                '{"blank_page_ratio": %.4f, "sensitive_low_confidence_hits": %d}'
                % (result.blank_page_ratio, result.sensitive_low_confidence_hits)
            ),
        )
    )
    version.ocr_risk_level = result.risk_level
    version.review_status = "PENDING" if result.risk_level in {OCR_RISK_HIGH, OCR_RISK_BLOCKED} else "NOT_REQUIRED"
    version.parser_name = "paddleocr-pipeline"
    version.parser_version = "v1"
    db.flush()

    if result.risk_level == OCR_RISK_BLOCKED:
        raise StageExecutionError(
            "OCR_BLOCKED",
            result.blocked_reason or "OCR blocked due to low quality document.",
            retriable=False,
            next_status=JOB_STATUS_WAITING_REVIEW,
            metadata={"risk_level": result.risk_level},
        )
    if result.risk_level == OCR_RISK_HIGH:
        raise StageExecutionError(
            "OCR_HIGH_REVIEW_REQUIRED",
            "OCR result requires manual review before indexing can continue.",
            retriable=False,
            next_status=JOB_STATUS_WAITING_REVIEW,
            metadata={"risk_level": result.risk_level},
        )
    return {
        "risk_level": result.risk_level,
        "avg_confidence": result.avg_confidence,
        "low_conf_line_ratio": result.low_conf_line_ratio,
        "sensitive_hit_count": result.sensitive_hit_count,
        "report_uri": report_path.as_posix(),
        "ocr_pages": [
            {
                "page_no": page.page_no,
                "lines": [
                    {"text": line.text, "confidence": line.confidence}
                    for line in page.lines
                ],
            }
            for page in result.pages
        ],
    }


def clean_content_stage(
    db: Session,
    job: KnowledgeIndexJob,
    version: KnowledgeDocumentVersion,
) -> dict[str, object]:
    parsed = _load_effective_document(version, db)
    content = "\n".join(normalize_text(block.text) for block in parsed.blocks if block.text)
    cleaned = normalize_text(content)
    return {
        "char_count": len(cleaned),
        "token_estimate": sum(1 for _ in cleaned.split()),
        "block_count": len(parsed.blocks),
    }


def section_struct_stage(
    db: Session,
    job: KnowledgeIndexJob,
    version: KnowledgeDocumentVersion,
) -> dict[str, object]:
    parsed = _load_effective_document(version, db)
    sections = extract_sections(parsed)
    if not sections:
        raise StageExecutionError("SECTION_EXTRACT_FAILED", "No sections could be extracted.", retriable=False)

    db.execute(delete(KnowledgeSectionManifest).where(KnowledgeSectionManifest.document_version_id == version.id))
    db.flush()

    for order_no, section in enumerate(sections, start=1):
        db.add(
            KnowledgeSectionManifest(
                tenant_id=version.tenant_id,
                kb_id=version.kb_id,
                document_id=version.document_id,
                document_version_id=version.id,
                section_key=section.section_key,
                parent_section_id=None,
                previous_section_id=None,
                level=section.level,
                order_no=order_no,
                title=section.title,
                section_path=section.section_path,
                page_start=section.page_start,
                page_end=section.page_end,
                char_count=section.char_count,
                token_count=section.token_count,
                section_hash=section.section_hash,
                section_diff_status="ADDED",
                source_locator_json=section.source_locator_json,
            )
        )
    db.flush()
    return {
        "section_count": len(sections),
        "page_count": parsed.page_count,
        "parser_name": parsed.parser_name,
    }


def chunk_split_stage(
    db: Session,
    job: KnowledgeIndexJob,
    version: KnowledgeDocumentVersion,
) -> dict[str, object]:
    parsed = _load_effective_document(version, db)
    sections = extract_sections(parsed)
    if not sections:
        raise StageExecutionError("CHUNK_SOURCE_MISSING", "No sections available for chunk splitting.", retriable=False)

    settings = get_settings()
    plan = build_parent_child_chunk_plan(
        sections,
        chunk_schema_version=settings.chunk_schema_version,
        parent_chunk_size=settings.parent_chunk_size,
        parent_overlap=settings.parent_overlap,
        child_chunk_size=settings.child_chunk_size,
        child_overlap=settings.child_overlap,
    )
    if plan.total_chunks == 0:
        raise StageExecutionError("EMPTY_CHUNK_PLAN", "No chunks generated from parsed document.", retriable=False)

    plan_path = _artifact_storage_path("chunk_plans", version, job)
    _write_json(plan_path, plan.to_payload())
    return {
        "chunk_schema_version": plan.chunk_schema_version,
        "parent_chunk_count": len(plan.parent_chunks),
        "child_chunk_count": len(plan.child_chunks),
        "total_chunk_count": plan.total_chunks,
        "plan_uri": plan_path.relative_to(Path(get_settings().upload_root).parent).as_posix(),
    }


def metadata_build_stage(
    db: Session,
    job: KnowledgeIndexJob,
    version: KnowledgeDocumentVersion,
) -> dict[str, object]:
    chunk_split_summary = _load_stage_summary(job, STAGE_CHUNK_SPLIT)
    plan_uri = str(chunk_split_summary.get("plan_uri", "")).strip()
    if not plan_uri:
        raise StageExecutionError("CHUNK_PLAN_URI_MISSING", "Chunk plan uri missing from split stage.", retriable=True)

    plan_path = Path(get_settings().upload_root).parent / plan_uri
    plan_payload = _read_json(plan_path)
    kb = db.get(KnowledgeBase, version.kb_id)
    permission_scope = {
        "tenant_id": version.tenant_id,
        "kb_id": version.kb_id,
        "visibility_scope": kb.visibility_scope if kb is not None else "TENANT",
    }
    current_sections = list(
        db.scalars(
            select(KnowledgeSectionManifest)
            .where(KnowledgeSectionManifest.document_version_id == version.id)
            .order_by(KnowledgeSectionManifest.order_no.asc())
        )
    )
    previous_version = _resolve_previous_version(db, version)
    previous_sections: list[KnowledgeSectionManifest] = []
    previous_chunks: list[KnowledgeChunkManifest] = []
    if previous_version is not None:
        previous_sections = list(
            db.scalars(
                select(KnowledgeSectionManifest)
                .where(KnowledgeSectionManifest.document_version_id == previous_version.id)
                .order_by(KnowledgeSectionManifest.order_no.asc())
            )
        )
        previous_chunks = list(
            db.scalars(
                select(KnowledgeChunkManifest)
                .where(KnowledgeChunkManifest.document_version_id == previous_version.id)
                .order_by(KnowledgeChunkManifest.chunk_type.asc(), KnowledgeChunkManifest.chunk_index.asc())
            )
        )

    section_stats = _apply_section_diffs(current_sections, previous_sections)
    chunk_stats = _apply_chunk_diffs(
        plan_payload,
        current_sections=current_sections,
        previous_chunks=previous_chunks,
        embedding_model_version=get_settings().embedding_model,
        chunk_schema_version=get_settings().chunk_schema_version,
    )
    db.flush()
    section_by_key = {section.section_key: section for section in current_sections}

    for bucket in ("parent_chunks", "child_chunks"):
        chunk_items = plan_payload.get(bucket, [])
        if not isinstance(chunk_items, list):
            continue
        for item in chunk_items:
            if not isinstance(item, dict):
                continue
            section = section_by_key.get(str(item.get("section_key", "")))
            if section is None:
                raise StageExecutionError("SECTION_MAPPING_MISSING", "Chunk section mapping is missing.", retriable=False)
            item["tenant_id"] = version.tenant_id
            item["kb_id"] = version.kb_id
            item["document_id"] = version.document_id
            item["document_version_id"] = version.id
            item["embedding_model_version"] = get_settings().embedding_model
            item["chunk_schema_version"] = get_settings().chunk_schema_version
            item["permission_scope_json"] = json.dumps(permission_scope, ensure_ascii=False)
            item["parse_mode"] = version.parse_mode
            item["parser_name"] = version.parser_name
            item["section_id"] = section.id
            item["section_diff_status"] = section.section_diff_status
            item["previous_section_id"] = section.previous_section_id

    metadata_path = _artifact_storage_path("chunk_metadata", version, job)
    _write_json(metadata_path, plan_payload)
    return {
        "chunk_schema_version": str(plan_payload.get("chunk_schema_version", "")),
        "total_chunk_count": int(plan_payload.get("total_chunk_count", 0)),
        "metadata_uri": metadata_path.relative_to(Path(get_settings().upload_root).parent).as_posix(),
        "permission_scope": permission_scope,
        "source_plan_uri": plan_uri,
        "previous_document_version_id": previous_version.id if previous_version is not None else None,
        "section_diff_stats": section_stats,
        "chunk_diff_stats": chunk_stats,
    }


def embedding_stage(
    db: Session,
    job: KnowledgeIndexJob,
    version: KnowledgeDocumentVersion,
) -> dict[str, object]:
    metadata_summary = _load_stage_summary(job, STAGE_METADATA_BUILD)
    metadata_uri = str(metadata_summary.get("metadata_uri", "")).strip()
    if not metadata_uri:
        raise StageExecutionError("CHUNK_METADATA_URI_MISSING", "Chunk metadata uri missing from metadata stage.", retriable=True)

    metadata_path = Path(get_settings().upload_root).parent / metadata_uri
    payload = _read_json(metadata_path)

    targets: list[dict[str, object]] = []
    texts: list[str] = []
    reused_count = 0

    for bucket in ("parent_chunks", "child_chunks"):
        chunk_items = payload.get(bucket, [])
        if not isinstance(chunk_items, list):
            continue
        for item in chunk_items:
            if not isinstance(item, dict):
                continue
            if item.get("embedding_action") == "REUSE":
                reused_count += 1
                item["dense_vector"] = None
                continue
            targets.append(item)
            texts.append(str(item.get("chunk_text", "")))

    vectors = encode_texts(texts)
    if len(vectors) != len(targets):
        raise StageExecutionError("EMBEDDING_COUNT_MISMATCH", "Embedding result count does not match chunk count.")

    for item, vector in zip(targets, vectors, strict=True):
        item["dense_vector"] = vector
        item["vector_dim"] = len(vector)

    embedding_path = _artifact_storage_path("embedding_payloads", version, job)
    _write_json(embedding_path, payload)
    vector_dim = len(vectors[0]) if vectors else 0
    return {
        "embedding_model_version": get_settings().embedding_model,
        "embedded_chunk_count": len(targets),
        "reused_chunk_count": reused_count,
        "vector_dim": vector_dim,
        "embedding_uri": embedding_path.relative_to(Path(get_settings().upload_root).parent).as_posix(),
        "source_metadata_uri": metadata_uri,
    }


def milvus_index_stage(
    db: Session,
    job: KnowledgeIndexJob,
    version: KnowledgeDocumentVersion,
) -> dict[str, object]:
    embedding_summary = _load_stage_summary(job, STAGE_EMBEDDING)
    embedding_uri = str(embedding_summary.get("embedding_uri", "")).strip()
    if not embedding_uri:
        raise StageExecutionError("EMBEDDING_URI_MISSING", "Embedding artifact uri missing from embedding stage.", retriable=True)

    payload_path = Path(get_settings().upload_root).parent / embedding_uri
    payload = _read_json(payload_path)

    all_chunks: list[dict[str, object]] = []
    fallback_dense_targets: list[dict[str, object]] = []
    fallback_dense_texts: list[str] = []
    sparse_texts: list[str] = []

    for bucket in ("parent_chunks", "child_chunks"):
        chunk_items = payload.get(bucket, [])
        if not isinstance(chunk_items, list):
            continue
        for item in chunk_items:
            if not isinstance(item, dict):
                continue
            all_chunks.append(item)
            text = str(item.get("chunk_text", ""))
            if not item.get("dense_vector"):
                fallback_dense_targets.append(item)
                fallback_dense_texts.append(text)
            sparse_texts.append(text)

    fallback_dense_vectors = encode_texts(fallback_dense_texts)
    for item, vector in zip(fallback_dense_targets, fallback_dense_vectors, strict=True):
        item["dense_vector"] = vector
        item["vector_dim"] = len(vector)
        item["embedding_action"] = "FALLBACK_REEMBED"

    sparse_vectors = encode_sparse_texts(sparse_texts)
    for item, sparse_vector in zip(all_chunks, sparse_vectors, strict=True):
        item["sparse_vector"] = sparse_vector

    collection_name, partition_name, inserted_count = _upsert_milvus_payload(version, payload)
    entities, vector_dim = _build_milvus_entities(version, payload)
    for bucket in ("parent_chunks", "child_chunks"):
        chunk_items = payload.get(bucket, [])
        if not isinstance(chunk_items, list):
            continue
        for item in chunk_items:
            if not isinstance(item, dict):
                continue
            item["milvus_collection"] = collection_name
            item["milvus_partition"] = partition_name

    milvus_path = _artifact_storage_path("milvus_payloads", version, job)
    _write_json(milvus_path, payload)
    return {
        "collection_name": collection_name,
        "partition_name": partition_name,
        "inserted_chunk_count": inserted_count,
        "vector_dim": vector_dim,
        "fallback_dense_count": len(fallback_dense_targets),
        "milvus_uri": milvus_path.relative_to(Path(get_settings().upload_root).parent).as_posix(),
        "source_embedding_uri": embedding_uri,
    }


def mysql_commit_stage(
    db: Session,
    job: KnowledgeIndexJob,
    version: KnowledgeDocumentVersion,
) -> dict[str, object]:
    milvus_summary = _load_stage_summary(job, STAGE_MILVUS_INDEX)
    milvus_uri = str(milvus_summary.get("milvus_uri", "")).strip()
    if not milvus_uri:
        raise StageExecutionError("MILVUS_PAYLOAD_URI_MISSING", "Milvus payload uri missing from Milvus stage.", retriable=True)

    payload_path = Path(get_settings().upload_root).parent / milvus_uri
    payload = _read_json(payload_path)

    compensation_retry = any(
        stage.stage_name == STAGE_MYSQL_COMMIT and stage.retry_count > 0 for stage in job.stages
    ) or job.status == JOB_STATUS_MYSQL_COMMIT_FAILED

    if compensation_retry:
        collection_name = str(milvus_summary.get("collection_name", "")).strip() or collection_name_for(version.tenant_id, version.kb_id)
        partition_name = str(milvus_summary.get("partition_name", "")).strip() or partition_name_for(version.id)
        client = get_milvus_client()
        delete_document_version_chunks(
            client,
            collection_name,
            document_version_id=version.id,
            partition_name=partition_name,
        )
        collection_name, partition_name, _ = _upsert_milvus_payload(version, payload)
        for bucket in ("parent_chunks", "child_chunks"):
            chunk_items = payload.get(bucket, [])
            if not isinstance(chunk_items, list):
                continue
            for item in chunk_items:
                if not isinstance(item, dict):
                    continue
                item["milvus_collection"] = collection_name
                item["milvus_partition"] = partition_name

    db.execute(delete(KnowledgeChunkManifest).where(KnowledgeChunkManifest.document_version_id == version.id))
    db.flush()

    parent_id_map: dict[int, int] = {}
    inserted_count = 0
    reused_count = 0

    parent_chunks = payload.get("parent_chunks", [])
    if isinstance(parent_chunks, list):
        for item in parent_chunks:
            if not isinstance(item, dict):
                continue
            manifest = KnowledgeChunkManifest(
                tenant_id=version.tenant_id,
                kb_id=version.kb_id,
                document_id=version.document_id,
                document_version_id=version.id,
                section_id=int(item.get("section_id", 0)),
                parent_chunk_id=None,
                reused_from_chunk_id=item.get("reused_from_chunk_id"),
                chunk_type=str(item.get("chunk_type", "")),
                chunk_index=int(item.get("chunk_index", 0)),
                chunk_text=str(item.get("chunk_text", "")),
                chunk_hash=str(item.get("chunk_hash", "")),
                char_count=int(item.get("char_count", 0)),
                token_count=int(item.get("token_count", 0)),
                page_start=int(item.get("page_start", 0)),
                page_end=int(item.get("page_end", 0)),
                source_start_offset=int(item.get("source_start_offset", 0)),
                source_end_offset=int(item.get("source_end_offset", 0)),
                diff_status=str(item.get("diff_status", "ADDED")),
                embedding_model_version=str(item.get("embedding_model_version", "")),
                chunk_schema_version=str(item.get("chunk_schema_version", "")),
                milvus_collection=str(item.get("milvus_collection", "")),
                milvus_partition=str(item.get("milvus_partition", "")),
                milvus_entity_id=str(item.get("milvus_entity_id", "")),
                permission_scope_json=str(item.get("permission_scope_json", "{}")),
                source_locator_json=str(item.get("source_locator_json", "{}")),
            )
            db.add(manifest)
            db.flush()
            parent_id_map[int(item.get("chunk_index", 0))] = manifest.id
            inserted_count += 1
            if item.get("reused_from_chunk_id") is not None:
                reused_count += 1

    child_chunks = payload.get("child_chunks", [])
    if isinstance(child_chunks, list):
        for item in child_chunks:
            if not isinstance(item, dict):
                continue
            parent_chunk_index = int(item.get("parent_chunk_index") or 0)
            if parent_chunk_index <= 0 or parent_chunk_index not in parent_id_map:
                raise StageExecutionError(
                    "PARENT_CHUNK_MAPPING_MISSING",
                    f"Parent chunk mapping is missing for child chunk {item.get('chunk_index')}.",
                    retriable=False,
                )
            manifest = KnowledgeChunkManifest(
                tenant_id=version.tenant_id,
                kb_id=version.kb_id,
                document_id=version.document_id,
                document_version_id=version.id,
                section_id=int(item.get("section_id", 0)),
                parent_chunk_id=parent_id_map[parent_chunk_index],
                reused_from_chunk_id=item.get("reused_from_chunk_id"),
                chunk_type=str(item.get("chunk_type", "")),
                chunk_index=int(item.get("chunk_index", 0)),
                chunk_text=str(item.get("chunk_text", "")),
                chunk_hash=str(item.get("chunk_hash", "")),
                char_count=int(item.get("char_count", 0)),
                token_count=int(item.get("token_count", 0)),
                page_start=int(item.get("page_start", 0)),
                page_end=int(item.get("page_end", 0)),
                source_start_offset=int(item.get("source_start_offset", 0)),
                source_end_offset=int(item.get("source_end_offset", 0)),
                diff_status=str(item.get("diff_status", "ADDED")),
                embedding_model_version=str(item.get("embedding_model_version", "")),
                chunk_schema_version=str(item.get("chunk_schema_version", "")),
                milvus_collection=str(item.get("milvus_collection", "")),
                milvus_partition=str(item.get("milvus_partition", "")),
                milvus_entity_id=str(item.get("milvus_entity_id", "")),
                permission_scope_json=str(item.get("permission_scope_json", "{}")),
                source_locator_json=str(item.get("source_locator_json", "{}")),
            )
            db.add(manifest)
            inserted_count += 1
            if item.get("reused_from_chunk_id") is not None:
                reused_count += 1

    version.chunk_count = inserted_count
    version.indexed_at = utcnow()
    db.flush()

    return {
        "manifest_chunk_count": inserted_count,
        "reused_manifest_count": reused_count,
        "parent_chunk_count": len(parent_id_map),
        "child_chunk_count": inserted_count - len(parent_id_map),
        "source_milvus_uri": milvus_uri,
        "indexed_at": version.indexed_at.isoformat() if version.indexed_at else "",
    }


def harness_eval_stage(
    db: Session,
    job: KnowledgeIndexJob,
    version: KnowledgeDocumentVersion,
) -> dict[str, object]:
    parse_summary = _load_stage_summary(job, STAGE_PARSE_DOCUMENT)
    metadata_summary = _load_stage_summary(job, STAGE_METADATA_BUILD)
    mysql_summary = _load_stage_summary(job, STAGE_MYSQL_COMMIT)

    chunks = list(
        db.scalars(
            select(KnowledgeChunkManifest)
            .where(KnowledgeChunkManifest.document_version_id == version.id)
            .order_by(KnowledgeChunkManifest.chunk_type.asc(), KnowledgeChunkManifest.chunk_index.asc())
        )
    )
    total_chunks = len(chunks)
    if total_chunks <= 0:
        raise StageExecutionError("QUALITY_GATE_EMPTY_MANIFEST", "No chunk manifest rows found for quality evaluation.", retriable=False)

    quality_chunks = [chunk for chunk in chunks if _is_quality_gate_chunk(chunk)]
    if not quality_chunks:
        quality_chunks = chunks

    empty_chunks = [chunk for chunk in quality_chunks if not (chunk.chunk_text or "").strip()]
    duplicate_bucket: dict[str, list[KnowledgeChunkManifest]] = {}
    for chunk in quality_chunks:
        duplicate_bucket.setdefault(chunk.chunk_hash, []).append(chunk)
    duplicate_chunks = [item for group in duplicate_bucket.values() if len(group) > 1 for item in group[1:]]
    low_quality_chunks = [chunk for chunk in quality_chunks if _is_low_quality_chunk(chunk)]

    effective_document = _load_effective_document(version, db)
    parse_success_rate = 1.0 if effective_document.blocks else 0.0
    low_quality_chunk_ratio = _quality_ratio(len(low_quality_chunks), total_chunks)
    empty_chunk_ratio = _quality_ratio(len(empty_chunks), total_chunks)
    duplicate_chunk_ratio = _quality_ratio(len(duplicate_chunks), total_chunks)
    sections = extract_sections(effective_document)
    faq_quality = _evaluate_faq_quality(sections)
    faq_empty_ratio = faq_quality["faq_empty_ratio"] if faq_quality is not None else None
    faq_duplicate_ratio = faq_quality["faq_duplicate_ratio"] if faq_quality is not None else None
    faq_body_conflict_count = faq_quality["faq_body_conflict_count"] if faq_quality is not None else None

    gate_result = "PASS"
    review_status = "NOT_REQUIRED"
    issue_codes: list[str] = []
    sampled_chunk_ids: list[int] = []

    if parse_success_rate < 0.95:
        gate_result = "BLOCK"
        issue_codes.append("PARSE_SUCCESS_RATE_LOW")
    if empty_chunk_ratio > 0:
        gate_result = "BLOCK"
        issue_codes.append("EMPTY_CHUNK_PRESENT")
        sampled_chunk_ids.extend(chunk.id for chunk in empty_chunks[:10])
    if low_quality_chunk_ratio > 0.10 and gate_result != "BLOCK":
        gate_result = "WARN"
        review_status = "PENDING"
        issue_codes.append("LOW_QUALITY_CHUNK_RATIO_HIGH")
        sampled_chunk_ids.extend(chunk.id for chunk in low_quality_chunks[:10])
    if duplicate_chunk_ratio > 0.10 and gate_result != "BLOCK":
        gate_result = "WARN"
        review_status = "PENDING"
        issue_codes.append("DUPLICATE_CHUNK_RATIO_HIGH")
        sampled_chunk_ids.extend(chunk.id for chunk in duplicate_chunks[:10])
    if faq_quality is not None:
        if float(faq_quality["faq_empty_ratio"]) > 0:
            gate_result = "BLOCK"
            issue_codes.append("FAQ_EMPTY_RATIO_HIGH")
        if float(faq_quality["short_answer_ratio"]) > 0 and gate_result != "BLOCK":
            gate_result = "WARN"
            review_status = "PENDING"
            issue_codes.append("FAQ_SHORT_ANSWER_RATIO_HIGH")
        if float(faq_quality["faq_duplicate_ratio"]) > 0.05 and gate_result != "BLOCK":
            gate_result = "WARN"
            review_status = "PENDING"
            issue_codes.append("FAQ_DUPLICATE_RATIO_HIGH")
        if int(faq_quality["faq_body_conflict_count"]) > 0:
            if bool(faq_quality["has_key_conflict"]):
                gate_result = "BLOCK"
                issue_codes.append("FAQ_BODY_CONFLICT_BLOCKED")
            elif gate_result != "BLOCK":
                gate_result = "WARN"
                review_status = "PENDING"
                issue_codes.append("FAQ_BODY_CONFLICT_WARN")

    db.add(
        KnowledgeQualityGateResult(
            tenant_id=version.tenant_id,
            kb_id=version.kb_id,
            document_id=version.document_id,
            document_version_id=version.id,
            job_id=job.id,
            parse_success_rate=parse_success_rate,
            low_quality_chunk_ratio=low_quality_chunk_ratio,
            empty_chunk_ratio=empty_chunk_ratio,
            duplicate_chunk_ratio=duplicate_chunk_ratio,
            faq_empty_ratio=faq_empty_ratio,
            faq_duplicate_ratio=faq_duplicate_ratio,
            faq_body_conflict_count=faq_body_conflict_count,
            gate_result=gate_result,
            issue_summary_json=json.dumps(
                {
                    "issue_codes": issue_codes,
                    "faq_metrics": (
                        "N_A"
                        if faq_quality is None
                        else {
                            "pair_count": int(faq_quality["pair_count"]),
                            "faq_empty_ratio": float(faq_quality["faq_empty_ratio"]),
                            "faq_duplicate_ratio": float(faq_quality["faq_duplicate_ratio"]),
                            "short_answer_count": int(faq_quality["short_answer_count"]),
                            "short_answer_ratio": float(faq_quality["short_answer_ratio"]),
                            "similar_duplicate_count": int(faq_quality["similar_duplicate_count"]),
                            "faq_body_conflict_count": int(faq_quality["faq_body_conflict_count"]),
                            "sample_conflicts": faq_quality["sample_conflicts"],
                        }
                    ),
                    "chunk_summary": {
                        "total_chunks": total_chunks,
                        "low_quality_chunks": len(low_quality_chunks),
                        "empty_chunks": len(empty_chunks),
                        "duplicate_chunks": len(duplicate_chunks),
                    },
                },
                ensure_ascii=False,
            ),
            sampled_chunk_ids_json=json.dumps(sampled_chunk_ids[:10], ensure_ascii=False),
            review_status=review_status,
            review_reason="",
        )
    )

    previous_document_version_id = metadata_summary.get("previous_document_version_id")
    section_diff_stats = metadata_summary.get("section_diff_stats", {})
    chunk_diff_stats = metadata_summary.get("chunk_diff_stats", {})
    detail_uri = str(metadata_summary.get("metadata_uri", ""))
    db.add(
        KnowledgeDiffAudit(
            tenant_id=version.tenant_id,
            kb_id=version.kb_id,
            document_id=version.document_id,
            document_version_id=version.id,
            previous_document_version_id=int(previous_document_version_id) if previous_document_version_id else None,
            job_id=job.id,
            section_added_count=int(section_diff_stats.get("ADDED", 0)),
            section_modified_count=int(section_diff_stats.get("MODIFIED", 0)),
            section_deleted_count=int(section_diff_stats.get("DELETED", 0)),
            section_moved_count=int(section_diff_stats.get("MOVED", 0)),
            section_unchanged_count=int(section_diff_stats.get("UNCHANGED", 0)),
            chunk_added_count=int(chunk_diff_stats.get("ADDED", 0)),
            chunk_modified_count=int(chunk_diff_stats.get("MODIFIED", 0)),
            chunk_deleted_count=int(chunk_diff_stats.get("DELETED", 0)),
            chunk_reused_count=int(chunk_diff_stats.get("REUSED", 0)),
            full_rebuild_required=1 if int(chunk_diff_stats.get("REUSED", 0)) == 0 and total_chunks > 0 else 0,
            reason_code="INCREMENTAL_DIFF_APPLIED",
            detail_uri=detail_uri,
        )
    )

    harness_status = HARNESS_STATUS_PASSED
    harness_score = 1.0
    if gate_result == "WARN":
        harness_status = HARNESS_STATUS_PENDING
        harness_score = 0.6
    elif gate_result == "BLOCK":
        harness_status = HARNESS_STATUS_FAILED
        harness_score = 0.0

    db.add(
        KnowledgeHarnessRun(
            tenant_id=version.tenant_id,
            kb_id=version.kb_id,
            document_version_id=version.id,
            status=harness_status,
            score=harness_score,
            report_uri=detail_uri,
            error_message=";".join(issue_codes),
            finished_at=utcnow(),
        )
    )

    version.quality_gate_result = gate_result
    if gate_result == "PASS":
        version.review_status = "NOT_REQUIRED"
        version.status = DOCUMENT_VERSION_STATUS_STAGED
        version.staged_at = utcnow()
        db.flush()
        return {
            "gate_result": gate_result,
            "review_status": version.review_status,
            "manifest_chunk_count": int(mysql_summary.get("manifest_chunk_count", 0)),
            "faq_metrics": "N_A" if faq_quality is None else faq_quality,
            "staged_at": version.staged_at.isoformat() if version.staged_at else "",
        }
    if gate_result == "WARN":
        version.review_status = "PENDING"
        version.status = DOCUMENT_VERSION_STATUS_INDEXING
        db.flush()
        raise StageExecutionError(
            "QUALITY_GATE_REVIEW_REQUIRED",
            "Quality gate requires manual review before the document version can enter STAGED.",
            retriable=False,
            next_status=JOB_STATUS_WAITING_REVIEW,
            metadata={"gate_result": gate_result},
        )

    version.status = DOCUMENT_VERSION_STATUS_INDEX_FAILED
    version.review_status = "NOT_REQUIRED"
    db.flush()
    raise StageExecutionError(
        "QUALITY_GATE_BLOCKED",
        "Quality gate blocked the document version from entering STAGED.",
        retriable=False,
        metadata={"gate_result": gate_result},
    )
