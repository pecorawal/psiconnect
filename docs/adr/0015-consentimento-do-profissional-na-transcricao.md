# ADR 0015 — Consentimento do profissional para a transcrição

- **Status:** aceita
- **Data:** 2026-11-30
- **Resolve:** pendência 3 de [compliance](../04-lgpd-e-compliance.md) (item S2 do backlog)

## Contexto

A transcrição converte em texto tudo o que é dito na sessão, inclusive as falas
do profissional. Até aqui só o paciente consentia (o disclaimer por sessão,
`CONSENT_TRANSCRICAO`), e a coluna `sessoes.transcricao_consentida` dava a
entender que aquele aceite valia pela conversa inteira. O profissional também é
titular dos dados da própria voz, e a decisão clínica de transcrever um
atendimento específico é dele.

## Decisão

1. **Termo próprio**, `CONSENT_TRANSCRICAO_PROFISSIONAL`, versionado como os
   demais. O texto diz que a transcrição não é prontuário e que recusar não tem
   consequência.
2. **Por sessão**, como o do paciente: o aceite é gravado com `sessao_id` e o
   hash do texto vigente. Um aceite global seria menos atrito, mas tiraria do
   profissional a decisão caso a caso (um paciente em crise, um tema que ele
   prefere não ver por escrito).
3. **Opcional para entrar.** O profissional vê o termo antes da sala e entra com
   ou sem transcrição; só o aceite é registrado. Consentimento condicionado ao
   acesso ao trabalho não seria livre.
4. **Transcreve só com os dois.** `Sessao.transcricao_ativa` exige
   `transcricao_consentida_paciente` **e** `transcricao_consentida_profissional`
   (a coluna antiga foi renomeada na migration `0007`). O pipeline da Fase 5
   deve olhar só para essa propriedade.
5. **Os dois sabem.** A sala mostra "Transcrição ativa" ou "Sem transcrição"
   para paciente e profissional: o paciente consentiu esperando transcrição e
   precisa ver quando ela não vai acontecer.

## Consequências

- O paciente continua sem poder entrar sem consentir (comportamento anterior,
  não alterado aqui). É uma assimetria a revisitar com o parecer jurídico (S6):
  se o consentimento do paciente também deve ser livre, ele precisaria de uma
  opção de entrar sem transcrição.
- Revogar no meio da sessão ainda não existe; entra com o pipeline (Fase 5).
- Um enum novo em `tipo_termo`: o downgrade não o remove (Postgres não tem
  `DROP VALUE`), e o `ADD VALUE IF NOT EXISTS` mantém o ciclo idempotente.
