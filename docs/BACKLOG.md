# Backlog

Levantado em 2026-11-09 a partir do histórico de commits, do
[roadmap](05-roadmap.md), das [pendências de compliance](04-lgpd-e-compliance.md)
e do [brief original](ideias.md). O roadmap diz **o que cada fase entrega**; este
arquivo diz **qual é o próximo item a pegar**. Ao concluir um item, risque-o
aqui e atualize a fase correspondente no roadmap no mesmo commit.

Legenda de prioridade: **P0** bloqueia produção ou é risco · **P1** próximo a
fazer · **P2** depois · **⛔** bloqueado por algo externo.

## Estado em 2026-12-02

- `dev` e `main` sincronizados com o `origin`. PRs #1 a #10 (dev → main)
  mergeados; o #4 levou S1 (alerta de risco), N1 (e-mail SMTP) e o
  `make app-up`, o #5 os lembretes (N2), o #6 a política de cancelamento (N5),
  o #7 a transcrição obrigatória com aceite dos dois (S2); do #8 ao #10, o
  cancelamento pelo profissional (N6), os testes de SSE estáveis (E5) e o
  destino do admin depois do login.
- Ambiente remontado num PC novo (Fedora, podman). Dependências agora fixadas
  em `requirements.txt` (`make deps` instala por ele; `make requirements`
  regenera); MinIO pela imagem `chainguard/minio`, porque a oficial deixou de
  ser pública; o seed cria o bucket fora de produção.
- Suíte completa verde (512 testes) com Postgres e MinIO locais; `ruff` e
  `mypy --strict` limpos.
- `make app-up` roda app + worker também no podman (`Containerfile`, serviços
  `app`/`worker` no profile `app` do compose); `make dev` segue para o dia a dia.
- Fases 0 e 1 concluídas; Fase 2 parcial (resto ⛔ no Mercado Pago); Fase 4 em
  andamento.

## Fluxo de entrega (pendente de ação manual)

