from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: str = "development"
    app_name: str = "WMS Cloud Logging"
    app_version: str = "1.0.0"
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_db_url: str = ""
    admin_username: str = ""
    admin_password_hash: str = ""
    session_secret: str = ""
    session_expire_minutes: int = 480
    keepalive_enabled: bool = False
    keepalive_interval: int = 30
    keepalive_url: str = ""
    keepalive_timeout: float = 5
    max_batch_size: int = 100
    max_request_size_mb: int = 2
    log_level: str = "INFO"
    database_pool_size: int = 3
    max_page_size: int = 100
    log_retention_days: int = 0  # Reserved for an explicit future retention job.


@lru_cache
def get_settings() -> Settings:
    return Settings()
