"""Shared settings for finance-rag-cs.

Loads the repository-root ``.env`` (without overriding already-exported
environment variables so that ``${QWEN_API_KEY}`` expands from the shell),
then reads typed values from ``os.environ`` via pydantic-settings.

The module exposes a singleton ``settings``. Construction does NOT raise when a
secret is still a placeholder, so tooling such as ``scripts/seed_users.py`` can
run before every key is filled in. Call ``settings.validate_required()`` (used
by ``scripts/preflight.py`` and the FastAPI app factories) to get a clear error
listing the missing key names.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[1]

# Load root .env first so ${QWEN_API_KEY} can be expanded from the process env.
load_dotenv(REPO_ROOT / ".env", override=False)


def _is_unexpanded(value: str | None) -> bool:
    """True if a value looks like an unexpanded ``${VAR}`` / ``${{VAR}}`` template artifact."""
    if value is None:
        return True
    v = value.strip()
    if v == "" or v.startswith("${") or v.startswith("${{"):
        return True
    # python-dotenv can leave a 1-2 char brace artifact (e.g. "}") for "${{VAR}}"
    return len(v) <= 2 and not v.isalnum()


# Tolerate a .env where the key reference was double-escaped (``${{QWEN_API_KEY}}``):
# fall back to the QWEN_API_KEY exported in the process environment without touching .env.
_openai_raw = os.environ.get("OPENAI_API_KEY", "")
if _is_unexpanded(_openai_raw):
    _qwen = os.environ.get("QWEN_API_KEY", "").strip()
    if _qwen and not _qwen.startswith("${"):
        os.environ["OPENAI_API_KEY"] = _qwen

DEFAULT_DISCLAIMER_TEXT = "以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。"

# Contract v1.5: fixed reminder appended to general_qa / small_talk answers.
DEFAULT_GENERAL_REMINDER_TEXT = (
    "温馨提示：我是金融产品智能客服，以上为通用信息，仅供参考；如需查询易方达基金产品信息请直接提问。"
)

# Contract v2.0: fixed hint appended once to successful guest answers.
DEFAULT_GUEST_LOGIN_HINT = "温馨提示：登录后可查询您已购买的基金产品与最新信息。"

# Keys that must be present (non-empty, non-placeholder) for the system to run.
REQUIRED_KEYS: tuple[str, ...] = (
    "JWT_SECRET",
    "MONGO_URL",
    "MINIO_ENDPOINT",
    "MINIO_ACCESS_KEY",
    "MINIO_SECRET_KEY",
    "MINIO_BUCKET_NAME",
    "MILVUS_URL",
    "OPENAI_API_KEY",
    "MINERU_API_TOKEN",
    "BGE_M3_PATH",
)

_PLACEHOLDER_TOKENS = (
    "replace-me",
    "replace-with",
    "replace-project-id",
    "changeme",
    "placeholder",
)


class MissingConfigError(RuntimeError):
    """Raised when required configuration keys are missing or still placeholders."""

    def __init__(self, missing: list[str]):
        self.missing = list(missing)
        super().__init__(
            "缺少或未填写必需的配置项（只列出键名，不显示值）: " + ", ".join(self.missing)
        )


def is_placeholder(value: str | None) -> bool:
    """Return True for empty values, unresolved ``${VAR}`` refs and template placeholders."""
    if value is None:
        return True
    v = value.strip()
    if not v:
        return True
    low = v.lower()
    if any(tok in low for tok in _PLACEHOLDER_TOKENS):
        return True
    # Unfilled template artifacts such as ``{jwt_secret}`` / ``{mineru_token}``
    if v.startswith("{") and v.endswith("}") and " " not in v:
        return True
    # python-dotenv leaves unresolved references as ``${VAR}`` (or empty)
    if v.startswith("${") and v.endswith("}"):
        return True
    return False


def _resolve_repo_path(raw: str) -> Path:
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = REPO_ROOT / p
    return p.resolve()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=None,
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    # ===== Runtime =====
    APP_HOST: str = "127.0.0.1"
    IMPORT_SERVER_PORT: int = 8001
    RETRIEVAL_SERVER_PORT: int = 8002
    IMPORT_BASE_URL: str = "http://localhost:8001"
    RETRIEVAL_BASE_URL: str = "http://localhost:8002"
    LOG_LEVEL: str = "INFO"
    WORKFLOW_MODE: str = "real"

    # ===== Auth =====
    JWT_SECRET: str = ""
    JWT_EXPIRE_MINUTES: int = 720
    AUTH_COOKIE_NAME: str = "finrag_token"
    SEED_ADMIN_USERNAME: str = "admin"
    SEED_ADMIN_PASSWORD: str = "admin123"
    SEED_USER_USERNAME: str = "user"
    SEED_USER_PASSWORD: str = "user123"
    SEED_USER_NO_HOLD_USERNAME: str = "user2"
    SEED_USER_NO_HOLD_PASSWORD: str = "user2123"
    GUEST_COOKIE_NAME: str = "finrag_guest"
    GUEST_COOKIE_MAX_AGE_DAYS: int = 30

    # ===== MinerU =====
    MINERU_API_TOKEN: str = ""
    MINERU_BASE_URL: str = "https://mineru.net/api/v4"
    MINERU_MODEL_VERSION: str = "vlm"
    MINERU_TIMEOUT_SECONDS: int = 600
    MINERU_POLL_INTERVAL_SECONDS: int = 3
    MD_ROOT_DIR: str = "./temp-files"

    # ===== LLM (DashScope OpenAI-compatible) =====
    OPENAI_API_KEY: str = ""
    OPENAI_API_BASE: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    LLM_MODEL_ANSWER: str = "qwen3.8-flash"
    LLM_MODEL_LIGHT: str = "qwen3.8-flash"
    LLM_TEMPERATURE: float = 0.1

    # ===== Rerank =====
    TEXT_RERANK_MODEL: str = "qwen3.7-text-rerank"
    TEXT_RERANK_INSTRUCT: str = "针对给定的查询，检索能够解答该查询的相关段落"
    RERANK_TOP_N: int = 5

    # ===== Local BGE-M3 =====
    BGE_M3_PATH: str = ""
    BGE_M3: str = "BAAI/bge-m3"
    BGE_DEVICE: str = "cuda:0"
    BGE_FP16: bool = True
    BGE_BATCH_SIZE: int = 16
    EMBEDDING_DIM: int = 1024

    # ===== Milvus =====
    MILVUS_URL: str = ""
    MILVUS_TOKEN: str = ""
    CHUNKS_COLLECTION: str = "fin_chunks_v1"
    MILVUS_METRIC_TYPE: str = "COSINE"
    RECALL_TOP_K: int = 30
    RRF_K: int = 60

    # ===== MongoDB =====
    MONGO_URL: str = ""
    MONGO_DB_NAME: str = "finance_rag"

    # ===== MinIO =====
    MINIO_ENDPOINT: str = ""
    MINIO_ACCESS_KEY: str = ""
    MINIO_SECRET_KEY: str = ""
    MINIO_SECURE: bool = False
    MINIO_BUCKET_NAME: str = "finrag-kb"

    # ===== Langfuse =====
    LANGFUSE_HOST: str = ""
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: str = ""
    LANGFUSE_TRACE_URL_TEMPLATE: str = ""

    # ===== Import pipeline =====
    CHUNK_SIZE: int = 800
    CHUNK_OVERLAP: int = 120
    CHUNK_MAX_SIZE: int = 1200
    MAX_UPLOAD_MB: int = 20
    MAX_FILES_PER_REQUEST: int = 10
    MAX_PASTE_CHARS: int = 200000

    # ===== Retrieval =====
    HISTORY_MAX_TURNS: int = 6
    DISCLAIMER_TEXT: str = DEFAULT_DISCLAIMER_TEXT
    GENERAL_REMINDER_TEXT: str = DEFAULT_GENERAL_REMINDER_TEXT
    # Optional overrides; empty string -> use the default wording in query_processor
    REFUSAL_ADVICE_TEXT: str = ""
    REFUSAL_GUARANTEE_TEXT: str = ""
    REFUSAL_NO_EVIDENCE_TEXT: str = ""
    OUT_OF_SCOPE_TEXT: str = ""
    SMALL_TALK_TEXT: str = ""

    # ===== External tools (contract v1.5: web search MCP + weather) =====
    MCP_DASHSCOPE_BASE_URL: str = ""
    WEB_SEARCH_TIMEOUT_SECONDS: int = 8
    WEB_SEARCH_TOP_N: int = 5
    WEB_SEARCH_CATEGORY: str = ""  # empty = general; optional e.g. "finance"
    WEATHER_TIMEOUT_SECONDS: int = 6
    WEATHER_USER_AGENT: str = "finance-rag-cs-weather/1.0"
    # ===== Phase 2 identity / simulated handoff =====
    HANDOFF_KEYWORD: str = "转人工"
    # Shell-exported QWEN_API_KEY (read from process env; used as EnhancedSearch MCP Bearer token)
    QWEN_API_KEY: str = ""

    @field_validator("LANGFUSE_TRACE_URL_TEMPLATE")
    @classmethod
    def _normalize_trace_template(cls, v: str) -> str:
        # Accept ``{{trace_id}}`` (templating artifact) as well as ``{trace_id}``.
        return (v or "").replace("{{trace_id}}", "{trace_id}")

    @field_validator("WORKFLOW_MODE")
    @classmethod
    def _check_workflow_mode(cls, v: str) -> str:
        mode = (v or "").strip().lower()
        if mode not in ("real", "mock"):
            raise ValueError(f"WORKFLOW_MODE 必须是 real 或 mock，当前值非法: {v!r}")
        return mode

    # ------------------------------------------------------------------ helpers
    @property
    def md_root_dir(self) -> Path:
        """Absolute MD_ROOT_DIR; the directory is created on access."""
        path = _resolve_repo_path(self.MD_ROOT_DIR)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def bge_m3_path_obj(self) -> Path:
        return _resolve_repo_path(self.BGE_M3_PATH) if self.BGE_M3_PATH else Path("")

    def missing_required(self) -> list[str]:
        """Names of required keys that are missing/empty/placeholder."""
        return [k for k in REQUIRED_KEYS if is_placeholder(getattr(self, k, ""))]

    def validate_required(self, keys: tuple[str, ...] | None = None) -> None:
        """Raise MissingConfigError listing missing key names (never their values)."""
        keys = keys or REQUIRED_KEYS
        missing = [k for k in keys if is_placeholder(getattr(self, k, ""))]
        if missing:
            raise MissingConfigError(missing)

    def langfuse_configured(self) -> bool:
        return not any(
            is_placeholder(v)
            for v in (
                self.LANGFUSE_HOST,
                self.LANGFUSE_PUBLIC_KEY,
                self.LANGFUSE_SECRET_KEY,
                self.LANGFUSE_TRACE_URL_TEMPLATE,
            )
        )

    def effective_disclaimer(self) -> str:
        return self.DISCLAIMER_TEXT or DEFAULT_DISCLAIMER_TEXT


settings = Settings()

# Make sure MD_ROOT_DIR exists at import time (relative paths resolve to repo root).
try:
    settings.md_root_dir  # noqa: B018
except OSError:  # pragma: no cover - only if the repo dir is read-only
    pass

__all__ = [
    "REPO_ROOT",
    "DEFAULT_DISCLAIMER_TEXT",
    "DEFAULT_GENERAL_REMINDER_TEXT",
    "DEFAULT_GUEST_LOGIN_HINT",
    "REQUIRED_KEYS",
    "MissingConfigError",
    "Settings",
    "is_placeholder",
    "settings",
]

# Keep import side-effect minimal: `os` is imported for callers inspecting environ.
_ = os
