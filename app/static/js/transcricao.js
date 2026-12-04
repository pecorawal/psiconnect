// Transcrição da sessão (ADR 0019): cada participante envia o PRÓPRIO
// microfone ao servidor, em blocos curtos e independentes.
//
// Por que blocos que param e recomeçam, e não um MediaRecorder contínuo com
// timeslice: com timeslice só o primeiro pedaço tem o cabeçalho do webm, e os
// outros sozinhos não são decodificáveis. Parando e recomeçando, cada bloco é
// um arquivo completo, que o servidor transcreve e descarta em seguida.
//
// O áudio não é guardado em lugar nenhum: nem aqui, nem no servidor.

(function () {
  "use strict";

  var raiz = document.getElementById("transcricao");
  if (!raiz || !window.MediaRecorder || !navigator.mediaDevices) {
    if (raiz) estado("indisponivel", "Este navegador não permite a transcrição.");
    return;
  }

  var URL_AUDIO = raiz.getAttribute("data-url");
  var BLOCO_MS = 20000;
  var csrf = document.body.getAttribute("data-csrf") || "";
  var tipo = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/webm"].find(
    function (t) { return MediaRecorder.isTypeSupported(t); }
  ) || "";
  var gravador = null;
  var fluxo = null;
  var encerrando = false;

  function estado(chave, texto) {
    raiz.setAttribute("data-estado", chave);
    var rotulo = raiz.querySelector("[data-rotulo]");
    if (rotulo) rotulo.textContent = texto;
  }

  function enviar(blob, aoSair) {
    if (!blob || blob.size === 0) return;
    fetch(URL_AUDIO, {
      method: "POST",
      body: blob,
      headers: { "Content-Type": blob.type || "audio/webm", "X-CSRF-Token": csrf },
      credentials: "same-origin",
      // Na saída da página o último bloco ainda precisa chegar.
      keepalive: !!aoSair && blob.size < 60000,
    })
      .then(function (r) {
        if (r.ok) estado("ativa", "Transcrição ativa");
        else if (r.status === 409 || r.status === 422) parar();
        else estado("erro", "Transcrição com falha; tentando de novo.");
      })
      .catch(function () {
        estado("erro", "Sem conexão; a transcrição volta quando a rede voltar.");
      });
  }

  function gravarBloco() {
    if (encerrando || !fluxo) return;
    gravador = new MediaRecorder(fluxo, tipo ? { mimeType: tipo, audioBitsPerSecond: 24000 } : {});
    var pedacos = [];
    gravador.ondataavailable = function (e) { if (e.data && e.data.size) pedacos.push(e.data); };
    gravador.onstop = function () {
      enviar(new Blob(pedacos, { type: gravador.mimeType }), encerrando);
      if (!encerrando) gravarBloco();
    };
    gravador.start();
    setTimeout(function () {
      if (gravador && gravador.state === "recording") gravador.stop();
    }, BLOCO_MS);
  }

  function parar() {
    encerrando = true;
    if (gravador && gravador.state === "recording") gravador.stop();
    if (fluxo) fluxo.getTracks().forEach(function (t) { t.stop(); });
  }

  navigator.mediaDevices
    .getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
    .then(function (f) {
      fluxo = f;
      estado("ativa", "Transcrição ativa");
      gravarBloco();
    })
    .catch(function () {
      estado("sem_microfone", "Sem acesso ao microfone: a transcrição não está sendo feita.");
    });

  // Encerrar a sessão ou sair da página manda o que já foi falado.
  window.addEventListener("pagehide", parar);
  document.addEventListener("submit", function (e) {
    if (e.target && e.target.matches("[data-encerra-sessao]")) parar();
  });
})();
