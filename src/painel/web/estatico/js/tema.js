/*
 * Alternância de tema claro/escuro (melhoria progressiva; sem JS o tema segue o sistema ou o cookie).
 * Grava o cookie `painel_tema` (lido pelo servidor para renderizar `data-tema` sem piscar) e altera
 * `data-tema` em <html>. O botão nasce com `hidden` e só aparece quando este script roda.
 * Sem inline: compatível com a CSP `script-src 'self'`.
 */
(function () {
  "use strict";

  var raiz = document.documentElement;
  var escuroNoSistema = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  var UM_ANO = 60 * 60 * 24 * 365;

  function temaEfetivo() {
    var tema = raiz.getAttribute("data-tema");
    if (tema === "claro" || tema === "escuro") {
      return tema;
    }
    return escuroNoSistema && escuroNoSistema.matches ? "escuro" : "claro";
  }

  function gravarCookie(tema) {
    var seguro = window.location.protocol === "https:" ? "; Secure" : "";
    document.cookie = "painel_tema=" + tema + "; Path=/; Max-Age=" + UM_ANO + "; SameSite=Lax" + seguro;
  }

  function atualizarBotoes() {
    var escuro = temaEfetivo() === "escuro";
    var botoes = document.querySelectorAll("[data-alternar-tema]");
    for (var i = 0; i < botoes.length; i++) {
      botoes[i].setAttribute("aria-pressed", escuro ? "true" : "false");
    }
  }

  function alternar() {
    var novo = temaEfetivo() === "escuro" ? "claro" : "escuro";
    raiz.setAttribute("data-tema", novo);
    gravarCookie(novo);
    atualizarBotoes();
  }

  function iniciar() {
    var botoes = document.querySelectorAll("[data-alternar-tema]");
    for (var i = 0; i < botoes.length; i++) {
      botoes[i].hidden = false;
      botoes[i].addEventListener("click", alternar);
    }
    atualizarBotoes();

    if (escuroNoSistema) {
      var aoMudar = function () {
        atualizarBotoes();
      };
      if (escuroNoSistema.addEventListener) {
        escuroNoSistema.addEventListener("change", aoMudar);
      } else if (escuroNoSistema.addListener) {
        escuroNoSistema.addListener(aoMudar);
      }
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciar);
  } else {
    iniciar();
  }
})();
