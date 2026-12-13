## Resumo

<!-- Descreva de forma objetiva o que este PR altera e por quê. -->

- **Issue vinculada:** Closes #

## Tipo de Mudança

- [ ] `feat:` Nova funcionalidade
- [ ] `fix:` Correção de bug
- [ ] `chore:` Configuração / CI / manutenção
- [ ] `refactor:` Refatoração sem mudança de comportamento
- [ ] `docs:` Documentação

## Checklist Obrigatório

- [ ] Testes do backend executados e passando (`PYTHONPATH=. pytest backend/tests -v`)
- [ ] Build de produção do frontend passando (`cd frontend && npm ci && npm run build`)
- [ ] Se alterou a interface (`frontend/`): verificação visual realizada no navegador (desktop e mobile) e console sem erros/CSP
- [ ] Nenhum segredo, token, cookie ou `.env` incluído no diff
- [ ] Se alterou endpoints: validação de autenticação, CSRF e isolamento por `user_id` verificados
- [ ] Se alterou banco/Supabase: migração SQL criada, RLS habilitado e advisors conferidos

## Notas de Preview / Deploy (opcional)

<!-- Preview URL da Vercel ou passos extras de validação manual. -->
