# ADR 0019 — Captura do microfone de cada participante e transcrição local em blocos

- **Status:** aceita
- **Data:** 2026-12-03
- **Implementa:** T3 e T4 do backlog, dentro do [ADR 0003](0003-sem-gravacao-apenas-transcricao.md)
  (só texto, áudio nunca persistido)

## Contexto

O ADR 0003 decidiu transcrever em memória e descartar o áudio, de preferência
localmente (`faster-whisper`). Faltava resolver **como o áudio chega ao
servidor**: a sala de vídeo é um iframe do provedor (daily.co, ou a sala
simulada em dev), e a página não tem acesso ao áudio da chamada.

As alternativas eram: a transcrição do próprio provedor (envia o áudio a um
terceiro nos EUA, com custo por minuto); um robô que entra na sala pelo SDK do
provedor (mais uma peça pesada rodando o tempo todo); ou capturar no navegador.

## Decisão

1. **Cada participante envia o próprio microfone.** Na página da sala, um
   script (`static/js/transcricao.js`) abre o microfone e grava **blocos
   independentes de 20 s** (o gravador para e recomeça, para cada bloco ser um
   webm/opus completo), que vão por `POST /sessao/{id}/audio`.
2. **O falante vem de quem enviou.** Profissional manda a voz dele, paciente a
   dele: não há separação de vozes a adivinhar.
3. **O bloco vive só na requisição.** O servidor transcreve em memória
   (`BytesIO`), cifra cada fala com AES-GCM (AAD `transcricao_id|ordem`),
   calcula o embedding e descarta o áudio. Não há fila: uma fila no banco
   seria áudio em disco.
4. **Linha do tempo pelo relógio do servidor**: o bloco termina quando chega e
   começa "duração" antes. O navegador não decide onde a fala entra.
5. **faster-whisper local**, modelo configurável (`WHISPER_MODELO`: `base` em
   máquina modesta, `small` com mais qualidade), CPU limitada por
   `WHISPER_THREADS`, VAD ligado. Medido em 2026-12-03: 6 s de áudio em 1,4 s
   com `base` e 2 threads.
6. **Só os dois da sessão leem** (`/sessao/{id}/transcricao`); a equipe
   administrativa recebe 404, como qualquer estranho. Isso também cumpre o T6:
   quem troca de profissional não leva o histórico, porque o acesso é por
   sessão.
7. **Métricas**: blocos por resultado, segundos de áudio, tempo de
   processamento (o quociente diz se a CPU da VPS dá conta) e falas por falante.

## Consequências

- **Microfone exige HTTPS.** O navegador só libera o `getUserMedia` em
  `localhost` ou com HTTPS: na VPS, o app precisa estar atrás de TLS.
- **Mudo do provedor.** A captura é nossa, independente do botão de mudo do
  daily.co: quem silencia o microfone na chamada continua sendo transcrito.
  Com o daily.co real, a captura precisa seguir o estado de mudo pelos eventos
  do `daily-js` antes de ir para produção (item T8).
- **CPU da VPS.** Cada sessão simultânea transcreve dois fluxos de áudio. Antes
  de abrir para volume, medir quantas sessões a VPS aguenta (item T9).
- O último bloco chega até 2 minutos depois do "encerrar"; depois disso, é
  recusado.
- Sem JavaScript ou sem permissão de microfone, a fala daquela pessoa não é
  transcrita, e a sala mostra isso no indicador.
- Os embeddings usam o provedor falso até existir a chave da OpenAI (ADR 0017);
  a coluna e o índice HNSW já estão prontos.
