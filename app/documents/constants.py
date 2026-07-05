DOCUMENT_VERSION_STATUS_INDEXING = "INDEXING"

JOB_STATUS_PENDING = "PENDING"
JOB_STATUS_RUNNING = "RUNNING"
JOB_STATUS_WAITING_REVIEW = "WAITING_REVIEW"
JOB_STATUS_SUCCEEDED = "SUCCEEDED"
JOB_STATUS_FAILED = "FAILED"
JOB_STATUS_MYSQL_COMMIT_FAILED = "MYSQL_COMMIT_FAILED"
JOB_STATUS_CANCELLED = "CANCELLED"
JOB_STATUS_DEAD_LETTER = "DEAD_LETTER"

STAGE_STATUS_PENDING = "PENDING"
STAGE_STATUS_RUNNING = "RUNNING"
STAGE_STATUS_SUCCEEDED = "SUCCEEDED"
STAGE_STATUS_FAILED = "FAILED"
STAGE_STATUS_SKIPPED = "SKIPPED"

STAGE_FILE_VALIDATE = "FILE_VALIDATE"
STAGE_STORE_RAW_FILE = "STORE_RAW_FILE"
STAGE_PARSE_DOCUMENT = "PARSE_DOCUMENT"
STAGE_OCR_RECOGNIZE = "OCR_RECOGNIZE"
STAGE_CONTENT_CLEAN = "CONTENT_CLEAN"
STAGE_SECTION_STRUCT = "SECTION_STRUCT"
STAGE_CHUNK_SPLIT = "CHUNK_SPLIT"
STAGE_METADATA_BUILD = "METADATA_BUILD"
STAGE_EMBEDDING = "EMBEDDING"
STAGE_MILVUS_INDEX = "MILVUS_INDEX"
STAGE_MYSQL_COMMIT = "MYSQL_COMMIT"
STAGE_HARNESS_EVAL = "HARNESS_EVAL"

OCR_RISK_LOW = "OCR_LOW"
OCR_RISK_MEDIUM = "OCR_MEDIUM"
OCR_RISK_HIGH = "OCR_HIGH"
OCR_RISK_BLOCKED = "OCR_BLOCKED"
OCR_RISK_NA = "N_A"

INDEX_JOB_STAGES = [
    STAGE_FILE_VALIDATE,
    STAGE_STORE_RAW_FILE,
    STAGE_PARSE_DOCUMENT,
    STAGE_OCR_RECOGNIZE,
    STAGE_CONTENT_CLEAN,
    STAGE_SECTION_STRUCT,
    STAGE_CHUNK_SPLIT,
    STAGE_METADATA_BUILD,
    STAGE_EMBEDDING,
    STAGE_MILVUS_INDEX,
    STAGE_MYSQL_COMMIT,
    STAGE_HARNESS_EVAL,
]

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".txt",
    ".md",
    ".csv",
    ".xls",
    ".xlsx",
    ".png",
    ".jpg",
    ".jpeg",
}

ALLOWED_MIME_TYPES = {
    ".pdf": {
        "application/pdf",
    },
    ".doc": {
        "application/msword",
        "application/octet-stream",
    },
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
    },
    ".txt": {
        "text/plain",
        "application/octet-stream",
    },
    ".md": {
        "text/markdown",
        "text/plain",
        "application/octet-stream",
    },
    ".csv": {
        "text/csv",
        "application/vnd.ms-excel",
        "text/plain",
        "application/octet-stream",
    },
    ".xls": {
        "application/vnd.ms-excel",
        "application/octet-stream",
    },
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/zip",
        "application/octet-stream",
    },
    ".png": {
        "image/png",
        "application/octet-stream",
    },
    ".jpg": {
        "image/jpeg",
        "application/octet-stream",
    },
    ".jpeg": {
        "image/jpeg",
        "application/octet-stream",
    },
}
