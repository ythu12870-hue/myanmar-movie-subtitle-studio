from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "Myanmar Movie Subtitle Studio API"
    host: str = "127.0.0.1"
    port: int = 8000
    data_dir: Path = Path("./temp")
    database_path: Path = Path("./temp/jobs.sqlite3")
    max_upload_bytes: int = 1024 * 1024 * 1024
    max_video_seconds: int = 1200
    job_ttl_seconds: int = 7200
    cleanup_interval_seconds: int = 60
    max_queued_jobs: int = 20
    rate_limit_uploads_per_hour: int = 5
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://10.65.71.140:5173,http://192.168.208.1:5173"
    ffprobe_path: str = "ffprobe"
    ffmpeg_path: str = "ffmpeg"
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def allowed_origins(self) -> list[str]:
        return [v.strip() for v in self.cors_origins.split(",") if v.strip()]

@lru_cache
def get_settings() -> Settings:
    return Settings()
