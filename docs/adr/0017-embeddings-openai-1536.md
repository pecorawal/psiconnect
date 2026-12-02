# ADR 0017 — Embeddings da OpenAI, 1536 dimensões

- **Status:** aceita
- **Data:** 2026-12-02
- **Resolve:** T1 do backlog

## Contexto

A busca vetorial da Fase 5 precisa de um modelo de embeddings, e a dimensão do
vetor fica fixada na migration: trocar depois custa re-embedding de tudo. As
opções eram um modelo local (1024 dimensões, sem custo por chamada) ou a API da
OpenAI (1536).

## Decisão

**OpenAI, 1536 dimensões** — decisão do dono do produto em 2026-12-02. A coluna
e o `EMBEDDING_DIM=1536` atuais ficam como estão.

## Consequências

- O `EmbeddingProvider` real usa a API da OpenAI e exige `OPENAI_API_KEY`; até
  lá, o fake segue em dev e na suíte.
- Cada embedding passa pela mesma contabilização de custo da IA generativa
  ([ADR 0016](0016-observabilidade-e-custos.md)).
- O texto enviado sai do Brasil: vale a mesma restrição do ADR 0016 — só dado
  sintético até o parecer jurídico (S6) e, com dado real, só o conjunto
  anonimizado (T7).
