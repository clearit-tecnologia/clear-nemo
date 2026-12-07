import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

afterEach(() => {
  cleanup();
  document.documentElement.removeAttribute("data-tema");
  document.cookie = "painel_tema=; Max-Age=0; Path=/";
});
