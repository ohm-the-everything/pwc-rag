"""Runtime settings, read from environment variables (or a .env file)."""

from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from aiact.setting_domains import SETTINGS, coerce_setting

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # LLM
    llm_backend: str = "ollama"  # "ollama" | "openai" | "claude-cli" | "dummy"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3.5:9b"
    openai_base_url: str = "http://localhost:8000/v1"
    openai_model: str = "Qwen/Qwen3.5-9B"
    openai_api_key: SecretStr | None = None
    openai_enable_thinking: bool = False
    # claude-cli: reference runs through the local Claude Code CLI (`claude -p`), billed to
    # the signed-in Claude subscription. Not the shipped configuration.
    claude_cli_model: str = "sonnet"
    claude_cli_effort: str = "low"
    llm_temperature: float = 0.0
    llm_num_ctx: int = 8192
    llm_timeout_s: float = 300.0
    max_tokens_structured: int = 1024
    max_tokens_claims: int = 2048
    max_tokens_text: int = 700

    # Vector store: a server URL, or a local on-disk path (embedded mode)
    qdrant_url: str | None = None
    qdrant_path: str = str(ROOT / "data" / "qdrant")
    collection: str = "aiact"

    # Retrieval models (ONNX via fastembed, no PyTorch)
    dense_model: str = "BAAI/bge-small-en-v1.5"
    sparse_model: str = "Qdrant/bm25"
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    fastembed_cache: str = str(ROOT / "data" / "models")  # Docker: /models (baked in)

    # Agent behaviour
    retrieve_k: int = 20
    rerank_k: int = 5
    min_relevant: int = 2
    max_rag_retries: int = 1
    quote_claims: bool = False  # grounded facts: claims with verbatim quotes, checked by code (opt-in; see EVAL_JOURNAL "Repeated runs")
    evidence_budget_by_mode: bool = False  # size evidence budget output reserve for the active mode (free-text vs claims)
    max_revisions: int = 1  # corrective loops after the verifier (replan or repair)
    max_subtasks: int = 4
    # deterministic evidence completion before the writer (named provisions, tool legal
    # bases, whole enumerated lists); off for the ablation
    complete_evidence: bool = True
    # also search with the user's own question next to the planner's queries (what plain
    # RAG does; EVAL_JOURNAL "Agent versus plain RAG"); off for the ablation
    question_search: bool = True
    # never let the guard refuse a question that names AI Act roles or procedures
    guard_act_terms: bool = True
    use_reranker: bool = True
    grade_mode: str = "reranker"  # reranker | llm | off
    rerank_floor: float = 1.0  # reranker mode: minimum cross-encoder logit to keep a passage
    today: str | None = None  # freeze "today" (ISO date) for reproducible evaluation
    # Disable to make the configuration read-only.
    allow_runtime_config: bool = False
    runtime_config_token: SecretStr | None = None

    raw_dir: Path = ROOT / "data" / "raw"


    @model_validator(mode="after")
    def validate_runtime_domains(self):
        if self.llm_backend not in ("ollama", "openai", "claude-cli", "dummy"):
            raise ValueError(
                "llm_backend: must be one of ollama, openai, claude-cli, dummy "
                f"(got {self.llm_backend!r})"
            )
        self.openai_base_url = self.openai_base_url.rstrip("/")
        for key in SETTINGS:
            coerce_setting(key, getattr(self, key))
        return self


@lru_cache
def base_settings() -> Settings:
    """The settings from the environment, as started."""
    return Settings()


# Runtime configuration (aiact.runtime_config): the live revision replaces the base
# settings for new requests, and a request binds the revision it started with, so all
# of its nodes and parallel branches see one configuration.
_live: Settings | None = None
_request: ContextVar[Settings | None] = ContextVar("aiact_settings", default=None)


def get_settings() -> Settings:
    return _request.get() or _live or base_settings()