| # | Item | Prio | Observação |
|---|---|---|---|
| ~~E1~~ | ~~Revisar e mergear o [PR #2](https://github.com/pecorawal/psiconnect/pull/2) dev → main com o `852fe8c`~~ ✅ | P0 | Mergeado em 2026-11-09 com CI verde |
| ~~E6~~ | ~~Fechar os 2 incidentes do GitGuardian como *false positive* (39875415, 39875416)~~ ✅ | P1 | Resolvidos no painel em 2026-11-10 (`docker-compose.yml:12` e `scripts/gerar_env.py:68`, ambos falsos positivos) |
| E2 | Rotacionar qualquer valor que tenha ido para o histórico do git antes do `852fe8c` | P1 | Eram só valores de dev/CI, mas continuam no histórico. O `make env` nunca sobrescreve: para gerar novos, apague a linha da chave no `.env` e rode de novo (a senha do Postgres exige recriar o volume) |
| ~~E3~~ | ~~Ligar "Allow GitHub Actions to create and approve pull requests" em Settings → Actions → General~~ ✅ | P1 | Ligada em 2026-11-09 |
| ~~E5~~ | ~~Testes de SSE flaky no CI (`TestStreamDeEventos`)~~ ✅ | P1 | Duas causas, ambas só nos testes. (1) Dependências síncronas rodavam numa thread do anyio presa a um laço de eventos já fechado: agora são todas `async` e `tests/web/test_dependencias.py` impede a volta. (2) Pela pilha ASGI inteira, com cobertura, a primeira consulta da requisição de stream não chegava ao Postgres (causa exata não isolada; a `main` passava, era cumulativo). A lógica do stream saiu para `transmitir_estado` e é testada direto em `tests/unit/test_stream_lobby.py`; pelo HTTP ficaram só 401 e 404 |
| E7 | Postgres local reinicia no meio da suíte completa: um processo morre com sinal 13 (Broken pipe) e o servidor derruba todas as conexões | P2 | Duas vezes em 2026-12-02 (19:02 e 19:48 UTC), sempre com a máquina em pouca memória (swap de 4 GB em uso); o teste afetado passa sozinho e o CI passa. Investigar com `log_connections` e `jit=off` |
| ~~E4~~ | ~~Atualizar o bloco `readme-tree` (falta `scripts/gerar_env.py`)~~ ✅ | P2 | O workflow regenera sozinho no próximo push em `main` |

## Segurança e compliance

| # | Item | Prio | Origem |
|---|---|---|---|
| ~~S1~~ | ~~Alertar o profissional quando o paciente marca sintoma com `bandeira_risco`~~ ✅ | P0 | Feito em 2026-11-26 (`ProtocoloRiscoService`): e-mail sem dado clínico pela outbox + aviso no painel, só para profissional com vínculo |
| ~~S2~~ | ~~Consentimento do **profissional** para a transcrição~~ ✅ | P0 antes da Fase 5 | Feito em 2026-11-30 ([ADR 0015](adr/0015-consentimento-do-profissional-na-transcricao.md)): transcrição obrigatória, aceite por sessão dos dois, uso anonimizado para IA declarado |
| S3 | E-mail do encarregado (DPO), canal do titular, RIPD, plano de incidente | P0 antes do 1º usuário | Pendência 6 |
| S4 | Direitos do titular (art. 18) sobre `SolicitacaoTitular` | P1 (Fase 7) | Pendência 7 |
| S5 | CSP restrita e rate limiting geral | P1 (Fase 7) | Roadmap |
| S6 | ⛔ Parecer jurídico: base legal, transferência internacional (daily.co, OpenAI, DeepSeek), aceite obrigatório da transcrição, uso anonimizado para IA e prontuário eletrônico com rascunho por IA (retenção de 5 anos, responsabilidade técnica) | — | Pendências 1 e 2; [ADR 0015](adr/0015-consentimento-do-profissional-na-transcricao.md), [ADR 0018](adr/0018-prontuario-eletronico.md) |

## Fase 4 — vídeo, sala e PWA (em andamento)

| # | Item | Prio | Observação |
|---|---|---|---|
| V1 | ⛔ Criar conta no daily.co, preencher `DAILY_API_KEY`/`DAILY_DOMAIN` e homologar em sandbox | P1 | Adaptador e testes de contrato prontos |
| ~~V2~~ | ~~Instrumentar minutos consumidos por sessão~~ ✅ | P1 | Estimativa no encerramento, medição do provedor apurada pelo worker, relatório em `/admin/financeiro/video` ([06-integracoes.md](06-integracoes.md)) |
| V3 | Decidir: UI *prebuilt* do daily.co ou SDK vendorizado com grade própria | P2 | Depende de V1 |

## Fase 3 — notificações reais (sem dependência de pagamento)

| # | Item | Prio | Observação |
|---|---|---|---|
| ~~N1~~ | ~~`SmtpEmailProvider` (Mailpit em dev)~~ ✅ | P1 | Feito em 2026-11-27 ([ADR 0013](adr/0013-email-texto-puro-sem-dado-clinico.md)); `make app-up` já envia para o Mailpit |
| ~~N2~~ | ~~Lembretes T-24h e T-1h no worker~~ ✅ | P1 | Feito em 2026-11-27 (`agenda.enviar_lembretes`): só ao paciente, decidido a cada ciclo com o estado atual da consulta |
| N3 | ⛔ WhatsApp Cloud API — templates HSM aprovados pela Meta | P2 | Tem prazo de aprovação: pedir cedo |
| N4 | Telas de pontos (avaliação/pontualidade) | P2 | |
| ~~N5~~ | ~~Decisão de negócio nº 3: no-show/cancelamento consome crédito?~~ ✅ | P1 | Decidida e implementada em 2026-11-29 ([ADR 0014](adr/0014-politica-de-cancelamento-e-falta.md)): cancelar com 2h devolve, falta consome, reagendamento e trava de horário |
| ~~N6~~ | ~~Tela para o **profissional** cancelar uma sessão~~ ✅ | P2 | Feito em 2026-12-01: cancela pelo painel, sessão volta ao paciente, bloqueio opcional do horário, motivo registrado sem ir no e-mail |
| N7 | Pôr a política de cancelamento (2h) no texto dos termos de uso | P2 | Exige nova versão dos termos e novo aceite |

## Fase 5 — transcrição e busca vetorial

| # | Item | Prio | Observação |
|---|---|---|---|
| ~~T1~~ | ~~**Decidir antes de começar:** embedding local (1024) ou OpenAI (1536)~~ ✅ | P1 | OpenAI, 1536 ([ADR 0017](adr/0017-embeddings-openai-1536.md)) |
| ~~T2~~ | ~~Decisão de negócio nº 5: a plataforma vira prontuário eletrônico?~~ ✅ | P1 | **Sim**, a partir da transcrição ([ADR 0018](adr/0018-prontuario-eletronico.md)); itens P1–P6 abaixo |
| ~~T3~~ | ~~Transcrição local (`faster-whisper`) como padrão; API de terceiro só por opt-in~~ ✅ | P1 | [ADR 0019](adr/0019-captura-e-transcricao-local.md); `requirements-transcricao.txt` |
| ~~T4~~ | ~~Pipeline áudio → trechos → AES-GCM → embeddings → pgvector (HNSW)~~ ✅ | P2 | Blocos de 20 s do microfone de cada participante; embeddings ainda no provedor falso (falta a chave da OpenAI) |
| T5 | "Baixar" e "excluir minha transcrição" | P2 | Art. 18 |
| ~~T6~~ | ~~Acesso à transcrição só pelo par paciente–profissional da sessão (troca de profissional não leva histórico)~~ ✅ | P1 com T4 | Acesso por sessão; admin e estranhos recebem 404 |
| T7 | Anonimização das transcrições para o conjunto de IA (nomes, contatos, registros, datas, locais) | P1 antes de usar dado para IA | ADR 0015; LGPD art. 12 |
| T8 | Captura seguir o mudo do daily.co (eventos do `daily-js`): hoje quem silencia na chamada continua transcrito | P1 antes do daily.co em produção | ADR 0019 |
| T9 | Medir quantas sessões simultâneas a CPU da VPS transcreve (métrica `psiconnect_transcricao_processamento_segundos`) e escolher entre `base` e `small` | P1 antes de abrir para volume | ADR 0019 |
| T10 | Embeddings reais da OpenAI (ADR 0017), com custo contabilizado como a IA | P1 | Depende da `OPENAI_API_KEY` |
| T11 | HTTPS na VPS: sem TLS o navegador não libera o microfone | P1 para produção | ADR 0019 |

## Prontuário eletrônico (ADR 0018)

Depende da transcrição (T4). Fluxo: transcrição → pré-análise por IA →
rascunho na lista do psicólogo → ele complementa e confirma com o próprio login
→ só então o valor da sessão é liberado para repasse.

| # | Item | Prio | Observação |
|---|---|---|---|
| P1 | Modelo `Prontuario` por sessão (rascunho da IA separado do texto confirmado; cifrado; acesso só do profissional da sessão) | P1 com T4 | Confirmado guarda quem, quando e hash da versão |
| P2 | Pré-análise da sessão pela IA (`IAService`, finalidade `pre_analise_sessao`): DeepSeek na fase de testes, só sessão sintética até S6 | P1 com T4 | Custo por sessão já é contabilizado (ADR 0016) |
| P3 | Lista de rascunhos do psicólogo, por paciente: avaliar durante a sessão, logo ao encerrar ou depois | P1 | Contador no painel; pendências antigas em destaque |
| P4 | Complementar e confirmar com reautenticação; **repasse da sessão só com prontuário confirmado** | P1 | Extrato: "aguardando prontuário" x "liberada" |
| P5 | Exportar o prontuário (PDF) | P2 | Res. CFP 001/2009: guarda mínima de 5 anos |
| P6 | Modelo próprio de IA focado em psicologia/terapias, como novo `IAProvider` | P3 | Em desenvolvimento fora deste repositório; treina só com o conjunto anonimizado (T7) |
| P7 | Nova versão dos termos (transcrição, uso) explicando pré-análise por IA e prontuário; novo aceite | P1 antes de P2 com dado real | Hoje os termos dizem que a transcrição não é prontuário |
| P8 | Prontuário manual para sessão sem transcrição (falha técnica), para o profissional não ficar sem receber | P2 | |

## Observabilidade e custos

| # | Item | Prio | Observação |
|---|---|---|---|
| ~~O1~~ | ~~Métrica em toda rota, Prometheus + Grafana em containers, dashboard de performance~~ ✅ | P1 | [ADR 0016](adr/0016-observabilidade-e-custos.md); `make observabilidade-up` |
| ~~O2~~ | ~~Custos do mês: IA (por sessão), vídeo, banco e arquivos, com tela no admin~~ ✅ | P1 | `/admin/financeiro/custos` e painel "Custos" no Grafana |
| ~~O3~~ | ~~IA de teste com os créditos do DeepSeek, orçamento mensal e saldo da conta~~ ✅ | P1 | `make ia-testar`; só dado sintético |
| ~~O4~~ | ~~Conferir os preços de IA e de armazenamento~~ ✅ | P1 | IA pela tabela do DeepSeek (modelo e pico); hospedagem na VPS própria: disco no custo fixo `infra.custo_vps_mensal_brl` e ocupação contra `infra.disco_vps_gb` (**preencher os dois em Parâmetros**) |
| ~~O5~~ | ~~Alertas (app fora, worker parado, 5xx, latência, orçamento de IA em 80%, saldo de IA baixo, franquia de vídeo)~~ ✅ | P2 | `observabilidade/alertas.yml`, painel "Alertas ativos" no Grafana |
| O6 | Canal de notificação dos alertas (e-mail, Telegram, WhatsApp...) | P3 | **Adiado** por decisão (2026-12-02): por enquanto, só no Grafana |

## Fase 2 — pagamentos (⛔ parado, ver roadmap)

B1–B6 do [roadmap](05-roadmap.md#backlog--mercado-pago--mercado-livre-parado):
OAuth do profissional, estorno ponta a ponta, `RegraComissao` com override,
homologação em sandbox, conciliação de repasses, Checkout Pro. Mais a decisão de
negócio nº 2 (créditos quando o profissional sai).

## Fases 6 e 7

- Nota fiscal (`NotaFiscalProvider`, Focus NFe/eNotas) — ⛔ depende do split real
  e da decisão de negócio nº 4.
- Admin: relatórios, gestão de taxonomias pela interface, consulta à trilha de
  auditoria.
- Produção: backups cifrados com teste de restore, observabilidade em produção
  (a local está pronta, ADR 0016), pgBouncer,
  deploy, runbook, teste de carga.

## Divergências do brief original a decidir

O [brief](ideias.md) pede coisas que o produto implementou de outro jeito. Não
são bugs, mas precisam de decisão explícita do dono do produto:

| # | Brief | Implementado | Decisão pendente |
|---|---|---|---|
| D1 | Pacotes de 10, 20 e 30 sessões, com **+2 sessões grátis** | Avulso, pacote de 5 e de 10 (`app/seeds/planos.py`) | Manter ou trocar os planos e criar o bônus |
| D2 | Paciente entra só com nome e celular e descreve o problema num **chat** | Cadastro com e-mail/senha e seleção de sintomas | Login por celular (OTP) e triagem por texto livre |
| D3 | Gravação da sessão | Proibida — só transcrição ([ADR 0003](adr/0003-sem-gravacao-apenas-transcricao.md)) | Manter (recomendado, LGPD) |
| D4 | App mobile | PWA ([ADR 0012](adr/0012-pwa-sem-cache-de-dado-clinico.md)) | Avaliar se lojas de app são exigência |
| D5 | Análise de sentimento por IA | Não iniciado | Fica depois da Fase 5 |
| D6 | Trocar de profissional no meio do tratamento | Créditos atrelados ao profissional | Liga com a decisão de negócio nº 2 |

## Fora deste repositório

A segunda metade de [`ideias.md`](ideias.md) descreve outro sistema (gestão da
Pectec: estoque descentralizado, fornecedores, cotação de controle de acesso,
custos de infraestrutura 24x7, campanhas de marketing). Não é escopo do
PsiConnect; se for adiante, merece repositório próprio.
