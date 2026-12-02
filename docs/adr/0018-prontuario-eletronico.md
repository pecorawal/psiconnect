# ADR 0018 — A plataforma vira prontuário eletrônico, a partir da transcrição

- **Status:** aceita (decisão de produto); implementação no backlog (P1–P5)
- **Data:** 2026-12-02
- **Resolve:** T2 / decisão de negócio nº 5
- **Revê:** a frase "a transcrição não é prontuário" de
  [04-lgpd-e-compliance.md](../04-lgpd-e-compliance.md) e dos termos de
  transcrição (ADR 0015) — continua verdadeira para a **transcrição**; o
  prontuário passa a ser outro documento, feito na plataforma.

## Contexto

O dono do produto decidiu, em 2026-12-02, que a plataforma oferece prontuário
eletrônico, com este fluxo:

1. A sessão é transcrita (Fase 5).
2. A plataforma faz uma **pré-análise** da sessão com IA e gera um **rascunho
   de prontuário**. Na fase de testes a IA é o DeepSeek; está em
   desenvolvimento um **modelo próprio, focado em psicologia e terapias**, que
   vai produzir um prontuário pré-pronto sobre o paciente.
3. O rascunho cai numa **lista de rascunhos** do psicólogo, por paciente. Ele
   avalia **durante a sessão, logo que ela termina ou depois**.
4. O psicólogo **complementa com as suas observações** daquela sessão, e pode
   **exportar** o prontuário.
5. Para **receber o valor da sessão concluída**, ele precisa entrar com o
   próprio login, **descrever e confirmar** o prontuário.

## Decisão

- **Rascunho é da IA; prontuário é do psicólogo.** Nada gerado pela IA vale
  como registro até o profissional revisar, complementar e confirmar. O
  documento confirmado guarda quem confirmou, quando, e a versão do texto
  (hash), como o aceite de termo; o rascunho original fica separado, marcado
  como gerado por IA (modelo e versão).
- **Confirmação libera o repasse.** Sessão realizada sem prontuário confirmado
  não entra como valor a receber do profissional. A confirmação exige a sessão
  autenticada do próprio profissional (com reautenticação, por ser ato de
  responsabilidade técnica).
- **IA pela porta existente.** A pré-análise é uma finalidade do `IAService`
  (`pre_analise_sessao`): custo por sessão, orçamento e métricas valem
  (ADR 0016). O modelo próprio entra como outro `IAProvider`, sem mexer no fluxo.
- **Sigilo e acesso como a transcrição.** Conteúdo cifrado (AES-GCM), acesso só
  do profissional da sessão; troca de profissional não leva o histórico
  (ADR 0015, T6).
- **Dado real só depois do jurídico.** Enquanto o parecer (S6, ampliado para o
  prontuário) não sair, a pré-análise com DeepSeek roda só com sessões
  sintéticas; o modelo próprio treina só com o conjunto anonimizado (T7).

## Consequências

- **Res. CFP 001/2009**: guarda mínima de 5 anos do registro documental — a
  retenção do prontuário confirmado deixa de seguir a da transcrição; revogar
  o consentimento apaga a transcrição, mas não o prontuário que o profissional
  tem obrigação de manter. Precisa de política de retenção própria.
- **Termos**: os termos de transcrição (paciente e profissional) e de uso
  ganham nova versão, explicando a pré-análise por IA e o prontuário; exige
  novo aceite.
- **Financeiro**: o extrato do profissional passa a distinguir "realizada,
  aguardando prontuário" de "liberada para repasse".
- Sessão sem transcrição (por falha técnica) também precisa de caminho para o
  prontuário manual, senão o profissional não recebe.
