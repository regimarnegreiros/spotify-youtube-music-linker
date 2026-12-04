# 🎵 Spotify & YouTube Music Linker

Aplicação web completa para vinculação e sincronização bidirecional exata entre **Spotify** e **YouTube Music**, com controle granular individual por playlist, espelhos dedicados para músicas curtidas, comparador lado a lado com reprodutor de áudio integrado e containerização Docker de alto desempenho.

---

## ✨ Principais Funcionalidades

- **🔄 Sincronização Bidirecional (2-Way 3-Way Snapshot)**: Adições e remoções de faixas em qualquer uma das plataformas refletem na outra sem duplicações ou loops infinitos.
- **❤️ Playlists Dedicadas para Curtidas**:
  - No Spotify: Mantém a playlist `Curtidas no YouTube` (com as curtidas do YTM).
  - No YouTube Music: Mantém a playlist `Curtidas no Spotify` (com as curtidas do Spotify).
  - As seções nativas de curtidas de cada conta são preservadas e não são misturadas!
- **🎛️ Controle Individual por Playlist**: Cada playlist possui um *switch* On/Off independente para ativar ou pausar a sincronização quando quiser.
- **🎧 Comparador Lado a Lado com Áudio**: Visualize as faixas alinhadas e escute ambas as versões (preview do Spotify e áudio do YouTube Music) para conferir arranjo e versão.
- **🎯 Correspondência Exata Rigorosa**:
  - Filtro estrito de duração ($\Delta t \le 3\text{s}$).
  - Disambiguação de versão (estúdio vs ao vivo vs acústico vs remix).
  - Priorização de faixas oficiais de gravadoras (`filter="songs"`).
- **🔍 Resolução Manual Assistida**: Músicas sem correspondência contam com botão direto para pesquisar e vincular a versão exata com 1 clique.
- **🐳 Container Único Docker**: Multi-stage build com Svelte 5 e FastAPI servidos na porta `8000`.

---

## 🚀 Como Iniciar com Docker

### 1. Pré-requisitos
- [Docker](https://docs.docker.com/get-docker/) e [Docker Compose](https://docs.docker.com/compose/) instalados.

### 2. Configuração de Credenciais
Copie o arquivo de exemplo de ambiente:
```bash
cp .env.example .env
```

Abra o arquivo `.env` e configure:

#### A) Spotify
1. Acesse o [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) e faça login.
2. Clique em **"Create App"**:
   - **App name**: `Music Linker`
   - **Redirect URI**: `http://localhost:8000/api/auth/spotify/callback`
   - Selecione a opção **Web API**.
3. No painel do seu app, vá em **Settings** e copie:
   - `SPOTIFY_CLIENT_ID`
   - `SPOTIFY_CLIENT_SECRET`

#### B) YouTube Music (Como Obter `YTM_CLIENT_ID` e `YTM_CLIENT_SECRET`)
Para usar o login via código no dispositivo (**Google Device Flow**):
1. Acesse o [Google Cloud Console](https://console.cloud.google.com/) e faça login com a conta Google do seu YouTube Music.
2. Crie um novo projeto (ex: `Music Linker`).
3. Vá em **APIs e Serviços** > **Biblioteca**, pesquise por **"YouTube Data API v3"** e clique em **Ativar**.
4. Vá em **APIs e Serviços** > **Tela de consentimento OAuth**:
   - Selecione **Externo** (External) e clique em **Criar**.
   - Preencha o nome do app e seus emails de contato.
   - Na etapa **Usuários de teste** (Test users), clique em **Adicionar Usuários** e **adicione o seu email do Google** (etapa obrigatória enquanto o app estiver em modo de teste).
   - Salve até concluir.
5. Vá em **APIs e Serviços** > **Credenciais**:
   - Clique em **+ Criar Credenciais** > **ID do cliente OAuth**.
   - ⚠️ **Importante**: No campo **Tipo de aplicativo**, escolha obrigatoriamente **"TVs e dispositivos de entrada limitada"** (*TVs and Limited Input devices*).
   - Clique em **Criar**.
   - Copie o **ID do cliente** (`YTM_CLIENT_ID`) e a **Chave secreta do cliente** (`YTM_CLIENT_SECRET`) e cole no seu `.env`.

> 💡 **Alternativa Rápida (Sem Google Cloud)**: Se preferir não criar um projeto no Google Cloud, você pode conectar o YouTube Music em 30 segundos via **Cabeçalhos do Navegador**: abra o [music.youtube.com](https://music.youtube.com), pressione `F12`, vá na aba **Rede (Network)**, copie os cabeçalhos de requisição (*Request Headers*) de qualquer chamada e cole na interface web do app (no botão *Conectar YouTube Music* > aba *Cabeçalhos / Cookie*).

### 3. Subir a Aplicação
Execute o comando na raiz do projeto:
```bash
docker compose up --build -d
```

Acesse no seu navegador:
👉 **`http://localhost:8000`**

Documentação interativa da API (Swagger):
👉 **`http://localhost:8000/docs`**

---

## 🛠️ Tecnologias Utilizadas

- **Frontend**: Svelte 5 (Vite + TypeScript + Tailwind CSS + Lucide Icons)
- **Backend**: Python (FastAPI + Uvicorn + SQLAlchemy Async + RapidFuzz)
- **APIs**: `ytmusicapi` (catálogo oficial Innertube) e `spotipy` (Spotify Web API OAuth 2.0)
- **Banco de Dados**: SQLite com WAL mode persistido em `./data/app.db`
- **Deploy**: Docker & Docker Compose (Multi-stage build)

---

## 🧪 Executando Testes Automatizados

Para testar o motor de correspondência exata e a lógica de snapshots localmente:
```bash
PYTHONPATH=. python3 backend/tests/test_matcher.py
PYTHONPATH=. python3 backend/tests/test_sync_engine.py
```
