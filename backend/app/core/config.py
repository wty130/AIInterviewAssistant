from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AI Interview API"
    app_env: str = "development"
    log_level: str = "INFO"
    frontend_origin: str = "http://127.0.0.1:5173"
    frontend_extra_origins: str = "http://localhost:5173,http://127.0.0.1:4173,http://localhost:4173"
    max_upload_size_mb: int = Field(default=10, ge=1)
    dashscope_api_key: str = ""
    dashscope_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    dashscope_model: str = "qwen-plus"
    dashscope_fallback_models: str = ""
    dashscope_embedding_model: str = "text-embedding-v3"
    dashscope_enable_thinking: bool = False
    embedding_provider: str = "local"
    local_embedding_model: str = "BAAI/bge-small-zh-v1.5"
    vector_store_backend: str = "lancedb"
    lancedb_table_name: str = "document_chunks"
    use_pgvector: bool = False
    rag_min_vector_score: float = Field(default=0.5, ge=0.0, le=1.0)
    rag_min_vector_only_score: float = Field(default=0.55, ge=0.0, le=1.0)
    ai_request_timeout_seconds: int = Field(default=60, ge=5)
    ai_local_fallback_enabled: bool = True
    database_url: str = "postgresql://postgres:postgres@localhost:5432/ai_interview"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def is_development(self) -> bool:
        return self.app_env.lower() in {"development", "local", "test"}

    @property
    def local_ai_fallback_active(self) -> bool:
        """Answer with simplified local results when the AI model fails; development only."""
        return self.ai_local_fallback_enabled and self.is_development

    @property
    def project_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    @property
    def storage_dir(self) -> Path:
        return self.project_root / "storage"

    @property
    def resume_storage_dir(self) -> Path:
        return self.storage_dir / "resumes"

    @property
    def knowledge_storage_dir(self) -> Path:
        return self.storage_dir / "knowledge"

    @property
    def lancedb_dir(self) -> Path:
        return self.storage_dir / "lancedb"

    @property
    def local_embedding_cache_dir(self) -> Path:
        return self.storage_dir / "models"

    @property
    def resume_records_path(self) -> Path:
        return self.storage_dir / "resume_records.json"

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def frontend_origins(self) -> list[str]:
        extra_origins = {
            origin.strip()
            for origin in self.frontend_extra_origins.split(",")
            if origin.strip()
        }
        origins = {self.frontend_origin, *extra_origins}
        return sorted(origins)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
