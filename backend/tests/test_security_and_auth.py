from types import SimpleNamespace
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

from backend.app.config import settings
from backend.app.core.security import (
    decrypt_secret,
    encrypt_secret,
    generate_oauth_state,
    generate_pkce_pair,
    hash_session_token,
    resolve_user_role_and_status,
    sign_oauth_context,
    verify_csrf_origin,
    verify_oauth_context,
)


def test_fernet_encrypt_decrypt_roundtrip(monkeypatch):
    key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", key)

    plaintext = '{"cookie": "__Secure-3PAPISID=abc123; SAPISID=xyz"}'
    encrypted = encrypt_secret(plaintext)
    assert encrypted is not None
    assert encrypted != plaintext
    assert decrypt_secret(encrypted) == plaintext

    assert encrypt_secret(None) is None
    assert encrypt_secret("") is None
    assert decrypt_secret(None) is None

    # Chave diferente deve falhar de forma explícita
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode("utf-8"))
    with pytest.raises(ValueError):
        decrypt_secret(encrypted)


def test_session_token_hashing():
    raw = "my_secret_session_token_value"
    h1 = hash_session_token(raw)
    h2 = hash_session_token(raw)
    assert h1 == h2
    assert h1 != raw
    assert len(h1) == 64


def test_pkce_and_oauth_context_roundtrip(monkeypatch):
    monkeypatch.setattr(settings, "SESSION_SECRET", "super-test-session-secret")
    state = generate_oauth_state()
    verifier, challenge = generate_pkce_pair()

    assert len(verifier) >= 43
    assert challenge != verifier
    assert "=" not in challenge

    cookie_val = sign_oauth_context(state, verifier)
    assert verify_oauth_context(cookie_val, state) == verifier

    with pytest.raises(HTTPException) as exc:
        verify_oauth_context(cookie_val, "wrong_state")
    assert exc.value.status_code == 400


def test_csrf_origin_validation(monkeypatch):
    monkeypatch.setattr(settings, "APP_BASE_URL", "https://syncify.vercel.app")

    allowed_req = SimpleNamespace(
        method="POST",
        headers={"origin": "https://syncify.vercel.app"},
        cookies={"syncify_session": "abc"},
    )
    verify_csrf_origin(allowed_req)

    evil_req = SimpleNamespace(
        method="POST",
        headers={"origin": "https://evil.example.com"},
        cookies={"syncify_session": "abc"},
    )
    with pytest.raises(HTTPException) as exc:
        verify_csrf_origin(evil_req)
    assert exc.value.status_code == 403

    get_req = SimpleNamespace(
        method="GET",
        headers={"origin": "https://evil.example.com"},
        cookies={},
    )
    verify_csrf_origin(get_req)


def test_resolve_user_role_and_status(monkeypatch):
    monkeypatch.setattr(settings, "ADMIN_SPOTIFY_ID", "admin_sp_id")
    monkeypatch.setattr(settings, "ADMIN_SPOTIFY_EMAIL", "admin@example.com")

    # Admin por ID ou email entra sempre como admin + approved
    assert resolve_user_role_and_status("admin_sp_id", None, None, None, True) == ("admin", "approved")
    assert resolve_user_role_and_status("other_id", "ADMIN@example.com", None, None, True) == ("admin", "approved")

    # Novo usuário em modo aberto -> approved
    assert resolve_user_role_and_status("friend_1", "f1@example.com", None, None, False) == ("member", "approved")

    # Novo usuário em modo privado -> pending
    assert resolve_user_role_and_status("friend_2", "f2@example.com", None, None, True) == ("member", "pending")

    # Usuário já revogado permanece revogado mesmo em modo aberto
    assert resolve_user_role_and_status("friend_3", "f3@example.com", "member", "revoked", False) == ("member", "revoked")
