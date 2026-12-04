import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

try:
    from pydantic_settings import BaseSettings

    class Settings(BaseSettings):
        PORT: int = int(os.getenv("PORT", 8000))
        HOST: str = os.getenv("HOST", "0.0.0.0")
        DEBUG: bool = os.getenv("DEBUG", "false").lower() in ("true", "1")

        DATA_DIR: str = os.getenv("DATA_DIR", str(BASE_DIR / "data"))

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

        class Config:
            env_file = ".env"
            extra = "ignore"

    settings = Settings()

except ImportError:
    class FallbackSettings:
        PORT: int = int(os.getenv("PORT", 8000))
        HOST: str = os.getenv("HOST", "0.0.0.0")
        DEBUG: bool = os.getenv("DEBUG", "false").lower() in ("true", "1")

        DATA_DIR: str = os.getenv("DATA_DIR", str(BASE_DIR / "data"))

        SPOTIFY_CLIENT_ID: str = os.getenv("SPOTIFY_CLIENT_ID", "")
        SPOTIFY_CLIENT_SECRET: str = os.getenv("SPOTIFY_CLIENT_SECRET", "")
        SPOTIFY_REDIRECT_URI: str = os.getenv("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8000/api/auth/spotify/callback")

        YTM_CLIENT_ID: str = os.getenv("YTM_CLIENT_ID", "")
        YTM_CLIENT_SECRET: str = os.getenv("YTM_CLIENT_SECRET", "")

        MAX_DURATION_DIFF: int = int(os.getenv("MAX_DURATION_DIFF", 3))
        MIN_ARTIST_SIMILARITY: float = float(os.getenv("MIN_ARTIST_SIMILARITY", 85.0))
        MIN_TITLE_SIMILARITY: float = float(os.getenv("MIN_TITLE_SIMILARITY", 88.0))

    settings = FallbackSettings()

# Garantir existência do diretório de dados
os.makedirs(settings.DATA_DIR, exist_ok=True)
