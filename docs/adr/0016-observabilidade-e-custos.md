# ADR 0016 — Métricas em toda rota, custos contabilizados e IA de teste com orçamento

- **Status:** aceita
- **Data:** 2026-12-02

## Contexto

O orçamento do projeto é curto. O dono do produto pediu, em 2026-12-02:

- **toda API com métrica**, num dashboard de performance (Prometheus + Grafana
  em containers próprios);
- **contabilizar os custos**: IA, banco de dados, arquivos (fotos e
  documentos) e, por extensão, o vídeo (V2);
- usar, **só na fase de testes**, os créditos que ele tem no DeepSeek, e saber
  quanto **cada sessão** consome deles.

## Decisão

1. **Métrica HTTP automática.** Um middleware ASGI puro (`app/core/metricas.py`)
   mede contagem, latência e status de **toda** rota pelo *molde*
   (`/sessao/{agendamento_id}/sala`), nunca pelo caminho real: id em rótulo
   explode as séries e põe identificador de paciente no Prometheus. URL sem
   rota vira `sem_rota`. Rota nova já nasce medida; métrica de negócio nova é
   declarada no mesmo módulo.
2. **`/metrics` fechado por token.** Só responde com o bearer `METRICAS_TOKEN`
   (gerado pelo `make env`); sem token configurado, ou com token errado, 404. O
   volume de atendimentos é informação de negócio.
3. **Worker com métricas próprias** em `127.0.0.1:9101`: execuções, itens e
   duração por tarefa, hora do último ciclo e, a cada ~5 min, os **custos do
   mês** (calculá-los a cada leitura do Prometheus custaria consultas demais).
4. **Custos como estimativa explícita.** `CustosService` junta IA (soma de
   `uso_ia`), vídeo (V2), banco (`pg_database_size`) e arquivos (varredura do
   bucket), com preços em `ParametroSistema`. O único número real é o **saldo
   da conta de IA**, lido da API do provedor, que serve para conferir os outros.
   Tela em `/admin/financeiro/custos` (módulo `financeiro`).
5. **Toda chamada de IA passa pelo `IAService`.** Ele recusa quando o gasto do
   mês atingiu `ia.orcamento_mensal_usd` (protege créditos curtos), grava
   tokens e custo em `uso_ia` — por sessão, quando há uma — e alimenta as
   métricas. **`uso_ia` não guarda prompt nem resposta**, só números.
6. **DeepSeek só para teste.** `IA_PROVIDER=deepseek` (API compatível com
   OpenAI) não sobe em produção e só pode receber **dado sintético** até o
   parecer jurídico (S6): processa fora do Brasil, e transcrição é dado
   sensível de saúde. A suíte força `IA_PROVIDER=fake`: teste nenhum gasta
   crédito.

## Consequências

- `make observabilidade-up` sobe Prometheus (`127.0.0.1:9095`, retenção de 30
  dias) e Grafana (`http://localhost:3000`, senha `GRAFANA_SENHA_ADMIN`) com o
  dashboard "PsiConnect — plataforma" provisionado.
- `make ia-testar` faz uma chamada curta e mostra tokens, custo e saldo.
- Os contadores de tokens do app zeram quando ele reinicia; o total do mês que
  vale é o de `uso_ia`, publicado pelo worker.
- **Preço de IA por modelo e horário**: o provider conhece a própria tabela
  (`PRECOS_PICO` do DeepSeek, conferida em 2026-12-02; fora do pico custa a
  metade). Os parâmetros `ia.preco_*` são só a reserva para modelo
  desconhecido. Preço de armazenamento continua estimativa até se decidir a
  hospedagem.
- Regras de alerta em `observabilidade/alertas.yml` (validadas com
  `promtool`), visíveis no painel "Alertas ativos". Um teste garante que
  alertas e dashboard só citam métricas que existem no código.
