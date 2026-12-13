from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.config import settings
from backend.app.routers import admin, auth, cron, playlists, sync, tracks

app = FastAPI(
    title="Spotify & YouTube Music Linker",
    description="Sincronizador bidirecional exato de playlists e curtidas entre Spotify e YouTube Music",
    version="2.0.0",
)

# CORS restrito às origens configuradas (nunca '*' com allow_credentials=True)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

# Registro das rotas da API
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(cron.router)
app.include_router(playlists.router)
app.include_router(tracks.router)
app.include_router(sync.router)


@app.get("/api/health", tags=["health"])
async def health_check():
    return {
        "status": "ok",
        "database_configured": bool(settings.DATABASE_URL),
    }


# Verificação de diretório com o frontend compilado do Svelte
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DIST_DIR = BASE_DIR / "frontend" / "dist"

if DIST_DIR.exists():
    assets_dir = DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str, request: Request):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Rota de API não encontrada"})
        target_file = DIST_DIR / full_path
        if target_file.is_file():
            if target_file.name == "index.html":
                return FileResponse(target_file, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
            return FileResponse(target_file)
        return FileResponse(DIST_DIR / "index.html", headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
else:
    @app.get("/")
    async def root():
        return {
            "message": "Spotify & YouTube Music Linker API ativa",
            "docs_url": "/docs",
            "status": "Frontend Svelte ainda não compilado.",
        }
