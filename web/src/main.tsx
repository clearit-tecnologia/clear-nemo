import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
// Titillium Web (Manual de Marca ClearIT), auto-hospedada pelo build: 300 apoio, 400 texto, 600/700 títulos.
import "@fontsource/titillium-web/latin-300.css";
import "@fontsource/titillium-web/latin-ext-300.css";
import "@fontsource/titillium-web/latin-400.css";
import "@fontsource/titillium-web/latin-ext-400.css";
import "@fontsource/titillium-web/latin-600.css";
import "@fontsource/titillium-web/latin-ext-600.css";
import "@fontsource/titillium-web/latin-700.css";
import "@fontsource/titillium-web/latin-ext-700.css";
import "@fontsource/titillium-web/latin-400-italic.css";
import "./estilos/tokens.css";
import "./estilos/base.css";
import "./estilos/componentes.css";
import { App } from "./App";
import { aplicarTemaInicial } from "./util/tema";

aplicarTemaInicial();

const raiz = document.getElementById("raiz");
if (!raiz) throw new Error("Elemento #raiz ausente no index.html");

createRoot(raiz).render(
  <StrictMode>
    <BrowserRouter basename="/app">
      <App />
    </BrowserRouter>
  </StrictMode>,
);
