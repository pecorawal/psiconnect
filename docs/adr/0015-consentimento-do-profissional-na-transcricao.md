# ADR 0015 — Transcrição obrigatória, com aceite do paciente e do profissional

- **Status:** aceita
- **Data:** 2026-11-30
- **Resolve:** pendência 3 de [compliance](../04-lgpd-e-compliance.md) (item S2 do backlog)
- **Mantém:** [ADR 0003](0003-sem-gravacao-apenas-transcricao.md) — áudio e vídeo não são gravados

## Contexto

A transcrição converte em texto tudo o que é dito na sessão, inclusive as falas
do profissional, mas só o paciente aceitava um termo (`CONSENT_TRANSCRICAO`), e
a coluna `sessoes.transcricao_consentida` dava a entender que aquele aceite
valia pela conversa inteira.

O dono do produto definiu, em 2026-11-30:

- a transcrição **não é opcional**: as transcrições serão base para ferramentas
  de IA da plataforma;
- o conteúdo é **sigiloso entre paciente e profissional**;
- quem **troca de profissional não leva o histórico**: por ética, cada
  profissional tem a própria abordagem de trabalho;
- **áudio e vídeo continuam sem gravação** (ADR 0003 vale).

## Decisão

1. **Aceite obrigatório dos dois, por sessão.** Paciente aceita
   `CONSENT_TRANSCRICAO`; profissional aceita o termo próprio,
   `CONSENT_TRANSCRICAO_PROFISSIONAL`. Sem o aceite, ninguém entra: o serviço
   recusa no lobby e na emissão do token da sala (a sala é acessível pela URL
   direta), e as rotas mandam de volta para o termo. Cada aceite é gravado com
   `sessao_id` e o hash do texto vigente.
2. **O termo diz tudo o que acontece**, porque consentimento sem finalidade
   informada é nulo (LGPD art. 8º, § 4º, e art. 9º):
   - transcrição obrigatória; áudio e vídeo **não** gravados;
   - texto cifrado, com conteúdo acessível só ao paciente e ao profissional
     daquela sessão;
   - **uso anonimizado para desenvolver ferramentas de IA**, sem nada que
     identifique paciente ou profissional;
   - trocar de profissional não leva o histórico (o texto do profissional diz
     também que o histórico de outros não vem para ele);
   - para o profissional: transcrição não é prontuário.
   A política de privacidade foi revisada no mesmo sentido.
3. **Texto exibido = texto provado.** As telas mostram o termo vigente na
   íntegra, além do resumo, e o aceite aponta para essa versão.
4. **Termo novo é versão nova.** `python -m app.seeds --publicar-termos`
   (`make publicar-termos`) encerra a versão vigente e publica a do código
   quando o texto difere; os aceites antigos continuam provando o que foi lido.
5. `Sessao.transcricao_ativa` exige os dois aceites
   (`transcricao_consentida_paciente` e `transcricao_consentida_profissional`,
   migration `0007`). O pipeline da Fase 5 deve olhar só para essa propriedade.

## Consequências

- **Regra para a Fase 5:** o acesso a transcrições é por par
  paciente–profissional da sessão. Um profissional novo do mesmo paciente não
  vê sessões anteriores com outro, e a busca vetorial filtra por isso.
- **Anonimização é obrigação técnica**, não só promessa do termo: o conjunto
  para IA precisa remover nomes, contatos, registros e demais identificadores
  (art. 12: dado anonimizado não é dado pessoal só se a anonimização não puder
  ser revertida com esforço razoável). Vira item próprio do backlog.
- **[JURÍDICO]** Condicionar o atendimento ao aceite exige destaque disso no
  termo (art. 9º, § 3º), o que foi feito, mas a validade de consentimento
  obrigatório para dado de saúde, e o uso para IA, entram no parecer S6.
- Um enum novo em `tipo_termo`: o downgrade não o remove (Postgres não tem
  `DROP VALUE`); o `ADD VALUE IF NOT EXISTS` mantém o ciclo idempotente.
