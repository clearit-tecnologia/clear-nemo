/*
 * Botão "Copiar" (melhoria progressiva). Marcação:
 *   <button data-copiar="ID_DO_TEXTO" data-copiar-status="ID_DO_STATUS" hidden>Copiar</button>
 * Usa navigator.clipboard quando disponível (contexto seguro); senão seleciona o texto e tenta
 * document.execCommand("copy"); se falhar, deixa o texto selecionado e orienta Ctrl+C.
 * Nada é enviado a lugar nenhum. Sem inline: compatível com a CSP `script-src 'self'`.
 */
(function () {
  "use strict";

  function avisar(botao, texto) {
    var id = botao.getAttribute("data-copiar-status");
    var alvo = id ? document.getElementById(id) : null;
    if (alvo) {
      alvo.textContent = "";
      window.setTimeout(function () { alvo.textContent = texto; }, 50);
    }
  }

  function selecionar(elemento) {
    elemento.focus();
    if (typeof elemento.select === "function") {
      elemento.select();
      return;
    }
    var faixa = document.createRange();
    faixa.selectNodeContents(elemento);
    var selecao = window.getSelection();
    selecao.removeAllRanges();
    selecao.addRange(faixa);
  }

  function alternativa(botao, elemento) {
    selecionar(elemento);
    var copiou = false;
    try {
      copiou = document.execCommand("copy");
    } catch (erro) {
      copiou = false;
    }
    avisar(botao, copiou ? "Texto copiado." : "Texto selecionado. Use Ctrl+C (ou Cmd+C) para copiar.");
  }

  function copiar(evento) {
    var botao = evento.currentTarget;
    var elemento = document.getElementById(botao.getAttribute("data-copiar"));
    if (!elemento) {
      return;
    }
    var texto = "value" in elemento ? elemento.value : elemento.textContent;
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(texto).then(
        function () { avisar(botao, "Texto copiado."); },
        function () { alternativa(botao, elemento); }
      );
    } else {
      alternativa(botao, elemento);
    }
  }

  function iniciar() {
    var botoes = document.querySelectorAll("[data-copiar]");
    for (var i = 0; i < botoes.length; i++) {
      botoes[i].hidden = false;
      botoes[i].addEventListener("click", copiar);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciar);
  } else {
    iniciar();
  }
})();
