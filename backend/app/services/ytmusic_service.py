import asyncio
import json
import re
import shlex
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.future import select

from backend.app.config import settings
from backend.app.core.security import decrypt_secret, encrypt_secret
from backend.app.database import AsyncSessionLocal
from backend.app.models.credentials import PlatformCredential
from backend.app.schemas.playlist import TrackItem

GOOGLE_DEVICE_CODE_URL = "https://oauth2.googleapis.com/device/code"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"


def parse_duration_to_ms(duration_val: Any) -> int:
    """Converte duração do YouTube Music (string '3:45', '1:20:15' ou inteiro em segundos) para milissegundos."""
    if isinstance(duration_val, (int, float)):
        return int(duration_val * 1000)
    if not duration_val or not isinstance(duration_val, str):
        return 0
    parts = duration_val.strip().split(":")
    try:
        if len(parts) == 2:
            minutes, seconds = map(int, parts)
            return (minutes * 60 + seconds) * 1000
        if len(parts) == 3:
            hours, minutes, seconds = map(int, parts)
            return (hours * 3600 + minutes * 60 + seconds) * 1000
    except ValueError:
        return 0
    return 0


def parse_iso8601_duration(duration_str: str) -> int:
    """Converte duração ISO 8601 do YouTube Data API (ex: PT3M45S, PT1H2M10S) para milissegundos."""
    if not duration_str or not isinstance(duration_str, str):
        return 0
    pattern = r"P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?"
    match = re.match(pattern, duration_str)
    if not match:
        return 0
    days = int(match.group(1) or 0)
    hours = int(match.group(2) or 0)
    minutes = int(match.group(3) or 0)
    seconds = int(match.group(4) or 0)
    total_seconds = days * 86400 + hours * 3600 + minutes * 60 + seconds
    return total_seconds * 1000


def extract_headers_and_cookie(raw: str) -> Dict[str, str]:
    """Extrai cabeçalhos e cookies de cURL, formato texto de rede ou string direta de cookie."""
    raw = raw.strip()
    headers: Dict[str, str] = {}

    if raw.startswith("{") and raw.endswith("}"):
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return {k.lower(): str(v) for k, v in data.items()}
        except Exception:
            pass

    if "curl" in raw.lower()[:50]:
        clean_curl = raw.replace("$'", "'").replace('$"', '"')
        tokens = []
        try:
            tokens = shlex.split(clean_curl)
        except Exception:
            pass

        if tokens:
            for i in range(len(tokens)):
                tok = tokens[i].lower()
                if tok in ("-h", "--header") and i + 1 < len(tokens):
                    val = tokens[i + 1]
                    if ":" in val:
                        k, v = val.split(":", 1)
                        headers[k.strip().lower()] = v.strip()
                elif tok in ("-b", "--cookie") and i + 1 < len(tokens):
                    headers["cookie"] = tokens[i + 1].strip()

        if "cookie" not in headers:
            cookie_match = re.search(r'(?:-b|--cookie)\s+(?:\$)?[\'"]([^\'\"\r\n]+)[\'"]', raw, re.IGNORECASE)
            if cookie_match:
                headers["cookie"] = cookie_match.group(1).strip()

        for h in re.findall(r'(?:-H|--header)\s+(?:\$)?[\'"]([^\'\"\r\n]+)[\'"]', raw, re.IGNORECASE):
            if ":" in h:
                k, v = h.split(":", 1)
                headers.setdefault(k.strip().lower(), v.strip())

        if "cookie" in headers:
            return headers

    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith(":"):
            line = line[1:]

        if ":" in line:
            k, v = line.split(":", 1)
            k = k.strip().lower()
            v = v.strip()
            if not v and i + 1 < len(lines):
                v = lines[i + 1].strip()
                i += 1
            headers[k] = v
            i += 1
        elif i + 1 < len(lines):
            k = line.strip().rstrip(":").lower()
            v = lines[i + 1].strip()
            headers[k] = v
            i += 2
        else:
            i += 1

    if "cookie" not in headers or not headers["cookie"]:
        if any(term in raw for term in ("__Secure-3PAPISID", "SAPISID", "VISITOR_INFO1_LIVE", "SID=")):
            cookie_match = re.search(r"cookie:\s*([^\r\n]+)", raw, re.IGNORECASE)
            if cookie_match:
                headers["cookie"] = cookie_match.group(1).strip()
            else:
                headers["cookie"] = raw

    return headers


