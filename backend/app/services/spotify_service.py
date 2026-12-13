import os
import json
import re
import urllib.parse
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
import httpx
from sqlalchemy.future import select
from backend.app.config import settings
from backend.app.database import AsyncSessionLocal
from backend.app.models.credentials import PlatformCredential
from backend.app.schemas.playlist import TrackItem

SPOTIFY_AUTH_URL = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_API_BASE = "https://api.spotify.com/v1"

SCOPES = [
    "playlist-read-private",
    "playlist-read-collaborative",
    "playlist-modify-public",
    "playlist-modify-private",
    "user-library-read",
    "user-library-modify"
]

class SpotifyService:
    def __init__(self):
        self.client_id = settings.SPOTIFY_CLIENT_ID
        self.client_secret = settings.SPOTIFY_CLIENT_SECRET
        self.redirect_uri = settings.SPOTIFY_REDIRECT_URI

    def get_authorize_url(self) -> str:
        """Gera URL de autorização OAuth 2.0 do Spotify devidamente codificada."""
        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": self.redirect_uri,
            "scope": " ".join(SCOPES),
            "show_dialog": "true"
        }
        return f"{SPOTIFY_AUTH_URL}?{urllib.parse.urlencode(params)}"

    async def exchange_code(self, code: str) -> Dict[str, Any]:
        """Troca o authorization code por tokens de acesso e refresh."""
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                SPOTIFY_TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": self.redirect_uri,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"}
            )
            resp.raise_for_status()
            data = resp.json()
            await self._save_tokens(data)
            return data

    async def _save_tokens(self, token_data: Dict[str, Any]):
        """Salva ou atualiza os tokens no banco SQLite."""
        expires_in = token_data.get("expires_in", 3600)
        expires_at = datetime.utcnow() + timedelta(seconds=expires_in - 60)

        async with AsyncSessionLocal() as session:
            stmt = select(PlatformCredential).where(PlatformCredential.service == "spotify")
            result = await session.execute(stmt)
            cred = result.scalar_one_or_none()

            if not cred:
                cred = PlatformCredential(
                    service="spotify",
                    auth_type="oauth",
                    access_token=token_data.get("access_token"),
                    refresh_token=token_data.get("refresh_token"),
                    token_type=token_data.get("token_type", "Bearer"),
                    expires_at=expires_at,
                    raw_data=json.dumps(token_data)
                )
                session.add(cred)
            else:
                cred.access_token = token_data.get("access_token")
                if token_data.get("refresh_token"):
                    cred.refresh_token = token_data.get("refresh_token")
                cred.expires_at = expires_at
                cred.updated_at = datetime.utcnow()
                cred.raw_data = json.dumps(token_data)

            await session.commit()

    async def get_valid_token(self) -> Optional[str]:
        """Recupera o token de acesso válido, renovando automaticamente se expirado."""
        async with AsyncSessionLocal() as session:
            stmt = select(PlatformCredential).where(PlatformCredential.service == "spotify")
            result = await session.execute(stmt)
            cred = result.scalar_one_or_none()

            if not cred or not cred.access_token:
                return None

            # Se expirou ou vai expirar em menos de 2 minutos, renova
            if cred.expires_at and cred.expires_at <= datetime.utcnow() + timedelta(minutes=2):
                if cred.refresh_token:
                    return await self._refresh_token(cred.refresh_token)

            return cred.access_token

    async def _refresh_token(self, refresh_token: str) -> Optional[str]:
        """Renova o token via refresh_token."""
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                SPOTIFY_TOKEN_URL,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"}
            )
            if resp.status_code == 200:
                data = resp.json()
                if "refresh_token" not in data:
                    data["refresh_token"] = refresh_token
                await self._save_tokens(data)
                return data.get("access_token")
        return None

    async def _request(self, method: str, endpoint: str, **kwargs) -> Any:
        """Faz requisição autenticada à API do Spotify."""
        token = await self.get_valid_token()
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

    async def get_current_user(self) -> Dict[str, Any]:
        """Retorna o perfil do usuário logado."""
        return await self._request("GET", "/me")

    async def get_user_playlists(self) -> List[Dict[str, Any]]:
        """Retorna todas as playlists do usuário logado (com paginação)."""
        playlists = []
        url = "/me/playlists?limit=50"
        while url:
            data = await self._request("GET", url)
            items = data.get("items", [])
            for item in items:
                if item:  # Spotify pode retornar null em certas condições
                    playlists.append({
                        "id": item["id"],
                        "name": item["name"],
                        "track_count": item.get("tracks", {}).get("total", 0),
                        "image_url": item["images"][0]["url"] if item.get("images") else None,
                        "external_url": item.get("external_urls", {}).get("spotify")
                    })
            url = data.get("next")
        return playlists

    async def playlist_exists(self, playlist_id: str) -> Optional[bool]:
        """Verifica se a playlist existe no Spotify (True=existe, False=excluída, None=indeterminado)."""
        if playlist_id == "LIKED_SONGS":
            return True
        if await self.get_valid_token() is None:
            return None
        try:
            res = await self._request("GET", f"/playlists/{playlist_id}?fields=id")
            return bool(res and res.get("id"))
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return False
            return None
        except Exception:
            return None

    async def get_playlist_tracks(self, playlist_id: str) -> List[TrackItem]:
        """Retorna as faixas de uma playlist do Spotify."""
        tracks = []
        url = f"/playlists/{playlist_id}/tracks?limit=100"
        while url:
            data = await self._request("GET", url)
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
                    external_url=t.get("external_urls", {}).get("spotify")
                ))
            url = data.get("next")
        return tracks

    async def get_liked_songs(self) -> List[TrackItem]:
        """Retorna as faixas curtidas/salvas do Spotify."""
        tracks = []
        url = "/me/tracks?limit=50"
        while url:
            data = await self._request("GET", url)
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
                    external_url=t.get("external_urls", {}).get("spotify")
                ))
            url = data.get("next")
        return tracks

    async def create_playlist(self, name: str, description: str = "") -> str:
        """Cria uma nova playlist no Spotify e retorna seu ID."""
        user = await self.get_current_user()
        user_id = user["id"]
        data = await self._request(
            "POST",
            f"/users/{user_id}/playlists",
            json={"name": name, "description": description, "public": False}
        )
        return data["id"]

    async def add_tracks_to_playlist(self, playlist_id: str, track_ids: List[str]):
        """Adiciona faixas a uma playlist (em lotes de 100)."""
        uris = [f"spotify:track:{tid}" if not tid.startswith("spotify:track:") else tid for tid in track_ids]
        for i in range(0, len(uris), 100):
            batch = uris[i:i+100]
            await self._request("POST", f"/playlists/{playlist_id}/tracks", json={"uris": batch})

    async def remove_tracks_from_playlist(self, playlist_id: str, track_ids: List[str]):
        """Remove faixas de uma playlist."""
        tracks = [{"uri": f"spotify:track:{tid}" if not tid.startswith("spotify:track:") else tid} for tid in track_ids]
        for i in range(0, len(tracks), 100):
            batch = tracks[i:i+100]
            await self._request("DELETE", f"/playlists/{playlist_id}/tracks", json={"tracks": batch})

    async def search_tracks(self, query: str, limit: int = 10) -> List[TrackItem]:
        """Pesquisa faixas no catálogo do Spotify com limpeza de caracteres e codificação URL segura."""
        clean_q = re.sub(r'[\/|#"\']', ' ', query).strip()
        clean_q = re.sub(r'\s{2,}', ' ', clean_q)
        data = await self._request("GET", "/search", params={"q": clean_q, "type": "track", "limit": limit})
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
                external_url=t.get("external_urls", {}).get("spotify")
            ))
        return tracks

    async def deduplicate_playlist(self, playlist_id: str):
        """Remove músicas duplicadas mantendo apenas uma ocorrência de cada faixa."""
        tracks = await self.get_playlist_tracks(playlist_id)
        seen = set()
        unique_ids = []
        for t in tracks:
            if t.id not in seen:
                seen.add(t.id)
                unique_ids.append(t.id)
        if len(tracks) > len(unique_ids):
            uris = [f"spotify:track:{tid}" for tid in unique_ids]
            await self._request("PUT", f"/playlists/{playlist_id}/tracks", json={"uris": uris[:100]})
            if len(uris) > 100:
                for i in range(100, len(uris), 100):
                    batch = uris[i:i+100]
                    await self._request("POST", f"/playlists/{playlist_id}/tracks", json={"uris": batch})

spotify_service = SpotifyService()
