from typing import Optional
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import declarative_base
from sqlalchemy.pool import NullPool
from backend.app.config import settings

Base = declarative_base()

_engine: Optional[AsyncEngine] = None
_engine_url: Optional[str] = None
_session_factory: Optional[async_sessionmaker[AsyncSession]] = None


def get_engine() -> AsyncEngine:
    """Inicializa e retorna o engine AsyncPG sob demanda (compatível com Vercel Serverless e Supavisor :6543)."""
    global _engine, _engine_url, _session_factory

    db_url = settings.async_database_url
    if not db_url:
        raise RuntimeError(
            "DATABASE_URL não configurada. Defina DATABASE_URL apontando para o PostgreSQL do Supabase."
        )

    if _engine is None or _engine_url != db_url:
        _engine = create_async_engine(
            db_url,
            echo=settings.DEBUG,
            poolclass=NullPool,
            connect_args={
                "statement_cache_size": 0,
                "prepared_statement_cache_size": 0,
            },
        )
        _engine_url = db_url
        _session_factory = async_sessionmaker(
            bind=_engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Retorna a fábrica de sessões assíncronas vinculada ao engine atual."""
    if _session_factory is None or _engine_url != settings.async_database_url:
        get_engine()
    assert _session_factory is not None
    return _session_factory


def AsyncSessionLocal() -> AsyncSession:
    """Cria uma nova AsyncSession sob demanda sem exigir DATABASE_URL no import."""
    return get_session_factory()()


async def get_db():
    """Dependência FastAPI para injeção de sessão do PostgreSQL."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
