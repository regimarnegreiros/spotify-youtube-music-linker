import os
import json
import re
import time
import asyncio
import shlex
from typing import List, Dict, Any, Optional
from datetime import datetime
import httpx
from sqlalchemy.future import select
from backend.app.config import settings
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
        elif len(parts) == 3:
            hours, minutes, seconds = map(int, parts)
            return (hours * 3600 + minutes * 60 + seconds) * 1000
    except ValueError:
        return 0
    return 0

def parse_iso8601_duration(duration_str: str) -> int:
    """Converte duração ISO 8601 do YouTube Data API (ex: PT3M45S, PT1H2M10S, PT45S, PT1M) para milissegundos."""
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

    # 1. Se for JSON
    if raw.startswith("{") and raw.endswith("}"):
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return {k.lower(): str(v) for k, v in data.items()}
        except Exception:
            pass

    # 2. Se for comando cURL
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

        # Regex fallback para cURL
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

    # 3. Formato linha por linha (DevTools Headers format ou alternado chave/valor)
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

    # 4. Fallback direto se o usuário colou somente os cookies
    if "cookie" not in headers or not headers["cookie"]:
        if any(term in raw for term in ("__Secure-3PAPISID", "SAPISID", "VISITOR_INFO1_LIVE", "SID=")):
            cookie_match = re.search(r'cookie:\s*([^\r\n]+)', raw, re.IGNORECASE)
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
        self._ytmusic = None
        self._public_ytmusic = None
        self._auth_cache: Optional[Dict[str, Any]] = None
        self._auth_cache_ts: float = 0.0
        self.headers_file = os.path.join(settings.DATA_DIR, "headers.json")
        self.oauth_file = os.path.join(settings.DATA_DIR, "oauth.json")

    def invalidate_auth_cache(self):
        """Limpa o cache de status de autenticação do YouTube Music."""
        self._auth_cache = None
        self._auth_cache_ts = 0.0

    async def get_auth_mode(self) -> Optional[str]:
        """Identifica o modo de autenticação ativo: 'headers', 'oauth' ou None."""
        if os.path.exists(self.headers_file):
            return "headers"
        if os.path.exists(self.oauth_file):
            return "oauth"

        async with AsyncSessionLocal() as session:
            stmt = select(PlatformCredential).where(PlatformCredential.service == "ytmusic")
            result = await session.execute(stmt)
            cred = result.scalar_one_or_none()
            if cred and cred.raw_data:
                try:
                    data = json.loads(cred.raw_data)
                    if cred.auth_type == "headers":
                        with open(self.headers_file, "w", encoding="utf-8") as f:
                            json.dump(data, f)
                        return "headers"
                    elif cred.auth_type == "oauth":
                        with open(self.oauth_file, "w", encoding="utf-8") as f:
                            json.dump(data, f)
                        return "oauth"
                except Exception as e:
                    print(f"Erro ao recuperar credenciais do banco: {e}")
        return None

    async def get_valid_oauth_token(self) -> str:
        """Obtém um token de acesso OAuth válido, renovando automaticamente se expirado."""
        if not os.path.exists(self.oauth_file):
            await self.get_auth_mode()

        if not os.path.exists(self.oauth_file):
            raise ValueError("Credenciais OAuth do YouTube Music não encontradas.")

        with open(self.oauth_file, "r", encoding="utf-8") as f:
            token_data = json.load(f)

        expires_at = token_data.get("expires_at", 0)
        # Se expira em menos de 2 minutos ou já expirou, renovar
        if time.time() > (expires_at - 120):
            return await self.refresh_oauth_token()

        return token_data.get("access_token", "")

    async def refresh_oauth_token(self) -> str:
        """Renova o token de acesso usando o refresh_token do Google OAuth."""
        client_id = settings.YTM_CLIENT_ID
        client_secret = settings.YTM_CLIENT_SECRET
        if not client_id or not client_secret:
            raise ValueError("YTM_CLIENT_ID e YTM_CLIENT_SECRET devem estar configurados para renovar o token.")

        refresh_token = None
        if os.path.exists(self.oauth_file):
            with open(self.oauth_file, "r", encoding="utf-8") as f:
                token_data = json.load(f)
                refresh_token = token_data.get("refresh_token")

        if not refresh_token:
            async with AsyncSessionLocal() as session:
                stmt = select(PlatformCredential).where(PlatformCredential.service == "ytmusic")
                result = await session.execute(stmt)
                cred = result.scalar_one_or_none()
                if cred:
                    refresh_token = cred.refresh_token

        if not refresh_token:
            raise ValueError("Refresh token do Google não encontrado. Por favor, reconecte o YouTube Music.")

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token"
                }
            )
            resp.raise_for_status()
            new_data = resp.json()

        access_token = new_data["access_token"]
        expires_in = new_data.get("expires_in", 3600)
        expires_at = int(time.time()) + expires_in

        # Atualizar arquivo oauth.json
        oauth_content = {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": new_data.get("token_type", "Bearer"),
            "expires_in": expires_in,
            "scope": "https://www.googleapis.com/auth/youtube",
            "expires_at": expires_at
        }
        with open(self.oauth_file, "w", encoding="utf-8") as f:
            json.dump(oauth_content, f)

        # Atualizar no banco SQLite
        async with AsyncSessionLocal() as session:
            stmt = select(PlatformCredential).where(PlatformCredential.service == "ytmusic")
            result = await session.execute(stmt)
            cred = result.scalar_one_or_none()
            if cred:
                cred.access_token = access_token
                cred.raw_data = json.dumps(oauth_content)
                cred.updated_at = datetime.utcnow()
                await session.commit()

        self._ytmusic = None
        self.invalidate_auth_cache()
        return access_token

    async def _yt_api_request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        json_data: Optional[Dict[str, Any]] = None
    ) -> Any:
        """Executa uma requisição autenticada à YouTube Data API v3 com suporte a renovação de token."""
        token = await self.get_valid_oauth_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }
        url = f"{YOUTUBE_API_BASE}/{path.lstrip('/')}"

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.request(method, url, headers=headers, params=params, json=json_data)
            if resp.status_code == 401:
                # Token possivelmente revogado ou expirado no servidor; tentar refresh
                token = await self.refresh_oauth_token()
                headers["Authorization"] = f"Bearer {token}"
                resp = await client.request(method, url, headers=headers, params=params, json=json_data)

            if resp.status_code == 403:
                try:
                    error_data = resp.json().get("error", {})
                    errors = error_data.get("errors", [])
                    reasons = [e.get("reason") for e in errors]
                    if "quotaExceeded" in reasons or "dailyLimitExceeded" in reasons:
                        raise ValueError(
                            "Cota diária da API do Google Cloud excedida (limite gratuito de 10.000 unidades do Google Cloud atingido hoje). "
                            "Você pode aguardar a renovação diária do Google ou conectar via 'Cabeçalhos / Cookie' no painel para sincronização ilimitada sem restrições de cota."
                        )
                except ValueError:
                    raise
                except Exception:
                    pass

            resp.raise_for_status()
            if resp.status_code == 204:
                return None
            return resp.json()

    async def get_client(self):
        """Retorna cliente YTMusic configurado para buscas de áudio."""
        if self._ytmusic:
            return self._ytmusic

        from ytmusicapi import YTMusic, OAuthCredentials

        mode = await self.get_auth_mode()
        if mode == "headers" and os.path.exists(self.headers_file):
            self._ytmusic = YTMusic(self.headers_file)
            return self._ytmusic

        if mode == "oauth" and os.path.exists(self.oauth_file):
            oauth_creds = None
            if settings.YTM_CLIENT_ID and settings.YTM_CLIENT_SECRET:
                oauth_creds = OAuthCredentials(
                    client_id=settings.YTM_CLIENT_ID,
                    client_secret=settings.YTM_CLIENT_SECRET
                )
            try:
                self._ytmusic = YTMusic(self.oauth_file, oauth_credentials=oauth_creds)
                return self._ytmusic
            except Exception:
                pass

        # Cliente público para pesquisa de catálogo
        self._ytmusic = YTMusic()
        return self._ytmusic

    async def verify_auth(self, force: bool = False) -> Dict[str, Any]:
        """Valida se as credenciais salvas realmente mantêm sessão ativa no YouTube Music."""
        if not force and self._auth_cache is not None and (time.time() - self._auth_cache_ts) < 15.0:
            return dict(self._auth_cache)

        mode = await self.get_auth_mode()
        if mode is None:
            res = {"authenticated": False, "user": None, "expired": False, "mode": None}
            self._auth_cache = res
            self._auth_cache_ts = time.time()
            return dict(res)

        if mode == "headers":
            try:
                yt = await self.get_client()
            except Exception:
                return {"authenticated": False, "user": None, "expired": False, "mode": "headers"}

            try:
                info = yt.get_account_info()
                if isinstance(info, dict) and info.get("accountName"):
                    res = {
                        "authenticated": True,
                        "user": info["accountName"],
                        "expired": False,
                        "mode": "headers",
                    }
                    self._auth_cache = res
                    self._auth_cache_ts = time.time()
                    return dict(res)
            except Exception:
                pass

            try:
                raw = yt._send_request("browse", {"browseId": "FEmusic_liked_playlists"})
                logged_in = _response_is_logged_in(raw)
                if logged_in is True:
                    res = {"authenticated": True, "user": "Conectado", "expired": False, "mode": "headers"}
                    self._auth_cache = res
                    self._auth_cache_ts = time.time()
                    return dict(res)
                if logged_in is False:
                    res = {"authenticated": False, "user": None, "expired": True, "mode": "headers"}
                    self._auth_cache = res
                    self._auth_cache_ts = time.time()
                    return dict(res)
            except Exception as e:
                err_lower = str(e).lower()
                if any(k in err_lower for k in ("401", "403", "unauthorized", "must be signed in")):
                    res = {"authenticated": False, "user": None, "expired": True, "mode": "headers"}
                    self._auth_cache = res
                    self._auth_cache_ts = time.time()
                    return dict(res)
                return {"authenticated": False, "user": None, "expired": False, "mode": "headers"}

            return {"authenticated": False, "user": None, "expired": False, "mode": "headers"}

        if mode == "oauth":
            try:
                data = await self._yt_api_request("GET", "channels", params={"part": "snippet", "mine": "true"})
                title = "Conectado"
                items = data.get("items", []) if isinstance(data, dict) else []
                if items:
                    title = items[0].get("snippet", {}).get("title") or "Conectado"
                res = {"authenticated": True, "user": title, "expired": False, "mode": "oauth"}
                self._auth_cache = res
                self._auth_cache_ts = time.time()
                return dict(res)
            except Exception as e:
                err_lower = str(e).lower()
                is_auth_err = any(k in err_lower for k in ("401", "unauthorized", "refresh", "oauth", "token"))
                if is_auth_err:
                    res = {"authenticated": False, "user": None, "expired": True, "mode": "oauth"}
                    self._auth_cache = res
                    self._auth_cache_ts = time.time()
                    return dict(res)
                return {"authenticated": False, "user": None, "expired": False, "mode": "oauth"}

        return {"authenticated": False, "user": None, "expired": False, "mode": mode}

    async def is_authenticated(self) -> bool:
        """Verifica se há credenciais válidas e sessão ativa no YouTube Music."""
        status = await self.verify_auth()
        return bool(status.get("authenticated"))

    async def save_headers(self, headers_raw: str):
        """Processa e salva os cabeçalhos/cookies fornecidos pelo usuário."""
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
                "Certifique-se de estar conectado com sua conta no YouTube Music (music.youtube.com) "
                "antes de inspecionar a requisição."
            )

        # Montar headers.json compatível com ytmusicapi InnerTube
        headers_dict = {
            "user-agent": parsed.get("user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
            "accept": "*/*",
            "accept-encoding": "gzip, deflate",
            "content-type": "application/json",
            "content-encoding": "gzip",
            "origin": parsed.get("origin", "https://music.youtube.com"),
            "cookie": cookie_str,
            "x-goog-authuser": parsed.get("x-goog-authuser", "0"),
            "authorization": parsed.get("authorization", "SAPISIDHASH dummy")
        }

        # Salvar temporariamente para validação
        with open(self.headers_file, "w", encoding="utf-8") as f:
            json.dump(headers_dict, f, ensure_ascii=True, indent=4)

        try:
            test_ytm = YTMusic(self.headers_file)
            _ = test_ytm.sapisid
        except Exception as e:
            if os.path.exists(self.headers_file):
                os.remove(self.headers_file)
            raise ValueError(f"Cabeçalhos inválidos ou não aceitos pelo YouTube Music: {str(e)}")

        # Remover oauth.json antigo para que o modo 'headers' assuma controle total imediatamente
        if os.path.exists(self.oauth_file):
            try:
                os.remove(self.oauth_file)
            except Exception:
                pass

        self._ytmusic = None
        self.invalidate_auth_cache()

        async with AsyncSessionLocal() as session:
            stmt = select(PlatformCredential).where(PlatformCredential.service == "ytmusic")
            result = await session.execute(stmt)
            cred = result.scalar_one_or_none()
            if not cred:
                cred = PlatformCredential(
                    service="ytmusic",
                    auth_type="headers",
                    raw_data=json.dumps(headers_dict)
                )
                session.add(cred)
            else:
                cred.auth_type = "headers"
                cred.raw_data = json.dumps(headers_dict)
                cred.updated_at = datetime.utcnow()
            await session.commit()

    async def start_device_flow(self) -> Dict[str, Any]:
        """Inicia o fluxo Google OAuth Device Code."""
        client_id = settings.YTM_CLIENT_ID
        if not client_id:
            raise ValueError("YTM_CLIENT_ID não configurado nas variáveis de ambiente.")

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                GOOGLE_DEVICE_CODE_URL,
                data={
                    "client_id": client_id,
                    "scope": "https://www.googleapis.com/auth/youtube",
                }
            )
            resp.raise_for_status()
            return resp.json()

    async def poll_device_flow(self, device_code: str) -> Dict[str, Any]:
        """Verifica se o usuário já autorizou o dispositivo em google.com/device."""
        client_id = settings.YTM_CLIENT_ID
        client_secret = settings.YTM_CLIENT_SECRET

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "device_code": device_code,
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                }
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
                    "expires_at": int(time.time()) + expires_in
                }
                with open(self.oauth_file, "w", encoding="utf-8") as f:
                    json.dump(oauth_content, f)
                self._ytmusic = None
                self.invalidate_auth_cache()

                async with AsyncSessionLocal() as session:
                    stmt = select(PlatformCredential).where(PlatformCredential.service == "ytmusic")
                    result = await session.execute(stmt)
                    cred = result.scalar_one_or_none()
                    if not cred:
                        cred = PlatformCredential(
                            service="ytmusic",
                            auth_type="oauth",
                            access_token=data["access_token"],
                            refresh_token=data.get("refresh_token"),
                            raw_data=json.dumps(oauth_content)
                        )
                        session.add(cred)
                    else:
                        cred.auth_type = "oauth"
                        cred.access_token = data["access_token"]
                        if data.get("refresh_token"):
                            cred.refresh_token = data.get("refresh_token")
                        cred.raw_data = json.dumps(oauth_content)
                        cred.updated_at = datetime.utcnow()
                    await session.commit()

            return data

    async def get_user_playlists(self) -> List[Dict[str, Any]]:
        """Retorna playlists da biblioteca do usuário."""
        mode = await self.get_auth_mode()
        if mode is None:
            raise PermissionError("YouTube Music não conectado.")

        if mode == "headers":
            auth = await self.verify_auth()
            if not auth.get("authenticated"):
                raise PermissionError(
                    "Sessão do YouTube Music expirada ou não autenticada. Reconecte o YouTube Music."
                )
            yt = await self.get_client()
            playlists_raw = yt.get_library_playlists(limit=100)
            playlists = []
            for p in playlists_raw:
                playlists.append({
                    "id": p["playlistId"],
                    "name": p["title"],
                    "track_count": p.get("count", 0),
                    "image_url": p.get("thumbnails", [{}])[-1].get("url") if p.get("thumbnails") else None,
                    "external_url": f"https://music.youtube.com/playlist?list={p['playlistId']}"
                })
            return playlists

        # Modo OAuth via YouTube Data API v3
        playlists = []
        page_token = None
        while True:
            params = {
                "mine": "true",
                "part": "snippet,contentDetails",
                "maxResults": 50
            }
            if page_token:
                params["pageToken"] = page_token

            data = await self._yt_api_request("GET", "playlists", params=params)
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
                    "external_url": f"https://music.youtube.com/playlist?list={item['id']}"
                })

            page_token = data.get("nextPageToken")
            if not page_token:
                break

        return playlists

    async def playlist_exists(self, playlist_id: str) -> Optional[bool]:
        """Verifica se a playlist existe no YouTube Music (True=existe, False=excluída, None=indeterminado)."""
        if playlist_id == "LM":
            return True
        mode = await self.get_auth_mode()
        if mode is None:
            return None
        try:
            if mode == "headers":
                auth = await self.verify_auth()
                if not auth.get("authenticated"):
                    return None
                yt = await self.get_client()
                browse_id = playlist_id if playlist_id.startswith("VL") else f"VL{playlist_id}"
                raw = yt._send_request("browse", {"browseId": browse_id})
                logged_in = _response_is_logged_in(raw)
                if logged_in is False:
                    self.invalidate_auth_cache()
                    return None
                if "contents" in raw or "header" in raw:
                    return True
                if logged_in is True:
                    return False
                return None
            elif mode == "oauth":
                data = await self._yt_api_request("GET", "playlists", params={"part": "id", "id": playlist_id})
                return bool(data.get("items"))
        except Exception as e:
            err_lower = str(e).lower()
            if any(k in err_lower for k in ("401", "403", "unauthorized", "must be signed in")):
                self.invalidate_auth_cache()
                return None
            if "404" in err_lower:
                return False
            return None
        return None

    async def get_playlist_tracks(self, playlist_id: str) -> List[TrackItem]:
        """Retorna faixas de uma playlist do YouTube Music."""
        mode = await self.get_auth_mode()

        if mode == "headers":
            yt = await self.get_client()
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
                    external_url=f"https://music.youtube.com/watch?v={t['videoId']}"
                ))
            return tracks

        # Modo OAuth via YouTube Data API v3
        items = []
        page_token = None
        while len(items) < 300:
            params = {
                "playlistId": playlist_id,
                "part": "snippet,contentDetails",
                "maxResults": 50
            }
            if page_token:
                params["pageToken"] = page_token

            data = await self._yt_api_request("GET", "playlistItems", params=params)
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

        # Buscar detalhes e durações dos vídeos em lotes de 50
        video_meta: Dict[str, Any] = {}
        for i in range(0, len(video_ids), 50):
            chunk = video_ids[i:i + 50]
            v_data = await self._yt_api_request("GET", "videos", params={
                "id": ",".join(chunk),
                "part": "snippet,contentDetails"
            })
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
                external_url=f"https://music.youtube.com/watch?v={vid}"
            ))

        return tracks

    async def get_liked_songs(self) -> List[TrackItem]:
        """Retorna músicas curtidas (Liked Music - LM) do YouTube Music."""
        mode = await self.get_auth_mode()

        if mode == "headers":
            yt = await self.get_client()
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
                    external_url=f"https://music.youtube.com/watch?v={t['videoId']}"
                ))
            return tracks

        # No modo OAuth, playlist 'LM' é a playlist de músicas curtidas do YouTube Music
        try:
            return await self.get_playlist_tracks("LM")
        except Exception as e:
            print(f"Aviso ao consultar playlist LM: {e}. Tentando playlist LL...")
            return await self.get_playlist_tracks("LL")

    async def create_playlist(self, title: str, description: str = "") -> str:
        """Cria uma nova playlist no YouTube Music."""
        mode = await self.get_auth_mode()

        if mode == "headers":
            yt = await self.get_client()
            return yt.create_playlist(title, description)

        # Modo OAuth via YouTube Data API v3
        payload = {
            "snippet": {
                "title": title,
                "description": description
            },
            "status": {
                "privacyStatus": "private"
            }
        }
        res = await self._yt_api_request("POST", "playlists?part=snippet,status", json_data=payload)
        return res["id"]

    async def add_tracks_to_playlist(self, playlist_id: str, video_ids: List[str]):
        """Adiciona faixas a uma playlist."""
        if not video_ids:
            return

        mode = await self.get_auth_mode()

        if mode == "headers":
            yt = await self.get_client()
            # Adicionar em lotes de 50 com duplicates=True (que define DEDUPE_OPTION_SKIP na API InnerTube)
            chunk_size = 50
            for i in range(0, len(video_ids), chunk_size):
                chunk = video_ids[i:i + chunk_size]
                try:
                    yt.add_playlist_items(playlist_id, chunk, duplicates=True)
                except Exception as e:
                    print(f"Aviso ao adicionar lote {i}-{i+chunk_size} na playlist {playlist_id}: {e}")
            return

        # Modo OAuth via YouTube Data API v3 com semáforo concorrente
        sem = asyncio.Semaphore(5)
        async def add_one(vid: str):
            async with sem:
                payload = {
                    "snippet": {
                        "playlistId": playlist_id,
                        "resourceId": {
                            "kind": "youtube#video",
                            "videoId": vid
                        }
                    }
                }
                try:
                    await self._yt_api_request("POST", "playlistItems?part=snippet", json_data=payload)
                except Exception as e:
                    print(f"Aviso ao adicionar vídeo {vid} à playlist {playlist_id}: {e}")

        await asyncio.gather(*[add_one(vid) for vid in video_ids])

    async def remove_tracks_from_playlist(self, playlist_id: str, track_items: List[Any]):
        """Remove faixas de uma playlist do YouTube Music."""
        if not track_items:
            return

        mode = await self.get_auth_mode()

        if mode == "headers":
            yt = await self.get_client()
            target_vids = set()
            for t in track_items:
                if isinstance(t, str):
                    target_vids.add(t)
                elif isinstance(t, dict):
                    vid = t.get("videoId") or t.get("id")
                    if vid:
                        target_vids.add(vid)

            try:
                pl_data = yt.get_playlist(playlist_id, limit=None)
                tracks_to_remove = []
                for track in pl_data.get("tracks", []):
                    if track.get("videoId") in target_vids and track.get("setVideoId"):
                        tracks_to_remove.append(track)

                if tracks_to_remove:
                    yt.remove_playlist_items(playlist_id, tracks_to_remove)
            except Exception as e:
                print(f"Erro ao remover faixas no modo headers da playlist {playlist_id}: {e}")
            return

        # Modo OAuth via YouTube Data API v3
        # Extrair todos os video_ids alvo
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

        # Listar itens da playlist para localizar os playlistItemIds correspondentes
        page_token = None
        while True:
            params = {
                "playlistId": playlist_id,
                "part": "snippet",
                "maxResults": 50
            }
            if page_token:
                params["pageToken"] = page_token

            data = await self._yt_api_request("GET", "playlistItems", params=params)
            for it in data.get("items", []):
                vid = it.get("snippet", {}).get("resourceId", {}).get("videoId")
                if vid in target_vids:
                    item_id = it["id"]
                    try:
                        await self._yt_api_request("DELETE", "playlistItems", params={"id": item_id})
                    except Exception as e:
                        print(f"Erro ao remover item {item_id} (vídeo {vid}): {e}")

            page_token = data.get("nextPageToken")
            if not page_token:
                break

    async def search_songs(self, query: str, limit: int = 10) -> List[TrackItem]:
        """Pesquisa faixas oficiais no catálogo de áudio do YouTube Music (filter='songs')."""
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
                external_url=f"https://music.youtube.com/watch?v={t['videoId']}"
            ))
        return tracks

ytmusic_service = YTMusicService()
