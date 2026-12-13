import base64
import hashlib
import hmac
import json
import secrets
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.user import User, UserSession

SESSION_COOKIE_NAME = "syncify_session"
OAUTH_CTX_COOKIE_NAME = "syncify_oauth_ctx"
SESSION_TTL_DAYS = 30
OAUTH_CTX_TTL_SECONDS = 600


def _get_fernet() -> Fernet:
    key = (settings.ENCRYPTION_KEY or "").strip()
    if not key:
        raise RuntimeError("ENCRYPTION_KEY não configurada no ambiente.")
    return Fernet(key.encode("utf-8"))


def encrypt_secret(value: Optional[str]) -> Optional[str]:
    """Criptografa um segredo em repouso usando Fernet."""
    if value is None or value == "":
        return None
    return _get_fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: Optional[str]) -> Optional[str]:
    """Descriptografa um segredo armazenado com Fernet."""
    if token is None or token == "":
        return None
    try:
        return _get_fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Falha ao descriptografar credencial (ENCRYPTION_KEY inválida ou dado corrompido).") from exc


def hash_session_token(raw_token: str) -> str:
    """Retorna o hash SHA-256 hexadecimal do token de sessão."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_oauth_state() -> str:
    return secrets.token_urlsafe(24)


def generate_pkce_pair() -> Tuple[str, str]:
    """Gera (code_verifier, code_challenge) para OAuth 2.0 PKCE S256."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _get_signing_key() -> bytes:
    secret = (settings.SESSION_SECRET or settings.ENCRYPTION_KEY or "").strip()
    if not secret:
        raise RuntimeError("SESSION_SECRET não configurado no ambiente.")
    return secret.encode("utf-8")


def sign_oauth_context(state: str, code_verifier: str) -> str:
    """Assina payload temporário (state + PKCE verifier + exp) para cookie HttpOnly."""
    payload = {
        "state": state,
        "code_verifier": code_verifier,
        "exp": int(time.time()) + OAUTH_CTX_TTL_SECONDS,
    }
    raw_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    sig = hmac.new(_get_signing_key(), raw_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{raw_b64}.{sig}"


def verify_oauth_context(cookie_val: Optional[str], expected_state: Optional[str]) -> str:
    """Valida assinatura, expiração e state CSRF do cookie OAuth, retornando code_verifier."""
    if not cookie_val or not expected_state or "." not in cookie_val:
        raise HTTPException(status_code=400, detail="Contexto OAuth ausente ou inválido. Tente entrar novamente.")
    raw_b64, sig = cookie_val.rsplit(".", 1)
    expected_sig = hmac.new(_get_signing_key(), raw_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=400, detail="Assinatura OAuth inválida.")
    try:
        payload = json.loads(base64.urlsafe_b64decode(raw_b64.encode("ascii")).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Contexto OAuth corrompido.") from exc

    if int(payload.get("exp", 0)) < int(time.time()):
        raise HTTPException(status_code=400, detail="Sessão de login expirada. Tente novamente.")
    if not hmac.compare_digest(str(payload.get("state", "")), str(expected_state)):
        raise HTTPException(status_code=400, detail="Parâmetro state OAuth inválido (CSRF check).")
    code_verifier = payload.get("code_verifier", "")
    if not code_verifier:
        raise HTTPException(status_code=400, detail="code_verifier PKCE ausente.")
    return code_verifier


def is_admin_identity(spotify_user_id: str, email: Optional[str]) -> bool:
    """Verifica se o usuário autenticado corresponde ao administrador configurado."""
    admin_id = (settings.ADMIN_SPOTIFY_ID or "").strip()
    admin_email = (settings.ADMIN_SPOTIFY_EMAIL or "").strip().lower()
    if admin_id and spotify_user_id == admin_id:
        return True
    if admin_email and email and email.strip().lower() == admin_email:
        return True
    return False


def resolve_user_role_and_status(
    spotify_user_id: str,
    email: Optional[str],
    existing_role: Optional[str],
    existing_status: Optional[str],
    require_approval: bool,
) -> Tuple[str, str]:
    """Define role e status considerando identidade de admin, modo aberto/privado e revogação prévia."""
    if is_admin_identity(spotify_user_id, email):
        return "admin", "approved"

    if existing_role is not None and existing_status is not None:
        return existing_role, existing_status

    return "member", ("pending" if require_approval else "approved")


async def create_user_session(
    db: AsyncSession,
    user_id: int,
    user_agent: Optional[str] = None,
) -> str:
    """Cria sessão persistida no Postgres (armazenando apenas o hash SHA-256)."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_session_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(days=SESSION_TTL_DAYS)
    session_row = UserSession(
        user_id=user_id,
        token_hash=token_hash,
        user_agent=(user_agent or "")[:500] or None,
        expires_at=expires_at,
    )
    db.add(session_row)
    await db.commit()
    return raw_token


async def revoke_session_by_token(db: AsyncSession, raw_token: Optional[str]):
    """Revoga uma sessão específica a partir do token bruto do cookie."""
    if not raw_token:
        return
    token_hash = hash_session_token(raw_token)
    await db.execute(
        update(UserSession)
        .where(UserSession.token_hash == token_hash, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    await db.commit()


async def revoke_all_user_sessions(db: AsyncSession, user_id: int):
    """Revoga imediatamente todas as sessões ativas de um usuário."""
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    await db.commit()


def set_session_cookie(response: Response, raw_token: str):
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=SESSION_TTL_DAYS * 86400,
        path="/",
    )


def clear_session_cookie(response: Response):
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def verify_csrf_origin(request: Request):
    """Valida Origin/Referer em requisições mutáveis protegidas por cookie."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return

    allowed = {o.rstrip("/") for o in settings.allowed_origins if o}
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    referer = (request.headers.get("referer") or "").strip()

    if origin:
        if origin not in allowed:
            raise HTTPException(status_code=403, detail="Origem da requisição não permitida.")
        return

    if referer:
        parsed = urllib.parse.urlparse(referer)
        ref_origin = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
        if ref_origin not in allowed:
            raise HTTPException(status_code=403, detail="Origem da requisição não permitida.")
        return

    if SESSION_COOKIE_NAME in request.cookies and settings.cookie_secure:
        raise HTTPException(status_code=403, detail="Cabeçalho Origin obrigatório ausente.")


async def get_optional_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """Resolve o usuário autenticado a partir do cookie HttpOnly, ou None se deslogado."""
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        return None

    token_hash = hash_session_token(raw_token)
    now = datetime.now(timezone.utc)
    stmt = (
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
    )
    res = await db.execute(stmt)
    return res.scalar_one_or_none()


async def get_current_user(
    user: Optional[User] = Depends(get_optional_user),
) -> User:
    if not user:
        raise HTTPException(status_code=401, detail="Não autenticado.")
    return user


async def require_approved_user(
    user: User = Depends(get_current_user),
) -> User:
    if user.status == "pending":
        raise HTTPException(status_code=403, detail="pending_approval")
    if user.status == "revoked":
        raise HTTPException(status_code=403, detail="access_revoked")
    if user.status != "approved":
        raise HTTPException(status_code=403, detail="Acesso não autorizado.")
    return user


async def require_admin(
    user: User = Depends(require_approved_user),
) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Acesso restrito a administradores.")
    return user
