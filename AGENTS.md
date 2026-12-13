# AGENTS.md — Políticas de Engenharia, Segurança e Fluxo GitHub

Este arquivo define as regras obrigatórias para qualquer desenvolvedor ou agente de IA atuando no repositório **Syncify (Spotify & YouTube Music Linker)**.

---

## 1. Visão Geral da Arquitetura & Stack

- **Frontend**: Svelte 5 + Vite + Tailwind CSS v4 (`frontend/`).
- **Backend**: Python 3.13 + FastAPI + SQLAlchemy 2.0 Async (`backend/`), servido na Vercel via `api/index.py` (Vercel Functions com Fluid Compute).
- **Banco de Dados**: **Supabase PostgreSQL** (`postgresql+asyncpg`), com connection pooler Supavisor (Transaction Mode `:6543`, `NullPool`, `statement_cache_size=0`). Não utilizar SQLite local nem escrita de estado em disco.
- **Agendamento**: **Vercel Schedules** diário (`vercel.json`) chamando `/api/cron/daily-sync` para *keep-alive* do Supabase e sincronização automática para usuários com opt-in ativo.
- **Autenticação**: Spotify OAuth 2.0 (PKCE + `state` anti-CSRF) com sessões próprias no PostgreSQL (`user_sessions`) via cookie `HttpOnly; Secure; SameSite=Lax`.

---

## 2. Regras Críticas de Domínio & Produto

1. **Proteção de Curtidas Nativas**: nunca modificar, limpar ou excluir as listas nativas de curtidas do usuário no Spotify (`LIKED_SONGS`) ou YouTube Music (`LM`).
2. **Preservação de Vínculos Manuais**: nunca sobrescrever registros com `match_status == 'MANUAL_OVERRIDE'`.
3. **Verificação Tri-Estado de Playlists (`True` / `False` / `None`)**:
   - `False` significa exclusão confirmada pela API da plataforma (HTTP 404 no Spotify ou usuário confirmado como logado no YouTube Music sem a playlist).
   - `None` significa sessão expirada, erro de autenticação (401/403) ou falha transitória de rede/servidor.
   - **Proibido** desvincular ou apagar playlists quando qualquer plataforma retornar `None`.
4. **Separação da Experiência Admin (`/admin`)**:
   - O painel principal (`/`) deve oferecer ao administrador exatamente a mesma interface de um usuário comum, sem poluição visual com controles administrativos.
   - Todas as funções administrativas (alternar modo aberto/privado, aprovar ou revogar usuários) devem ficar isoladas na rota dedicada `/admin`.

---

## 3. Políticas Obrigatórias de Segurança

1. **Segredos e Credenciais**:
   - Nunca commitar `.env`, chaves de criptografia, segredos OAuth, tokens, cookies ou dumps de banco.
   - Segredos exigidos em produção/CI devem vir exclusivamente de variáveis de ambiente (`DATABASE_URL`, `ENCRYPTION_KEY`, `SESSION_SECRET`, `CRON_SECRET`, `SPOTIFY_CLIENT_SECRET`, etc.).
2. **Criptografia em Repouso e Memória**:
   - Tokens do Spotify e credenciais/cabeçalhos do YouTube Music devem ser criptografados via `Fernet` (`ENCRYPTION_KEY`) antes de persistir no PostgreSQL.
   - **Proibido** gravar `headers.json`, `oauth.json` ou tokens em texto puro no sistema de arquivos ou em logs.
3. **Blindagem do Supabase (RLS & Data API)**:
   - Toda tabela criada no schema `public` deve ter **Row Level Security (RLS) habilitado** e privilégios explicitamente revogados para `anon` e `authenticated` (`REVOKE ALL ON TABLE public.<tabela> FROM anon, authenticated`).
   - Sempre executar auditoria de segurança do Supabase (`get_advisors` / `supabase db advisors`) após qualquer mudança de schema.
4. **Isolamento Multi-usuário (Anti-IDOR / Anti-BOLA)**:
   - Toda rota protegida deve validar `require_approved_user` (ou `require_admin` em `/api/admin/*`) e filtrar todas as queries/mutações por `user_id == current_user.id`. Nunca confiar apenas em IDs enviados no path/body.
5. **Sessões, CSRF, CORS e Segredos**:
   - Armazenar no banco apenas o hash **SHA-256** do token de sessão; o cookie `HttpOnly; Secure; SameSite=Lax` guarda o token bruto.
   - Revogação de usuário pelo Admin deve invalidar imediatamente todas as suas sessões ativas.
   - Validar `Origin`/`Referer` em rotas mutáveis (`POST`, `PATCH`, `PUT`, `DELETE`) protegidas por cookie.
   - Comparar `CRON_SECRET` sempre em tempo constante com `hmac.compare_digest`.
   - Restringir CORS à origem configurada em `APP_BASE_URL` (nunca `allow_origins=["*"]` com `allow_credentials=True`).
   - Manter headers de segurança HTTP e `Content-Security-Policy` configurados em `vercel.json`.

