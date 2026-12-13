import os
from typing import List, Optional
from pydantic import ConfigDict
from pydantic_settings import BaseSettings


def normalize_async_database_url(url: str) -> str:
    """Converte URLs postgres:// ou postgresql:// para o dialeto postgresql+asyncpg://."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("postgres://"):
        return "postgresql+asyncpg://" + cleaned[len("postgres://"):]
    if cleaned.startswith("postgresql://"):
        return "postgresql+asyncpg://" + cleaned[len("postgresql://"):]
    return cleaned


class Settings(BaseSettings):
    PORT: int = int(os.getenv("PORT", 8000))
    HOST: str = os.getenv("HOST", "0.0.0.0")
    DEBUG: bool = os.getenv("DEBUG", "false").lower() in ("true", "1")

    # Banco de Dados (Supabase PostgreSQL)
    DATABASE_URL: str = os.getenv("DATABASE_URL", "")

    # Segurança & Sessões
    ENCRYPTION_KEY: str = os.getenv("ENCRYPTION_KEY", "")
    SESSION_SECRET: str = os.getenv("SESSION_SECRET", "")
    CRON_SECRET: str = os.getenv("CRON_SECRET", "")
    APP_BASE_URL: str = os.getenv("APP_BASE_URL", "http://localhost:8000")
    COOKIE_SECURE: Optional[bool] = None

    # Administrador Principal
    ADMIN_SPOTIFY_ID: str = os.getenv("ADMIN_SPOTIFY_ID", "")
    ADMIN_SPOTIFY_EMAIL: str = os.getenv("ADMIN_SPOTIFY_EMAIL", "")

    # Spotify credentials
    SPOTIFY_CLIENT_ID: str = os.getenv("SPOTIFY_CLIENT_ID", "")
    SPOTIFY_CLIENT_SECRET: str = os.getenv("SPOTIFY_CLIENT_SECRET", "")
    SPOTIFY_REDIRECT_URI: str = os.getenv("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8000/api/auth/spotify/callback")

    # YouTube Music OAuth credentials (TV and Limited Input Devices flow)
    YTM_CLIENT_ID: str = os.getenv("YTM_CLIENT_ID", "")
    YTM_CLIENT_SECRET: str = os.getenv("YTM_CLIENT_SECRET", "")

    # Sync & Matching rules
    MAX_DURATION_DIFF: int = int(os.getenv("MAX_DURATION_DIFF", 3))
    MIN_ARTIST_SIMILARITY: float = float(os.getenv("MIN_ARTIST_SIMILARITY", 85.0))
    MIN_TITLE_SIMILARITY: float = float(os.getenv("MIN_TITLE_SIMILARITY", 88.0))

    model_config = ConfigDict(env_file=".env", extra="ignore")

    @property
    def async_database_url(self) -> str:
        return normalize_async_database_url(self.DATABASE_URL)

    @property
    def cookie_secure(self) -> bool:
        if self.COOKIE_SECURE is not None:
            return bool(self.COOKIE_SECURE)
        return self.APP_BASE_URL.lower().startswith("https://") or os.getenv("VERCEL") == "1"

    @property
    def allowed_origins(self) -> List[str]:
        origins = []
        base = (self.APP_BASE_URL or "").strip().rstrip("/")
        if base:
            origins.append(base)
        # Conveniência em desenvolvimento local
        if base.startswith("http://localhost") or base.startswith("http://127.0.0.1") or not base:
            for local_origin in (
                "http://localhost:8000",
                "http://127.0.0.1:8000",
                "http://localhost:3000",
                "http://127.0.0.1:3000",
            ):
                if local_origin not in origins:
                    origins.append(local_origin)
        vercel_url = os.getenv("VERCEL_URL", "").strip()
        if vercel_url:
            preview_origin = f"https://{vercel_url}".rstrip("/")
            if preview_origin not in origins:
                origins.append(preview_origin)
        return origins


settings = Settings()
