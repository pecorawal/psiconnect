# Roadmap

Estratégia: **walking skeleton primeiro**. A Fase 1 entrega a fatia end-to-end
mais fina que funciona de verdade; pagamento, notificação e IA entram como
implementações *fake* atrás de portas e são aprofundados depois. O objetivo é ter
algo demonstrável cedo, não módulos perfeitos e desconectados.

---

## Fase 0 — Fundação ✅ concluída

Scaffolding, `pyproject`, `.gitignore`, compose (Postgres+pgvector, Mailpit),
Alembic com a migration `0001` (extensões + `ParametroSistema`), `Settings`,
logging estruturado com redação de PII, `create_app()`, `/healthz` e `/readyz`,
layout base Jinja+Tailwind+HTMX, `Makefile`, CI, ADRs 0001–0007, migração das
specs do `efatafy` para `docs/`.

**Pronto quando:** `make bootstrap && make dev` sobe a home estilizada,
`/readyz` confirma banco + extensões + migration, e `make ci` passa.

---

## Fase 1 — Walking skeleton ✅ concluída

A fatia fina, ponta a ponta: **cadastro → agenda → paciente agenda → ambos na
sala de vídeo**.

1. `Usuario` + auth por cookie + papéis + CSRF; cadastro/login de paciente e
   profissional; aceite de termos versionados.
2. Onboarding do profissional: foto (upload + resize Pillow), CRP/CREFITO,
   descrição de 500 caracteres, **até 5 especialidades com faixa de preço**.
3. `DisponibilidadeRecorrente`: CRUD semanal em HTMX (grade dias × horas), com a
   constraint `EXCLUDE`.
4. Paciente: seleção de sintomas → `MatchingService` → lista rankeada.
5. `DisponibilidadeService.slots_disponiveis()` (expansão − bloqueios − ocupados).
6. `AgendamentoService.reservar()` com **R1, R2, R6** completos, advisory locks e
   TTL de reserva.
7. Checkout mínimo: plano `AVULSO` + `FakePaymentProvider` → `CompraPlano` +
   `CreditoSessao` + `Pagamento`, com a comissão exibida.
8. `ConsoleNotificationProvider` + `/dev/notificacoes`; card com **nome e foto**
   do profissional no painel do paciente.
9. Sessão: sala criada em T-20min, disclaimer com checkbox → `AceiteTermo`,
   **lobby** com polling HTMX, profissional **admite**, ambos entram.
10. Encerrar → `REALIZADA`.

11. Worker: sala em T-20min, expiração de reservas, no-show, outbox com retry.
12. Avaliação obrigatória de 3 perguntas (R11) com pontuação.

**Verificado:** o teste `tests/e2e/test_fluxo_completo.py` percorre os 21 passos
por HTTP, com dois clientes distintos, e confere a trilha de eventos ao final.

**Fora de escopo (segue nas fases seguintes):** pacotes 5/10 no fluxo real,
Mercado Pago, WhatsApp/e-mail reais, transcrição, PWA, nota fiscal, painel admin.

**Decisão que ficou:** profissional recém-cadastrado fica `EM_ANALISE` e não
aparece para pacientes até a verificação do registro no conselho.

### Entrou depois, fora do escopo original da fase

Três blocos pedidos durante a construção, que anteciparam parte das fases 6 e 7:

- **Papéis e permissões** ([ADR 0009](adr/0009-papeis-e-permissoes.md)) com CRUD
  administrativo — antecipa boa parte do painel admin da Fase 6.
- **MinIO** ([ADR 0008](adr/0008-minio-links-temporarios.md)) para foto e
  documento, com acesso autorizado e trilha.
- **Cadastro de adolescentes** ([ADR 0010](adr/0010-cadastro-de-menores.md)),
  que resolve a pendência nº 6 de compliance.

A comissão padrão passou de 5% para **12%**
([ADR 0005](adr/0005-comissao-parametrizavel.md)).

---

## Fase 2 — Pagamentos reais e planos ⏸ parcial, resto no backlog

**Entregue** (commits `09339e5`, `408d731`, `56dfb07`):

- `MercadoPagoPaymentProvider` — Pix com QR e copia-e-cola, crédito e débito,
  `application_fee` = comissão, idempotência na criação da cobrança.
- Webhook `/webhooks/mercadopago` idempotente, com validação de assinatura e a
  tabela `EventoWebhook`.
- Pacotes de 5 e 10 sessões utilizáveis ponta a ponta: `CreditoService` (saldo,
  consumo, devolução, expiração pelo worker), checkout e painel do paciente.
- Painel financeiro do profissional: resumo, extrato por mês e próximas sessões
  pagas. O `/profissional/simulador` já tinha saído na Fase 1.