---

## 4. Fluxo Git & GitHub (GitHub Flow)

1. **Branch `main` Protegida**:
   - **Proibido** commit ou push direto na `main`. Toda alteração entra via Pull Request.
   - A proteção da `main` exige apenas os checks do CI passando (`backend-tests` e `frontend-build`), sem exigência de segundo revisor (projeto de desenvolvedor único).
   - A `main` deve estar sempre compilável, testada e pronta para deploy.
2. **Nomenclatura de Branches**:
   - `feat/<slug-curto>` — nova funcionalidade
   - `fix/<slug-curto>` — correção de bug
   - `chore/<slug-curto>` — manutenção, dependências, CI, configs
   - `docs/<slug-curto>` — documentação
   - `refactor/<slug-curto>` — refatoração sem mudança de comportamento
   - `test/<slug-curto>` — adição/ajuste de testes
   - `epic/<slug-curto>` — branch temporária apenas para implementações longas indivisíveis
3. **Padrão de Commits (Conventional Commits)**:
   - Formato: `<tipo>(<escopo opcional>): <descrição imperativa curta>`
   - Tipos aceitos: `feat`, `fix`, `chore`, `docs`, `refactor`, `test`, `ci`, `perf`, `style`.
   - Exemplos: `feat(auth): implement spotify pkce login flow`, `fix(sync): handle expired ytmusic headers safely`.
4. **Issues e Pull Requests**:
   - Registrar features relevantes e bugs como **Issues** usando os templates de `.github/ISSUE_TEMPLATE/`.
   - Todo PR deve seguir `.github/PULL_REQUEST_TEMPLATE.md` e referenciar a Issue correspondente (`Closes #<numero>` quando encerrá-la).

---

## 5. Política para Implementações Longas

Para mudanças grandes ou arquiteturais, seguir sempre uma destas estratégias:

1. **Preferência por PRs Incrementais**:
   - Dividir a entrega em PRs menores e independentes (ex.: schema/auth → features principais → otimizações/deploy), mantendo a `main` funcional após cada merge.
2. **Draft PR + Preview URL da Vercel**:
   - Abrir um **Draft PR** logo nos primeiros commits para validar continuamente o CI do GitHub Actions e testar o ambiente em uma **Preview URL** da Vercel a cada push, marcando como *Ready for review* apenas quando tudo estiver validado.
3. **Branch de Épico Temporária (`epic/<nome>`)**:
   - Quando uma mudança não puder ir pela metade para a `main` sem quebrar a aplicação:
     - Criar uma branch temporária `epic/<nome>` a partir da `main`.
     - Abrir PRs menores mirando `epic/<nome>`.
     - Ao concluir e validar tudo (CI + Preview URL), abrir um único PR consolidado de `epic/<nome>` → `main` e remover a branch temporária após o merge.

---

## 6. Verificação Visual Obrigatória para Alterações de Interface (UI)

Toda alteração em `frontend/` (layout, componentes Svelte, estilos, modais, players ou fluxos visuais) exige validação visual antes de concluir a tarefa ou mergear o PR:

1. **Inspeção Real no Navegador**: verificar a interface em navegador real — localmente ou na **Preview URL da Vercel** gerada no PR (incluindo inspeção via capturas de tela quando executada por agente de IA).
2. **Validação Responsiva**: conferir pelo menos duas larguras de tela (**desktop**, ex.: `1280×800`+, e **mobile/estreito**, ex.: `390×844` / `768px`), garantindo alinhamento, altura uniforme de botões/menus e ausência de cortes ou *overflow* horizontal indesejado.
3. **Interações, Estados e Console**: testar na prática os controles alterados (cliques, modais, *iframes*/players, estados de carregamento, vazio e erro) e confirmar ausência de erros no console do navegador ou bloqueios de **Content-Security-Policy (CSP)**.
4. **Acabamento Visual e Textual**: conferir proporções adequadas de *embeds*/players, ausência de sobreposição com barras fixas, ícones coerentes com a ação e inexistência de textos ou símbolos crus mal renderizados.
5. **Registro no PR**: descrever brevemente na seção *Notas de Preview / Deploy* do PR o que foi verificado visualmente.

---

## 7. Checklist Obrigatório Antes de Abrir ou Mergear um PR

- [ ] Código e documentação sem segredos, tokens ou arquivos `.env`.
- [ ] Testes do backend passando (`PYTHONPATH=. pytest backend/tests -v`).
- [ ] Build de produção do frontend passando (`cd frontend && npm ci && npm run build`).
- [ ] Se alterou a interface (`frontend/`): verificação visual realizada no navegador (desktop e mobile), interações testadas e console livre de erros/bloqueios de CSP.
- [ ] Alterações de schema/Postgres acompanhadas de migração em `supabase/migrations/`, RLS habilitado e verificação de advisors.
- [ ] Isolamento por `user_id` verificado em novos endpoints ou consultas.
- [ ] Checks do GitHub Actions (`backend-tests` e `frontend-build`) verdes no PR.
