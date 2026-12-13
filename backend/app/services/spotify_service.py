import json
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from backend.app.config import settings
from backend.app.core.security import decrypt_secret, encrypt_secret
from backend.app.database import AsyncSessionLocal
from backend.app.models.credentials import PlatformCredential
from backend.app.schemas.playlist import TrackItem

SPOTIFY_AUTH_URL = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_API_BASE = "https://api.spotify.com/v1"

SCOPES = [
    "user-read-email",
    "playlist-read-private",
    "playlist-read-collaborative",
    "playlist-modify-public",
    "playlist-modify-private",
    "user-library-read",
    "user-library-modify",
]


class SpotifyService:
    def __init__(self):
        self.client_id = settings.SPOTIFY_CLIENT_ID
        self.client_secret = settings.SPOTIFY_CLIENT_SECRET
        self.redirect_uri = settings.SPOTIFY_REDIRECT_URI

    def get_authorize_url(self, state: str, code_challenge: str) -> str:
        """Gera URL de autorização OAuth 2.0 + PKCE do Spotify com proteção anti-CSRF."""
        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": self.redirect_uri,
            "scope": " ".join(SCOPES),
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": code_challenge,
            "show_dialog": "true",
        }
        return f"{SPOTIFY_AUTH_URL}?{urllib.parse.urlencode(params)}"

    async def exchange_code(self, code: str, code_verifier: str) -> Dict[str, Any]:
        """Troca o authorization code + PKCE code_verifier por tokens de acesso e refresh."""
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                SPOTIFY_TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": self.redirect_uri,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "code_verifier": code_verifier,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            resp.raise_for_status()
            return resp.json()

    async def get_profile_with_token(self, access_token: str) -> Dict[str, Any]:
        """Obtém o perfil do usuário Spotify usando um access_token recém-emitido."""
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{SPOTIFY_API_BASE}/me",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            resp.raise_for_status()
            return resp.json()

    async def save_user_tokens(self, db: AsyncSession, user_id: int, token_data: Dict[str, Any]):
        """Salva ou atualiza os tokens do Spotify criptografados com Fernet no PostgreSQL."""
        expires_in = int(token_data.get("expires_in", 3600))
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(expires_in - 60, 60))

        stmt = select(PlatformCredential).where(
            PlatformCredential.user_id == user_id,
            PlatformCredential.service == "spotify",
        )
        result = await db.execute(stmt)
        cred = result.scalar_one_or_none()

        access_enc = encrypt_secret(token_data.get("access_token"))
        refresh_enc = encrypt_secret(token_data.get("refresh_token")) if token_data.get("refresh_token") else None
        raw_enc = encrypt_secret(json.dumps(token_data))

        if not cred:
            cred = PlatformCredential(
                user_id=user_id,
                service="spotify",
                auth_type="oauth",
                access_token_enc=access_enc,
                refresh_token_enc=refresh_enc,
                token_type=token_data.get("token_type", "Bearer"),
                expires_at=expires_at,
                raw_data_enc=raw_enc,
            )
            db.add(cred)
        else:
            cred.access_token_enc = access_enc
            if refresh_enc is not None:
                cred.refresh_token_enc = refresh_enc
            cred.expires_at = expires_at
            cred.updated_at = datetime.now(timezone.utc)
            cred.raw_data_enc = raw_enc

        await db.commit()

    async def get_valid_token(self, user_id: int) -> Optional[str]:
        """Recupera o token de acesso válido do usuário, renovando automaticamente se expirado."""
        async with AsyncSessionLocal() as session:
            stmt = select(PlatformCredential).where(
                PlatformCredential.user_id == user_id,
                PlatformCredential.service == "spotify",
            )
            result = await session.execute(stmt)
            cred = result.scalar_one_or_none()

            if not cred or not cred.access_token_enc:
                return None

            access_token = decrypt_secret(cred.access_token_enc)
            refresh_token = decrypt_secret(cred.refresh_token_enc) if cred.refresh_token_enc else None

            now = datetime.now(timezone.utc)
            expires_at = cred.expires_at
            if expires_at is not None and expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)

            if expires_at and expires_at <= now + timedelta(minutes=2):
                if refresh_token:
                    return await self._refresh_token(session, user_id, refresh_token)

            return access_token

    async def _refresh_token(
        self, session: AsyncSession, user_id: int, refresh_token: str
    ) -> Optional[str]:
        """Renova o token do usuário via refresh_token."""
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                SPOTIFY_TOKEN_URL,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            if resp.status_code == 200:
                data = resp.json()
                if "refresh_token" not in data:
                    data["refresh_token"] = refresh_token
                await self.save_user_tokens(session, user_id, data)
                return data.get("access_token")
        return None

    async def _request(self, user_id: int, method: str, endpoint: str, **kwargs) -> Any:
        """Faz requisição autenticada à API do Spotify em nome de user_id."""
        token = await self.get_valid_token(user_id)
        if not token:
            raise ValueError("Spotify não conectado ou token inválido.")

        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {token}"

        url = f"{SPOTIFY_API_BASE}{endpoint}" if endpoint.startswith("/") else endpoint
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.request(method, url, headers=headers, **kwargs)
            resp.raise_for_status()
            if resp.status_code == 204:
                return {}
            return resp.json()

    async def get_current_user(self, user_id: int) -> Dict[str, Any]:
        """Retorna o perfil Spotify do usuário."""
        return await self._request(user_id, "GET", "/me")

    async def get_user_playlists(self, user_id: int) -> List[Dict[str, Any]]:
        """Retorna todas as playlists do usuário no Spotify (com paginação)."""
        playlists = []
        url = "/me/playlists?limit=50"
        while url:
            data = await self._request(user_id, "GET", url)
            items = data.get("items", [])
            for item in items:
                if item:
                    playlists.append({
                        "id": item["id"],
                        "name": item["name"],
                        "track_count": item.get("tracks", {}).get("total", 0),
                        "image_url": item["images"][0]["url"] if item.get("images") else None,
                        "external_url": item.get("external_urls", {}).get("spotify"),
                    })
            url = data.get("next")
        return playlists

    async def playlist_exists(self, user_id: int, playlist_id: str) -> Optional[bool]:
        """Verifica se a playlist existe no Spotify (True=existe, False=excluída, None=indeterminado)."""
        if playlist_id == "LIKED_SONGS":
            return True
        if await self.get_valid_token(user_id) is None:
            return None
        try:
            res = await self._request(user_id, "GET", f"/playlists/{playlist_id}?fields=id")
            return bool(res and res.get("id"))
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return False
            return None
        except Exception:
            return None

    async def get_playlist_tracks(self, user_id: int, playlist_id: str) -> List[TrackItem]:
        """Retorna as faixas de uma playlist do Spotify."""
        tracks = []
        url = f"/playlists/{playlist_id}/tracks?limit=100"
        while url:
            data = await self._request(user_id, "GET", url)
            for item in data.get("items", []):
                t = item.get("track")
                if not t or not t.get("id"):
                    continue
                artists = ", ".join([a["name"] for a in t.get("artists", [])])
                album = t.get("album", {}).get("name", "")
                dur_ms = t.get("duration_ms", 0)
                dur_str = f"{dur_ms // 60000}:{(dur_ms % 60000) // 1000:02d}"
                image_url = t.get("album", {}).get("images", [{}])[0].get("url") if t.get("album", {}).get("images") else None

                tracks.append(TrackItem(
                    id=t["id"],
                    title=t["name"],
                    artist=artists,
                    album=album,
                    duration_ms=dur_ms,
                    duration_str=dur_str,
                    preview_url=t.get("preview_url"),
                    image_url=image_url,
                    external_url=t.get("external_urls", {}).get("spotify"),
                ))
            url = data.get("next")
        return tracks

    async def get_liked_songs(self, user_id: int) -> List[TrackItem]:
        """Retorna as faixas curtidas/salvas do Spotify."""
        tracks = []
        url = "/me/tracks?limit=50"
        while url:
            data = await self._request(user_id, "GET", url)
            for item in data.get("items", []):
                t = item.get("track")
                if not t or not t.get("id"):
                    continue
                artists = ", ".join([a["name"] for a in t.get("artists", [])])
                album = t.get("album", {}).get("name", "")
                dur_ms = t.get("duration_ms", 0)
                dur_str = f"{dur_ms // 60000}:{(dur_ms % 60000) // 1000:02d}"
                image_url = t.get("album", {}).get("images", [{}])[0].get("url") if t.get("album", {}).get("images") else None

                tracks.append(TrackItem(
                    id=t["id"],
                    title=t["name"],
                    artist=artists,
                    album=album,
                    duration_ms=dur_ms,
                    duration_str=dur_str,
                    preview_url=t.get("preview_url"),
                    image_url=image_url,
                    external_url=t.get("external_urls", {}).get("spotify"),
                ))
            url = data.get("next")
        return tracks

    async def create_playlist(self, user_id: int, name: str, description: str = "") -> str:
        """Cria uma nova playlist no Spotify e retorna seu ID."""
        sp_user = await self.get_current_user(user_id)
        sp_user_id = sp_user["id"]
        data = await self._request(
            user_id,
            "POST",
            f"/users/{sp_user_id}/playlists",
            json={"name": name, "description": description, "public": False},
        )
        return data["id"]

    async def add_tracks_to_playlist(self, user_id: int, playlist_id: str, track_ids: List[str]):
        """Adiciona faixas a uma playlist (em lotes de 100)."""
        if playlist_id == "LIKED_SONGS":
            return
        uris = [f"spotify:track:{tid}" if not tid.startswith("spotify:track:") else tid for tid in track_ids]
        for i in range(0, len(uris), 100):
            batch = uris[i:i + 100]
            await self._request(user_id, "POST", f"/playlists/{playlist_id}/tracks", json={"uris": batch})

    async def remove_tracks_from_playlist(self, user_id: int, playlist_id: str, track_ids: List[str]):
        """Remove faixas de uma playlist."""
        if playlist_id == "LIKED_SONGS":
            return
        tracks = [{"uri": f"spotify:track:{tid}" if not tid.startswith("spotify:track:") else tid} for tid in track_ids]
        for i in range(0, len(tracks), 100):
            batch = tracks[i:i + 100]
            await self._request(user_id, "DELETE", f"/playlists/{playlist_id}/tracks", json={"tracks": batch})

    async def search_tracks(self, user_id: int, query: str, limit: int = 10) -> List[TrackItem]:
        """Pesquisa faixas no catálogo do Spotify com limpeza de caracteres e codificação URL segura."""
        clean_q = re.sub(r'[\/|#"\']', " ", query).strip()
        clean_q = re.sub(r"\s{2,}", " ", clean_q)
        data = await self._request(
            user_id, "GET", "/search", params={"q": clean_q, "type": "track", "limit": limit}
        )
        tracks = []
        for t in data.get("tracks", {}).get("items", []):
            if not t:
                continue
            artists = ", ".join([a["name"] for a in t.get("artists", [])])
            album = t.get("album", {}).get("name", "")
            dur_ms = t.get("duration_ms", 0)
            dur_str = f"{dur_ms // 60000}:{(dur_ms % 60000) // 1000:02d}"
            image_url = t.get("album", {}).get("images", [{}])[0].get("url") if t.get("album", {}).get("images") else None

            tracks.append(TrackItem(
                id=t["id"],
                title=t["name"],
                artist=artists,
                album=album,
                duration_ms=dur_ms,
                duration_str=dur_str,
                preview_url=t.get("preview_url"),
                image_url=image_url,
                external_url=t.get("external_urls", {}).get("spotify"),
            ))
        return tracks

    async def deduplicate_playlist(self, user_id: int, playlist_id: str):
        """Remove músicas duplicadas mantendo apenas uma ocorrência de cada faixa."""
        if playlist_id == "LIKED_SONGS":
            return
        tracks = await self.get_playlist_tracks(user_id, playlist_id)
        seen = set()
        unique_ids = []
        for t in tracks:
            if t.id not in seen:
                seen.add(t.id)
                unique_ids.append(t.id)
        if len(tracks) > len(unique_ids):
            uris = [f"spotify:track:{tid}" for tid in unique_ids]
            await self._request(user_id, "PUT", f"/playlists/{playlist_id}/tracks", json={"uris": uris[:100]})
            if len(uris) > 100:
                for i in range(100, len(uris), 100):
                    batch = uris[i:i + 100]
                    await self._request(user_id, "POST", f"/playlists/{playlist_id}/tracks", json={"uris": batch})


spotify_service = SpotifyService()
