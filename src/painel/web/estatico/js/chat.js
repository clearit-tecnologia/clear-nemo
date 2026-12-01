/*
 * Chatbot (melhoria progressiva): ao enviar, desabilita o botão e mostra "Buscando nas fontes...".
 * Sem JS o formulário funciona normalmente. Sem inline: compatível com a CSP `script-src 'self'`.
 */
(function () {
  "use strict";

  function aoEnviar(evento) {
    var form = evento.currentTarget;
    if (form.getAttribute("data-enviando") === "sim") {
      evento.preventDefault();
      return;
    }
    form.setAttribute("data-enviando", "sim");
    var botao = form.querySelector("[data-chat-enviar]");
    var status = form.querySelector("[data-chat-status]");
    if (botao) {
      window.setTimeout(function () { botao.disabled = true; }, 0);
    }
    if (status) {
      status.textContent = "Buscando nas fontes...";
    }
  }

  function iniciar() {
    var forms = document.querySelectorAll("form[data-chat]");
    for (var i = 0; i < forms.length; i++) {
      forms[i].addEventListener("submit", aoEnviar);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciar);
  } else {
    iniciar();
  }
})();
