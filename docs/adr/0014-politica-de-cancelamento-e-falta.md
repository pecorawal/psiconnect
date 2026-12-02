# ADR 0014 — Política de cancelamento e falta

- **Status:** aceita
- **Data:** 2026-11-29
- **Resolve:** decisão de negócio nº 3 do [roadmap](../05-roadmap.md)

## Contexto

Até aqui, cancelar sempre devolvia o crédito e a falta do paciente o consumia,
sem que ninguém tivesse decidido isso: era o "benefício da dúvida" anotado no
código. Também não havia tela de cancelamento, e um horário cancelado voltava
para a agenda sem que o profissional soubesse ou pudesse impedir.

## Decisão

Definida pelo dono do produto em 2026-11-29:

1. **Falta do paciente consome a sessão.** A falta do profissional a devolve ao
   saldo do paciente, que não paga pela ausência de quem atende.
2. **Cancelamento pelo paciente com pelo menos 2h de antecedência não consome a
   sessão**; ela volta para o saldo. Com menos de 2h, consome, como uma falta.
   As 2h são o parâmetro `agendamento.antecedencia_cancelamento_gratuito_h`
   (`ParametroSistema`), editável pelo admin. Exatamente 2h ainda vale como a
   tempo.
3. **Cancelamento pelo profissional sempre devolve** a sessão. Pela tela (N6)
   ele pode bloquear o horário no mesmo ato; o motivo que escreve fica
   registrado mas não vai no e-mail ao paciente (texto livre pode ter dado
   clínico, ADR 0013).
4. **Depois de cancelar a tempo, o paciente escolhe**: reagendar agora (abre a
   grade do mesmo profissional, na especialidade da sessão cancelada, onde está
   o crédito) ou deixar a sessão no saldo para marcar depois. O crédito volta
   no cancelamento, não na escolha: fechar a página não faz ninguém perder nada.
5. **O horário volta livre na hora.** O profissional vê no painel que o paciente
   cancelou, se foi a tempo, e se outro paciente já ocupou o horário. Se não
   quiser receber outra pessoa ali, **trava** o horário: vira um
   `BloqueioAgenda` com o mesmo intervalo, que some dos slots. Travar vale para
   todos, inclusive para quem cancelou; para remarcar com ele, o profissional
   libera e o paciente marca.
6. **O servidor respeita o bloqueio.** `reservar` recusa horário que cruza um
   `BloqueioAgenda`, e a trava usa o mesmo advisory lock da reserva. Antes, só a
   tela escondia o horário bloqueado.

## Consequências

- O "a tempo" mostrado ao profissional vem do crédito (consumido e preso à
  consulta ou não), não da conta refeita com o parâmetro de hoje. Mudar o
  parâmetro não reescreve o passado.
- Quem pagou avulso também recebe a sessão de volta como **crédito**, não como
  dinheiro. O estorno em dinheiro continua no B2, parado com o Mercado Pago.
- Uma sessão confirmada só se cancela antes de começar. Reserva ainda sem
  pagamento não passa por aqui: ela expira sozinha (`expirar_reservas`).
- O texto dos termos de uso diz só "conforme a política vigente". Pôr as 2h no
  texto exige nova versão dos termos, com novo aceite (ver `app/seeds/termos.py`).
