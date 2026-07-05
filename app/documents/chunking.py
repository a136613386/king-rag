from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json

from app.documents.parsing import ParsedSection, estimate_token_count, normalize_text

CHINESE_SEPARATORS = ("\n\n", "\n", "。", "；", "！", "？", ".", ";", "!", "?", "，", ",", " ", "")


@dataclass(slots=True)
class ChunkDescriptor:
    chunk_type: str
    chunk_index: int
    parent_chunk_index: int | None
    section_key: str
    section_title: str
    section_path: str
    page_start: int
    page_end: int
    chunk_text: str
    chunk_hash: str
    char_count: int
    token_count: int
    source_start_offset: int
    source_end_offset: int
    source_locator_json: str

    def to_payload(self) -> dict[str, object]:
        return asdict(self)


@dataclass(slots=True)
class ChunkPlan:
    chunk_schema_version: str
    parent_chunks: list[ChunkDescriptor]
    child_chunks: list[ChunkDescriptor]

    @property
    def total_chunks(self) -> int:
        return len(self.parent_chunks) + len(self.child_chunks)

    def to_payload(self) -> dict[str, object]:
        return {
            "chunk_schema_version": self.chunk_schema_version,
            "parent_chunks": [item.to_payload() for item in self.parent_chunks],
            "child_chunks": [item.to_payload() for item in self.child_chunks],
            "parent_chunk_count": len(self.parent_chunks),
            "child_chunk_count": len(self.child_chunks),
            "total_chunk_count": self.total_chunks,
        }


def _hash_text(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def _preferred_break(text: str, start: int, limit: int) -> int:
    if limit >= len(text):
        return len(text)

    window = text[start:limit]
    min_window = max(1, int(len(window) * 0.6))
    for separator in CHINESE_SEPARATORS:
        if not separator:
            continue
        position = window.rfind(separator)
        if position >= min_window:
            return start + position + len(separator)
    return limit


def split_text(text: str, *, chunk_size: int, overlap: int) -> list[str]:
    content = normalize_text(text)
    if not content:
        return []

    chunks: list[str] = []
    start = 0
    length = len(content)
    while start < length:
        limit = min(length, start + max(chunk_size, 1))
        end = _preferred_break(content, start, limit)
        piece = normalize_text(content[start:end])
        if piece:
            chunks.append(piece)
        if end >= length:
            break
        next_start = end - max(overlap, 0)
        if next_start <= start:
            next_start = end
        start = next_start
    return chunks


def _locate_piece(content: str, piece: str, *, cursor: int, overlap: int) -> tuple[int, int, int]:
    start = content.find(piece, cursor)
    if start < 0:
        start = content.find(piece)
    if start < 0:
        start = min(cursor, max(len(content) - len(piece), 0))
    end = min(start + len(piece), len(content))
    next_cursor = max(end - max(overlap, 0), start + 1)
    return start, end, next_cursor


def build_parent_child_chunk_plan(
    sections: list[ParsedSection],
    *,
    chunk_schema_version: str,
    parent_chunk_size: int,
    parent_overlap: int,
    child_chunk_size: int,
    child_overlap: int,
) -> ChunkPlan:
    parent_chunks: list[ChunkDescriptor] = []
    child_chunks: list[ChunkDescriptor] = []
    parent_index = 0
    child_index = 0

    for section in sections:
        content = normalize_text(section.body_text)
        if not content:
            continue

        parent_cursor = 0
        for parent_text in split_text(content, chunk_size=parent_chunk_size, overlap=parent_overlap):
            parent_start, parent_end, parent_cursor = _locate_piece(
                content,
                parent_text,
                cursor=parent_cursor,
                overlap=parent_overlap,
            )
            parent_index += 1
            parent_chunks.append(
                ChunkDescriptor(
                    chunk_type="PARENT",
                    chunk_index=parent_index,
                    parent_chunk_index=None,
                    section_key=section.section_key,
                    section_title=section.title,
                    section_path=section.section_path,
                    page_start=section.page_start,
                    page_end=section.page_end,
                    chunk_text=parent_text,
                    chunk_hash=_hash_text(parent_text),
                    char_count=len(parent_text),
                    token_count=estimate_token_count(parent_text),
                    source_start_offset=parent_start,
                    source_end_offset=parent_end,
                    source_locator_json=json.dumps(
                        {
                            "section_key": section.section_key,
                            "section_path": section.section_path,
                            "page_start": section.page_start,
                            "page_end": section.page_end,
                            "chunk_type": "PARENT",
                            "offset_start": parent_start,
                            "offset_end": parent_end,
                        },
                        ensure_ascii=False,
                    ),
                )
            )

            child_cursor = 0
            for child_text in split_text(parent_text, chunk_size=child_chunk_size, overlap=child_overlap):
                child_start_local, child_end_local, child_cursor = _locate_piece(
                    parent_text,
                    child_text,
                    cursor=child_cursor,
                    overlap=child_overlap,
                )
                child_index += 1
                child_chunks.append(
                    ChunkDescriptor(
                        chunk_type="CHILD",
                        chunk_index=child_index,
                        parent_chunk_index=parent_index,
                        section_key=section.section_key,
                        section_title=section.title,
                        section_path=section.section_path,
                        page_start=section.page_start,
                        page_end=section.page_end,
                        chunk_text=child_text,
                        chunk_hash=_hash_text(child_text),
                        char_count=len(child_text),
                        token_count=estimate_token_count(child_text),
                        source_start_offset=parent_start + child_start_local,
                        source_end_offset=parent_start + child_end_local,
                        source_locator_json=json.dumps(
                            {
                                "section_key": section.section_key,
                                "section_path": section.section_path,
                                "page_start": section.page_start,
                                "page_end": section.page_end,
                                "chunk_type": "CHILD",
                                "parent_chunk_index": parent_index,
                                "offset_start": parent_start + child_start_local,
                                "offset_end": parent_start + child_end_local,
                            },
                            ensure_ascii=False,
                        ),
                    )
                )

    return ChunkPlan(
        chunk_schema_version=chunk_schema_version,
        parent_chunks=parent_chunks,
        child_chunks=child_chunks,
    )