def _response_is_logged_in(raw: Dict[str, Any]) -> Optional[bool]:
    """Verifica no responseContext do InnerTube se o usuário está autenticado."""
    if not isinstance(raw, dict):
        return None
    tracking = raw.get("responseContext", {}).get("serviceTrackingParams", [])
    for service in tracking:
        for param in service.get("params", []):
            key = param.get("key")
            val = param.get("value")
            if key in ("logged_in", "yt_li"):
                if str(val) == "1":
                    return True
                if str(val) == "0":
                    return False
    return None


class YTMusicService:
    def __init__(self):
        self._public_ytmusic = None
        # Cache isolado por user_id: {user_id: (timestamp, status_dict)}
        self._auth_cache: Dict[int, Tuple[float, Dict[str, Any]]] = {}

    def invalidate_auth_cache(self, user_id: int):
        """Limpa o cache de status de autenticação do YouTube Music para um usuário."""
        self._auth_cache.pop(user_id, None)

    async def _load_user_credential(self, user_id: int) -> Tuple[Optional[str], Optional[Dict[str, Any]], Optional[str]]:
        """Carrega e descriptografa a credencial do YTM no PostgreSQL (sem arquivos locais)."""
        async with AsyncSessionLocal() as session:
            stmt = select(PlatformCredential).where(
                PlatformCredential.user_id == user_id,
                PlatformCredential.service == "ytmusic",
            )
            result = await session.execute(stmt)
            cred = result.scalar_one_or_none()
            if not cred:
                return None, None, None

            raw_dict = None
            if cred.raw_data_enc:
                raw_json = decrypt_secret(cred.raw_data_enc)
                if raw_json:
                    raw_dict = json.loads(raw_json)
            refresh_token = decrypt_secret(cred.refresh_token_enc) if cred.refresh_token_enc else None
            return cred.auth_type, raw_dict, refresh_token

    async def get_auth_mode(self, user_id: int) -> Optional[str]:
        """Identifica o modo de autenticação ativo do usuário: 'headers', 'oauth' ou None."""
        auth_type, raw_dict, _ = await self._load_user_credential(user_id)
        if not auth_type or not raw_dict:
            return None
        return auth_type

    async def get_valid_oauth_token(self, user_id: int) -> str:
        """Obtém um token de acesso OAuth válido para user_id, renovando se expirado."""
        auth_type, token_data, refresh_token = await self._load_user_credential(user_id)
        if auth_type != "oauth" or not token_data:
            raise ValueError("Credenciais OAuth do YouTube Music não encontradas.")

        expires_at = token_data.get("expires_at", 0)
        if time.time() > (expires_at - 120):
            return await self.refresh_oauth_token(user_id, refresh_token or token_data.get("refresh_token"))

        return token_data.get("access_token", "")

    async def refresh_oauth_token(self, user_id: int, refresh_token: Optional[str] = None) -> str:
        """Renova o token OAuth do Google para user_id e salva criptografado no Postgres."""
        client_id = settings.YTM_CLIENT_ID
        client_secret = settings.YTM_CLIENT_SECRET
        if not client_id or not client_secret:
            raise ValueError("YTM_CLIENT_ID e YTM_CLIENT_SECRET devem estar configurados para renovar o token.")

        if not refresh_token:
            _, token_data, stored_refresh = await self._load_user_credential(user_id)
            refresh_token = stored_refresh or (token_data.get("refresh_token") if token_data else None)

        if not refresh_token:
            raise ValueError("Refresh token do Google não encontrado. Por favor, reconecte o YouTube Music.")

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            resp.raise_for_status()
            new_data = resp.json()

        access_token = new_data["access_token"]
        expires_in = new_data.get("expires_in", 3600)
        expires_at = int(time.time()) + expires_in

        oauth_content = {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": new_data.get("token_type", "Bearer"),
            "expires_in": expires_in,
            "scope": "https://www.googleapis.com/auth/youtube",
            "expires_at": expires_at,
        }

        async with AsyncSessionLocal() as session:
            stmt = select(PlatformCredential).where(
                PlatformCredential.user_id == user_id,
                PlatformCredential.service == "ytmusic",
            )
            result = await session.execute(stmt)
            cred = result.scalar_one_or_none()
            if cred:
                cred.access_token_enc = encrypt_secret(access_token)
                cred.raw_data_enc = encrypt_secret(json.dumps(oauth_content))
                cred.updated_at = datetime.now(timezone.utc)
                await session.commit()

        self.invalidate_auth_cache(user_id)
        return access_token

    async def _yt_api_request(
        self,
        user_id: int,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        json_data: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Executa requisição autenticada à YouTube Data API v3 em nome de user_id."""
        token = await self.get_valid_oauth_token(user_id)
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        url = f"{YOUTUBE_API_BASE}/{path.lstrip('/')}"

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.request(method, url, headers=headers, params=params, json=json_data)
            if resp.status_code == 401:
                token = await self.refresh_oauth_token(user_id)
                headers["Authorization"] = f"Bearer {token}"
                resp = await client.request(method, url, headers=headers, params=params, json=json_data)

            if resp.status_code == 403:
                try:
                    error_data = resp.json().get("error", {})
                    errors = error_data.get("errors", [])
                    reasons = [e.get("reason") for e in errors]
                    if "quotaExceeded" in reasons or "dailyLimitExceeded" in reasons:
                        raise ValueError(
                            "Cota diária da API do Google Cloud excedida (limite gratuito de 10.000 unidades atingido hoje). "
                            "Aguarde a renovação diária ou conecte via 'Cabeçalhos / Cookie'."
                        )
                except ValueError:
                    raise
                except Exception:
                    pass

            resp.raise_for_status()
            if resp.status_code == 204:
                return None
            return resp.json()

    async def get_client(self, user_id: int):
        """Instancia cliente YTMusic em memória com as credenciais descriptografadas do usuário."""
        from ytmusicapi import OAuthCredentials, YTMusic

        auth_type, raw_dict, _ = await self._load_user_credential(user_id)
        if auth_type == "headers" and isinstance(raw_dict, dict):
            clean_dict = {
                k: v
                for k, v in raw_dict.items()
                if v is not None and (k.lower() != "x-goog-visitor-id" or str(v).strip() != "")
            }
            return YTMusic(auth=clean_dict)

        if auth_type == "oauth" and isinstance(raw_dict, dict):
            oauth_creds = None
            if settings.YTM_CLIENT_ID and settings.YTM_CLIENT_SECRET:
                oauth_creds = OAuthCredentials(
                    client_id=settings.YTM_CLIENT_ID,
                    client_secret=settings.YTM_CLIENT_SECRET,
                )
            try:
                return YTMusic(auth=raw_dict, oauth_credentials=oauth_creds)
            except Exception:
                pass

        return YTMusic()

    async def verify_auth(self, user_id: int, force: bool = False) -> Dict[str, Any]:
        """Valida se as credenciais do usuário realmente mantêm sessão ativa no YouTube Music."""
        if not force and user_id in self._auth_cache:
            ts, cached = self._auth_cache[user_id]
            if (time.time() - ts) < 15.0:
                return dict(cached)

        mode = await self.get_auth_mode(user_id)
        if mode is None:
            res = {"authenticated": False, "user": None, "expired": False, "mode": None}
            self._auth_cache[user_id] = (time.time(), res)
            return dict(res)

        if mode == "headers":
            try:
                yt = await self.get_client(user_id)
            except Exception as e:
                print(f"Aviso get_client YTM headers (user={user_id}): {e}")
                return {
                    "authenticated": True,
                    "user": "Conectado",
                    "expired": False,
                    "verified": False,
                    "mode": "headers",
                }

            try:
                info = yt.get_account_info()
                if isinstance(info, dict) and info.get("accountName"):
                    res = {
                        "authenticated": True,
                        "user": info["accountName"],
                        "expired": False,
                        "verified": True,
                        "mode": "headers",
                    }
                    self._auth_cache[user_id] = (time.time(), res)
                    return dict(res)
            except Exception:
                pass

            try:
                raw = yt._send_request("browse", {"browseId": "FEmusic_liked_playlists"})
                logged_in = _response_is_logged_in(raw)
                if logged_in is False:
                    res = {
                        "authenticated": False,
                        "user": None,
                        "expired": True,
                        "verified": True,
                        "mode": "headers",
                    }
                    self._auth_cache[user_id] = (time.time(), res)
                    return dict(res)
                if logged_in is True or (isinstance(raw, dict) and ("contents" in raw or "header" in raw)):
                    res = {
                        "authenticated": True,
                        "user": "Conectado",
                        "expired": False,
                        "verified": True,
                        "mode": "headers",
                    }
                    self._auth_cache[user_id] = (time.time(), res)
                    return dict(res)
                print(f"Aviso verify_auth YTM browse indeterminado (user={user_id})")
                return {
                    "authenticated": True,
                    "user": "Conectado",
                    "expired": False,
                    "verified": False,
                    "mode": "headers",
                }
            except Exception as e:
                err_lower = str(e).lower()
                if any(k in err_lower for k in ("401", "403", "unauthorized", "must be signed in")):
                    res = {
                        "authenticated": False,
                        "user": None,
                        "expired": True,
                        "verified": True,
                        "mode": "headers",
                    }
                    self._auth_cache[user_id] = (time.time(), res)
                    return dict(res)
                print(f"Aviso verify_auth YTM headers (user={user_id}): {e}")
                return {
                    "authenticated": True,
                    "user": "Conectado",
                    "expired": False,
                    "verified": False,
                    "mode": "headers",
                }

        if mode == "oauth":
            try:
                data = await self._yt_api_request(
                    user_id, "GET", "channels", params={"part": "snippet", "mine": "true"}
                )
                title = "Conectado"
                items = data.get("items", []) if isinstance(data, dict) else []
                if items:
                    title = items[0].get("snippet", {}).get("title") or "Conectado"
                res = {
                    "authenticated": True,
                    "user": title,
                    "expired": False,
                    "verified": True,
                    "mode": "oauth",
                }
                self._auth_cache[user_id] = (time.time(), res)
                return dict(res)
            except Exception as e:
                err_lower = str(e).lower()
                is_auth_err = any(
                    k in err_lower for k in ("401", "unauthorized", "invalid_grant", "refresh", "oauth", "token")
                )
                if is_auth_err:
                    res = {
                        "authenticated": False,
                        "user": None,
                        "expired": True,
                        "verified": True,
                        "mode": "oauth",
                    }
                    self._auth_cache[user_id] = (time.time(), res)
                    return dict(res)
                print(f"Aviso verify_auth YTM oauth (user={user_id}): {e}")
                return {
                    "authenticated": True,
                    "user": "Conectado",
                    "expired": False,
                    "verified": False,
                    "mode": "oauth",
                }

        return {"authenticated": False, "user": None, "expired": False, "mode": mode}

    async def is_authenticated(self, user_id: int) -> bool:
        """Verifica se o usuário possui sessão ativa válida no YouTube Music."""
        status = await self.verify_auth(user_id)
        return bool(status.get("authenticated"))

    async def save_headers(self, user_id: int, headers_raw: str):
        """Valida em memória e salva os cabeçalhos/cookies do usuário criptografados no Postgres."""
        from ytmusicapi import YTMusic

        raw = headers_raw.strip()
        if not raw:
            raise ValueError("O texto colado está vazio.")

        parsed = extract_headers_and_cookie(raw)
        cookie_str = parsed.get("cookie", "").strip()

        if not cookie_str:
            raise ValueError(
                "Nenhum Cookie encontrado no texto colado. "
                "No Chrome, abra music.youtube.com logado -> F12 -> aba Rede (Network) -> "
                "filtro Fetch/XHR -> clique em 'Biblioteca' -> clique com o botão direito "
                "na requisição 'browse' -> Copiar -> 'Copiar como cURL' e cole aqui."
            )

        if "__secure-3papisid" not in cookie_str.lower() and "sapisid" not in cookie_str.lower():
            raise ValueError(
                "O cookie colado não contém o token de autenticação do Google (__Secure-3PAPISID ou SAPISID). "
                "Certifique-se de estar conectado com sua conta no YouTube Music (music.youtube.com)."
            )

        headers_dict = {
            "user-agent": parsed.get(
                "user-agent",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            ),
            "accept": "*/*",
            "accept-encoding": "gzip, deflate",
            "content-type": "application/json",
            "content-encoding": "gzip",
            "origin": parsed.get("origin", "https://music.youtube.com"),
            "cookie": cookie_str,
            "x-goog-authuser": parsed.get("x-goog-authuser", "0"),
            "authorization": parsed.get("authorization", "SAPISIDHASH dummy"),
        }
        if parsed.get("x-goog-visitor-id") and str(parsed["x-goog-visitor-id"]).strip():
            headers_dict["x-goog-visitor-id"] = str(parsed["x-goog-visitor-id"]).strip()

        try:
            test_ytm = YTMusic(auth=headers_dict)
            _ = test_ytm.sapisid
            if "x-goog-visitor-id" not in headers_dict:
                try:
                    vid = test_ytm.base_headers.get("X-Goog-Visitor-Id")
                    if isinstance(vid, str) and vid.strip():
                        headers_dict["x-goog-visitor-id"] = vid.strip()
                except Exception:
                    pass
        except Exception as e:
            raise ValueError(f"Cabeçalhos inválidos ou não aceitos pelo YouTube Music: {str(e)}") from e

        async with AsyncSessionLocal() as session:
            stmt = select(PlatformCredential).where(
                PlatformCredential.user_id == user_id,
                PlatformCredential.service == "ytmusic",
            )
            result = await session.execute(stmt)
            cred = result.scalar_one_or_none()
            enc_raw = encrypt_secret(json.dumps(headers_dict))
            if not cred:
                cred = PlatformCredential(
                    user_id=user_id,
                    service="ytmusic",
                    auth_type="headers",
                    raw_data_enc=enc_raw,
                )
                session.add(cred)
            else:
                cred.auth_type = "headers"
                cred.access_token_enc = None
                cred.refresh_token_enc = None
                cred.raw_data_enc = enc_raw
                cred.updated_at = datetime.now(timezone.utc)
            await session.commit()

        self.invalidate_auth_cache(user_id)

    async def start_device_flow(self) -> Dict[str, Any]:
        """Inicia o fluxo Google OAuth Device Code."""
        client_id = settings.YTM_CLIENT_ID
        if not client_id:
            raise ValueError("YTM_CLIENT_ID não configurado nas variáveis de ambiente.")

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                GOOGLE_DEVICE_CODE_URL,
                data={
                    "client_id": client_id,
                    "scope": "https://www.googleapis.com/auth/youtube",
                },
            )
            resp.raise_for_status()
            return resp.json()

    async def poll_device_flow(self, user_id: int, device_code: str) -> Dict[str, Any]:
        """Verifica autorização no Google e salva tokens OAuth criptografados para user_id."""
        client_id = settings.YTM_CLIENT_ID
        client_secret = settings.YTM_CLIENT_SECRET

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "device_code": device_code,
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                },
            )
            data = resp.json()
            if "access_token" in data:
                expires_in = data.get("expires_in", 3600)
                oauth_content = {
                    "access_token": data["access_token"],
                    "refresh_token": data.get("refresh_token"),
                    "token_type": data.get("token_type", "Bearer"),
                    "expires_in": expires_in,
                    "scope": "https://www.googleapis.com/auth/youtube",
                    "expires_at": int(time.time()) + expires_in,
                }

                async with AsyncSessionLocal() as session:
                    stmt = select(PlatformCredential).where(
                        PlatformCredential.user_id == user_id,
                        PlatformCredential.service == "ytmusic",
                    )
                    result = await session.execute(stmt)
                    cred = result.scalar_one_or_none()
                    if not cred:
                        cred = PlatformCredential(
                            user_id=user_id,
                            service="ytmusic",
                            auth_type="oauth",
                            access_token_enc=encrypt_secret(data["access_token"]),
                            refresh_token_enc=encrypt_secret(data.get("refresh_token")),
                            raw_data_enc=encrypt_secret(json.dumps(oauth_content)),
                        )
                        session.add(cred)
                    else:
                        cred.auth_type = "oauth"
                        cred.access_token_enc = encrypt_secret(data["access_token"])
                        if data.get("refresh_token"):
                            cred.refresh_token_enc = encrypt_secret(data.get("refresh_token"))
                        cred.raw_data_enc = encrypt_secret(json.dumps(oauth_content))
                        cred.updated_at = datetime.now(timezone.utc)
                    await session.commit()

                self.invalidate_auth_cache(user_id)

            return data

    async def get_user_playlists(self, user_id: int) -> List[Dict[str, Any]]:
        """Retorna playlists da biblioteca do usuário."""
        mode = await self.get_auth_mode(user_id)
        if mode is None:
            raise PermissionError("YouTube Music não conectado.")

        if mode == "headers":
            auth = await self.verify_auth(user_id)
            if not auth.get("authenticated"):
                raise PermissionError(
                    "Sessão do YouTube Music expirada ou não autenticada. Reconecte o YouTube Music."
                )
            yt = await self.get_client(user_id)
            playlists_raw = yt.get_library_playlists(limit=100)
            playlists = []
            for p in playlists_raw:
                playlists.append({
                    "id": p["playlistId"],
                    "name": p["title"],
                    "track_count": p.get("count", 0),
                    "image_url": p.get("thumbnails", [{}])[-1].get("url") if p.get("thumbnails") else None,
                    "external_url": f"https://music.youtube.com/playlist?list={p['playlistId']}",
                })
            return playlists

        playlists = []
        page_token = None
        while True:
            params: Dict[str, Any] = {
                "mine": "true",
                "part": "snippet,contentDetails",
                "maxResults": 50,
            }
            if page_token:
                params["pageToken"] = page_token

            data = await self._yt_api_request(user_id, "GET", "playlists", params=params)
            for item in data.get("items", []):
                snippet = item.get("snippet", {})
                content_details = item.get("contentDetails", {})
                thumbnails = snippet.get("thumbnails", {})
                thumb_url = (
                    thumbnails.get("high", {}).get("url")
                    or thumbnails.get("medium", {}).get("url")
                    or thumbnails.get("default", {}).get("url")
                )
                playlists.append({
                    "id": item["id"],
                    "name": snippet.get("title", "Sem título"),
                    "track_count": int(content_details.get("itemCount", 0)),
                    "image_url": thumb_url,
                    "external_url": f"https://music.youtube.com/playlist?list={item['id']}",
                })

            page_token = data.get("nextPageToken")
            if not page_token:
                break

        return playlists

    async def playlist_exists(self, user_id: int, playlist_id: str) -> Optional[bool]:
        """Verifica se a playlist existe no YouTube Music (True=existe, False=excluída, None=indeterminado)."""
        if playlist_id == "LM":
            return True
        mode = await self.get_auth_mode(user_id)
        if mode is None:
            return None
        try:
            if mode == "headers":
                auth = await self.verify_auth(user_id)
                if not auth.get("authenticated"):
                    return None
                yt = await self.get_client(user_id)
                browse_id = playlist_id if playlist_id.startswith("VL") else f"VL{playlist_id}"
                raw = yt._send_request("browse", {"browseId": browse_id})
                logged_in = _response_is_logged_in(raw)
                if logged_in is False:
                    self.invalidate_auth_cache(user_id)
                    return None
                if "contents" in raw or "header" in raw:
                    return True
                if logged_in is True:
                    return False
                return None
            if mode == "oauth":
                data = await self._yt_api_request(
                    user_id, "GET", "playlists", params={"part": "id", "id": playlist_id}
                )
                return bool(data.get("items"))
        except Exception as e:
            err_lower = str(e).lower()
            if any(k in err_lower for k in ("401", "403", "unauthorized", "must be signed in")):
                self.invalidate_auth_cache(user_id)
                return None
            if "404" in err_lower:
                return False
            return None
        return None

    async def get_playlist_tracks(self, user_id: int, playlist_id: str) -> List[TrackItem]:
        """Retorna faixas de uma playlist do YouTube Music."""
        mode = await self.get_auth_mode(user_id)
        if mode is None:
            raise PermissionError("YouTube Music não conectado.")

        if mode == "headers":
            yt = await self.get_client(user_id)
            playlist = yt.get_playlist(playlist_id, limit=None)
            tracks = []
            for t in playlist.get("tracks", []):
                if not t.get("videoId"):
                    continue
                artists = ", ".join([a["name"] for a in t.get("artists", [])]) if t.get("artists") else "Desconhecido"
                album = t.get("album", {}).get("name", "") if t.get("album") else ""
                dur_ms = parse_duration_to_ms(t.get("duration") or t.get("duration_seconds", 0))
                dur_str = f"{dur_ms // 60000}:{(dur_ms % 60000) // 1000:02d}"
                image_url = t.get("thumbnails", [{}])[-1].get("url") if t.get("thumbnails") else None

                tracks.append(TrackItem(
                    id=t["videoId"],
                    title=t["title"],
                    artist=artists,
                    album=album,
                    duration_ms=dur_ms,
                    duration_str=dur_str,
                    preview_url=None,
                    image_url=image_url,
                    external_url=f"https://music.youtube.com/watch?v={t['videoId']}",
                ))
            return tracks

        items = []
        page_token = None
        while len(items) < 300:
            params: Dict[str, Any] = {
                "playlistId": playlist_id,
                "part": "snippet,contentDetails",
                "maxResults": 50,
            }
            if page_token:
                params["pageToken"] = page_token

            data = await self._yt_api_request(user_id, "GET", "playlistItems", params=params)
            batch = data.get("items", [])
            if not batch:
                break
            items.extend(batch)
            page_token = data.get("nextPageToken")
            if not page_token:
                break

        video_ids = [
            it.get("snippet", {}).get("resourceId", {}).get("videoId")
            for it in items
            if it.get("snippet", {}).get("resourceId", {}).get("videoId")
        ]

        video_meta: Dict[str, Any] = {}
        for i in range(0, len(video_ids), 50):
            chunk = video_ids[i:i + 50]
            v_data = await self._yt_api_request(
                user_id, "GET", "videos", params={"id": ",".join(chunk), "part": "snippet,contentDetails"}
            )
            for v in v_data.get("items", []):
                video_meta[v["id"]] = v

        tracks = []
        for it in items:
            vid = it.get("snippet", {}).get("resourceId", {}).get("videoId")
            if not vid:
                continue
            v = video_meta.get(vid)
            title = it.get("snippet", {}).get("title", "")
            artist = it.get("snippet", {}).get("videoOwnerChannelTitle", "")
            dur_ms = 0
            image_url = None

            if v:
                dur_ms = parse_iso8601_duration(v.get("contentDetails", {}).get("duration", ""))
                if not artist or artist == "YouTube":
                    artist = v.get("snippet", {}).get("channelTitle", "")
                thumbnails = v.get("snippet", {}).get("thumbnails", {})
                image_url = (
                    thumbnails.get("high", {}).get("url")
                    or thumbnails.get("medium", {}).get("url")
                    or thumbnails.get("default", {}).get("url")
                )

            artist = artist.removesuffix(" - Topic") if artist else "Desconhecido"
            dur_str = f"{dur_ms // 60000}:{(dur_ms % 60000) // 1000:02d}"

            tracks.append(TrackItem(
                id=vid,
                title=title,
                artist=artist,
                album="",
                duration_ms=dur_ms,
                duration_str=dur_str,
                preview_url=None,
                image_url=image_url,
                external_url=f"https://music.youtube.com/watch?v={vid}",
            ))

        return tracks

    async def get_liked_songs(self, user_id: int) -> List[TrackItem]:
        """Retorna músicas curtidas (Liked Music - LM) do YouTube Music."""
        mode = await self.get_auth_mode(user_id)
        if mode is None:
            raise PermissionError("YouTube Music não conectado.")

        if mode == "headers":
            yt = await self.get_client(user_id)
            liked = yt.get_liked_songs(limit=None)
            tracks = []
            for t in liked.get("tracks", []):
                if not t.get("videoId"):
                    continue
                artists = ", ".join([a["name"] for a in t.get("artists", [])]) if t.get("artists") else "Desconhecido"
                album = t.get("album", {}).get("name", "") if t.get("album") else ""
                dur_ms = parse_duration_to_ms(t.get("duration") or t.get("duration_seconds", 0))
                dur_str = f"{dur_ms // 60000}:{(dur_ms % 60000) // 1000:02d}"
                image_url = t.get("thumbnails", [{}])[-1].get("url") if t.get("thumbnails") else None

                tracks.append(TrackItem(
                    id=t["videoId"],
                    title=t["title"],
                    artist=artists,
                    album=album,
                    duration_ms=dur_ms,
                    duration_str=dur_str,
                    preview_url=None,
                    image_url=image_url,
                    external_url=f"https://music.youtube.com/watch?v={t['videoId']}",
                ))
            return tracks

        try:
            return await self.get_playlist_tracks(user_id, "LM")
        except Exception as e:
            print(f"Aviso ao consultar playlist LM: {e}. Tentando playlist LL...")
            return await self.get_playlist_tracks(user_id, "LL")

    async def create_playlist(self, user_id: int, title: str, description: str = "") -> str:
        """Cria uma nova playlist no YouTube Music para user_id."""
        mode = await self.get_auth_mode(user_id)
        if mode is None:
            raise PermissionError("YouTube Music não conectado.")

        if mode == "headers":
            yt = await self.get_client(user_id)
            return yt.create_playlist(title, description)

        payload = {
            "snippet": {"title": title, "description": description},
            "status": {"privacyStatus": "private"},
        }
        res = await self._yt_api_request(user_id, "POST", "playlists?part=snippet,status", json_data=payload)
        return res["id"]

    async def add_tracks_to_playlist(self, user_id: int, playlist_id: str, video_ids: List[str]):
        """Adiciona faixas a uma playlist do YouTube Music."""
        if not video_ids or playlist_id in ("LM", "LL"):
            return

        mode = await self.get_auth_mode(user_id)
        if mode is None:
            raise PermissionError("YouTube Music não conectado.")

        if mode == "headers":
            yt = await self.get_client(user_id)
            chunk_size = 50
            for i in range(0, len(video_ids), chunk_size):
                chunk = video_ids[i:i + chunk_size]
                try:
                    yt.add_playlist_items(playlist_id, chunk, duplicates=True)
                except Exception as e:
                    print(f"Aviso ao adicionar lote {i}-{i + chunk_size} na playlist {playlist_id}: {e}")
            return

        sem = asyncio.Semaphore(5)

        async def add_one(vid: str):
            async with sem:
                payload = {
                    "snippet": {
                        "playlistId": playlist_id,
                        "resourceId": {"kind": "youtube#video", "videoId": vid},
                    }
                }
                try:
                    await self._yt_api_request(user_id, "POST", "playlistItems?part=snippet", json_data=payload)
                except Exception as e:
                    print(f"Aviso ao adicionar vídeo {vid} à playlist {playlist_id}: {e}")

        await asyncio.gather(*[add_one(vid) for vid in video_ids])

    async def remove_tracks_from_playlist(self, user_id: int, playlist_id: str, track_items: List[Any]):
        """Remove faixas de uma playlist do YouTube Music."""
        if not track_items or playlist_id in ("LM", "LL"):
            return

        mode = await self.get_auth_mode(user_id)
        if mode is None:
            raise PermissionError("YouTube Music não conectado.")

        target_vids = set()
        for t in track_items:
            if isinstance(t, str):
                target_vids.add(t)
            elif isinstance(t, dict):
                vid = t.get("videoId") or t.get("id")
                if vid:
                    target_vids.add(vid)

        if not target_vids:
            return

        if mode == "headers":
            yt = await self.get_client(user_id)
            try:
                pl_data = yt.get_playlist(playlist_id, limit=None)
                tracks_to_remove = [
                    track
                    for track in pl_data.get("tracks", [])
                    if track.get("videoId") in target_vids and track.get("setVideoId")
                ]
                if tracks_to_remove:
                    yt.remove_playlist_items(playlist_id, tracks_to_remove)
            except Exception as e:
                print(f"Erro ao remover faixas no modo headers da playlist {playlist_id}: {e}")
            return

        page_token = None
        while True:
            params: Dict[str, Any] = {
                "playlistId": playlist_id,
                "part": "snippet",
                "maxResults": 50,
            }
            if page_token:
                params["pageToken"] = page_token

            data = await self._yt_api_request(user_id, "GET", "playlistItems", params=params)
            for it in data.get("items", []):
                vid = it.get("snippet", {}).get("resourceId", {}).get("videoId")
                if vid in target_vids:
                    item_id = it["id"]
                    try:
                        await self._yt_api_request(user_id, "DELETE", "playlistItems", params={"id": item_id})
                    except Exception as e:
                        print(f"Erro ao remover item {item_id} (vídeo {vid}): {e}")

            page_token = data.get("nextPageToken")
            if not page_token:
                break

    async def search_songs(self, query: str, limit: int = 10) -> List[TrackItem]:
        """Pesquisa faixas oficiais no catálogo público de áudio do YouTube Music (filter='songs')."""
        if self._public_ytmusic is None:
            from ytmusicapi import YTMusic
            self._public_ytmusic = YTMusic()
        results = self._public_ytmusic.search(query, filter="songs", limit=limit)
        tracks = []
        for t in results:
            if not t.get("videoId"):
                continue
            artists = ", ".join([a["name"] for a in t.get("artists", [])]) if t.get("artists") else "Desconhecido"
            album = t.get("album", {}).get("name", "") if t.get("album") else ""
            dur_ms = parse_duration_to_ms(t.get("duration") or t.get("duration_seconds", 0))
            dur_str = f"{dur_ms // 60000}:{(dur_ms % 60000) // 1000:02d}"
            image_url = t.get("thumbnails", [{}])[-1].get("url") if t.get("thumbnails") else None

            tracks.append(TrackItem(
                id=t["videoId"],
                title=t["title"],
                artist=artists,
                album=album,
                duration_ms=dur_ms,
                duration_str=dur_str,
                preview_url=None,
                image_url=image_url,
                external_url=f"https://music.youtube.com/watch?v={t['videoId']}",
            ))
        return tracks


ytmusic_service = YTMusicService()
