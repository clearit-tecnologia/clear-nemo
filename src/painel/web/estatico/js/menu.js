/*
 * Menu de navegação: <details data-menu open> no HTML (sem JS, o menu fica sempre aberto).
 * Com JS: no celular começa recolhido; no desktop (≥ 64em) fica sempre aberto, e o <summary>
 * é escondido pelo CSS. Sem inline: compatível com a CSP `script-src 'self'`.
 */
(function () {
  "use strict";

  if (!window.matchMedia) {
    return;
  }

  var desktop = window.matchMedia("(min-width: 64em)");

  function ajustar() {
    var menus = document.querySelectorAll("details[data-menu]");
    for (var i = 0; i < menus.length; i++) {
      menus[i].open = desktop.matches;
    }
  }

  function iniciar() {
    ajustar();
    if (desktop.addEventListener) {
      desktop.addEventListener("change", ajustar);
    } else if (desktop.addListener) {
      desktop.addListener(ajustar);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciar);
  } else {
    iniciar();
  }
})();