**Parado:** o que falta depende de conta e credenciais reais do Mercado
Pago/Mercado Livre e foi movido para o [backlog](#backlog--mercado-pago--mercado-livre-parado).

---

## Fase 3 — Notificações reais ⏳ em andamento

O worker, a outbox com retry, a expiração de reserva, o no-show e a avaliação
obrigatória já saíram na Fase 1, e o e-mail já é real (abaixo). Falta a WhatsApp
Cloud API, que exige **templates HSM aprovados pela Meta**, o que tem prazo e
precisa entrar no planejamento, e as telas de pontos.

**Entregue:**

- **Alerta de risco ao profissional** (S1, pendência 5 de compliance): paciente
  que marca sintoma com `bandeira_risco` gera um e-mail pela outbox para cada
  profissional com vínculo de atendimento, também quando a consulta é confirmada
  depois do sinal. O e-mail não traz dado clínico; o detalhe aparece no painel do
  profissional (`ProtocoloRiscoService`). Sai por e-mail com o
  `SmtpEmailProvider`.
- **`SmtpEmailProvider`** (N1): e-mail de verdade pela outbox, Mailpit em dev.
  Texto puro, sem dado clínico, link sempre para a aplicação
  ([ADR 0013](adr/0013-email-texto-puro-sem-dado-clinico.md)). Suíte de contrato
  `tests/contratos/test_notificacao.py` contra o console e o SMTP. Em produção o
  boot recusa console e SMTP sem TLS/autenticação.
- **Lembretes T-24h e T-1h** (N2): o worker decide a cada ciclo, com o estado
  atual da consulta, em vez de agendar a linha na confirmação, que lembraria de
  consulta cancelada. Cada lembrete tem a sua janela (o de 24h até T-1h; o de 1h
  até o link da sala), consulta marcada depois do momento do lembrete não o
  recebe, e a outbox cancela lembrete em retry de consulta que deixou de estar
  confirmada. Só o paciente recebe: o profissional tem a agenda no painel.
- **Cancelamento e falta** (N5, [ADR 0014](adr/0014-politica-de-cancelamento-e-falta.md)):
  o paciente cancela pelo painel; com 2h ou mais de antecedência a sessão volta
  ao saldo e ele escolhe reagendar na hora ou depois, com menos de 2h ela é
  consumida. Falta do paciente consome, falta do profissional devolve. O
  horário volta livre e o profissional vê o cancelamento no painel, podendo
  travá-lo para não receber outro paciente; `reservar` passou a recusar
  horário bloqueado. E-mails de cancelamento ao paciente e ao profissional.
  O profissional também cancela pelo painel (N6): a sessão volta ao paciente,
  que é avisado, e o horário pode ser bloqueado no ato e liberado depois.

---

## Fase 4 — daily.co real, sala e PWA ⏳ em andamento

**Entregue:**

- **SSE no lobby** ([ADR 0011](adr/0011-sse-no-lobby.md)): `GET /sessao/{id}/eventos`
  no lugar do polling de 2 s, que fica como plano B para navegador sem
  `EventSource` e para stream que cai. A conexão de banco volta ao pool entre as
  leituras, e evento só sai quando o HTML muda.
- **PWA** ([ADR 0012](adr/0012-pwa-sem-cache-de-dado-clinico.md)): manifesto,
  service worker em `/sw.js`, ícones (incl. *maskable*), página offline e botão
  de instalar. O cache guarda **só o app shell** — a regra é verificada por teste
  que lê o próprio `sw.js`.
- **`DailyVideoProvider`**: salas privadas, `exp` + `eject_at_room_exp`, meeting
  tokens com `is_owner` só para o profissional, chat desligado e gravação nunca
  pedida ([ADR 0003](adr/0003-sem-gravacao-apenas-transcricao.md)). Coberto pela
  suíte de contrato `tests/contratos/test_video.py`, que roda contra o fake e
  contra o real com `respx` — sem tocar a rede.
- **Admissão virou regra de servidor**: paciente sem `paciente_admitido_em` não
  recebe meeting token. Antes, digitar `/sessao/{id}/sala` entrava na chamada
  sem passar pelo lobby — inofensivo com o provider fake, grave com sala real.
- Correção: o iframe da sala simulada apontava para uma rota inexistente.
- **Minutos de vídeo instrumentados (V2)**: o encerramento grava a estimativa
  de cada participante; o worker pergunta depois ao provedor quanto ele mediu
  (`GET /meetings`), que passa a valer. O admin vê o mês em
  `/admin/financeiro/video`: participante-minutos, franquia usada e custo em
  dólar e em reais, com preço, franquia e cotação em `ParametroSistema`.

**Falta:** ligar uma conta no daily.co (`DAILY_API_KEY` + `DAILY_DOMAIN`) e
homologar em sandbox; avaliar se a UI *prebuilt* basta ou se
vale vendorizar o SDK para uma grade de vídeo própria.

---

## Fase 5 — Transcrição e busca vetorial (~2 semanas)

Aceite por sessão do paciente e do profissional, já obrigatório e coletado
([ADR 0015](adr/0015-consentimento-do-profissional-na-transcricao.md)); áudio →
`TranscriptionProvider` → trechos →
AES-GCM → embeddings → pgvector com índice HNSW; **o áudio nunca toca o disco**;
busca semântica restrita ao dono; acesso por par paciente–profissional (quem
troca de profissional não leva o histórico); conjunto anonimizado para IA; retenção e expurgo; "baixar" e "excluir minha
transcrição" (art. 18).

**Feito (2026-12-03):** captura do microfone de cada participante em blocos de
20 s, transcrição local com faster-whisper em memória, falas cifradas com AES-GCM
e embeddings no pgvector com HNSW; leitura só pelos dois da sessão
([ADR 0019](adr/0019-captura-e-transcricao-local.md)). **Falta:** embeddings
reais (T10), seguir o mudo do daily.co (T8), capacidade da VPS (T9), HTTPS
(T11), retenção e expurgo, "baixar" e "excluir" (T5), anonimização (T7) e o
prontuário (P1–P8).

> **Decidido (T2):** a plataforma vira prontuário eletrônico a partir da
> transcrição: pré-análise por IA gera um rascunho, o psicólogo complementa e
> confirma com o próprio login, e só então o valor da sessão é liberado
> ([ADR 0018](adr/0018-prontuario-eletronico.md); itens P1–P8 do backlog).
>
> **Decidido (T1):** embeddings da OpenAI, 1536 dimensões
> ([ADR 0017](adr/0017-embeddings-openai-1536.md)). Toda chamada de IA passa
> pelo `IAService`, que mede tokens e custo por sessão e respeita o orçamento
> mensal ([ADR 0016](adr/0016-observabilidade-e-custos.md)); na fase de testes,
> a IA generativa usa os créditos do DeepSeek, só com dado sintético.

---

## Fase 6 — Nota fiscal, repasses e admin (~2 semanas)

`NotaFiscalProvider` (Focus NFe/eNotas), emissão na aprovação do pagamento e
conciliação de repasses.

O painel admin já saiu junto com a Fase 1: contas, papéis, verificação de
registro e edição de `ParametroSistema`. Restam relatórios, gestão de taxonomias
pela interface e a consulta à trilha de auditoria.

---

## Fase 7 — Hardening e produção (~2 semanas)

Fluxo de direitos do titular, retenção e anonimização, RIPD, canal do DPO, CSP
restrita, rate limiting geral, backups cifrados **com teste de restore**,
observabilidade, pgBouncer, deploy, runbook, teste de carga.

---

## Backlog — Mercado Pago / Mercado Livre (parado)

Tudo que exige conta de marketplace, credencial de produção ou homologação no
Mercado Pago/Mercado Livre fica aqui até haver decisão comercial. O código já
escrito permanece no repositório, coberto pelos testes de contrato — nada
precisa ser revertido, e com o provedor `fake` o fluxo inteiro roda sem
nenhuma conta de terceiro.

| # | Item | Por que está parado |
|---|---|---|
| B1 | OAuth do profissional (autorizar a plataforma na conta dele) | Exige aplicação aprovada no painel do MP |
| B2 | Estorno em dinheiro: cancelamento → `estornar()` | Depende de B1. A política está decidida (ADR 0014) e hoje a sessão volta como crédito |
| B3 | `RegraComissao` com override por profissional ou plano | Só faz sentido com split real |
| B4 | Homologação em sandbox e teste da assinatura de webhook contra o MP | Precisa de credenciais |
| B5 | Conciliação de repasses e relatório de saldo liberado | Depende de B1 |
| B6 | Checkout Pro / Mercado Livre como canal alternativo de venda | Nunca avaliado |

Com a Fase 2 parada, as fases 3, 4 e 5 seguem sem nenhuma dependência de
pagamento; a Fase 6 (nota fiscal e repasses) fica bloqueada junto.

---

## Decisões de negócio ainda em aberto

Nenhuma bloqueia a Fase 1, mas todas precisam de resposta até a fase indicada:

| # | Questão | Até a fase |
|---|---|---|
| ~~1~~ | ~~Quem paga a taxa do gateway?~~ **Resolvido:** sai do profissional; comissão revista para 12% (ADR 0005) | — |
| 2 | Créditos são atrelados ao profissional — se ele sair, o que acontece com os restantes? | 2 |
| ~~3~~ | ~~Política de no-show e cancelamento~~ **Resolvido:** falta consome; cancelar com 2h ou mais devolve a sessão (ADR 0014) | — |
| 4 | A plataforma emite NFS-e da consulta (do profissional) ou só da comissão? | 6 |
| ~~5~~ | ~~A plataforma vira prontuário eletrônico?~~ **Resolvido:** sim, a partir da transcrição; rascunho por IA, confirmação do psicólogo libera o repasse (ADR 0018) | — |
