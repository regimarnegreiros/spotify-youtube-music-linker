import os
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from backend.app.config import settings
from backend.app.database import init_db
from backend.app.routers import auth, playlists, tracks, sync

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Inicialização do banco e tabelas SQLite
    await init_db()
    yield

app = FastAPI(
    title="Spotify & YouTube Music Linker",
    description="Sincronizador bidirecional exato de playlists e curtidas entre Spotify e YouTube Music",
    version="1.0.0",
    lifespan=lifespan
)

# Configuração de CORS para permitir requisições locais
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Registro das rotas da API
app.include_router(auth.router)
app.include_router(playlists.router)
app.include_router(tracks.router)
app.include_router(sync.router)

# Verificação de diretório com o frontend compilado do Svelte
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DIST_DIR = BASE_DIR / "frontend" / "dist"

if DIST_DIR.exists():
    # Montar assets estáticos
    assets_dir = DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str, request: Request):
        # Se for chamada de API que não bateu em nenhuma rota, retorna 404 JSON
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Rota de API não encontrada"})
        # Se for um arquivo estático que existe em dist/ (favicon, logos, etc.)
        target_file = DIST_DIR / full_path
        if target_file.is_file():
            if target_file.name == "index.html":
                return FileResponse(target_file, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
            return FileResponse(target_file)
        # Fallback para o index.html da SPA Svelte
        return FileResponse(DIST_DIR / "index.html", headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
else:
    @app.get("/")
    async def root():
        return {
            "message": "Spotify & YouTube Music Linker API ativa",
            "docs_url": "/docs",
            "status": "Frontend Svelte ainda não compilado. Acesse /docs para testar a API."
        }
