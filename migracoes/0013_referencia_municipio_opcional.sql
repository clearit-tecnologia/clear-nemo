-- 0013 — Município opcional em clientes públicos (decisão do usuário em 27/11/2026).
-- A "LISTAGEM DE CLIENTES" do ERP não traz a cidade, e o painel só usa esfera e UF. Vazio vira NULL e não
-- gera pendência. Minimização de dados (LGPD art. 6º, III).

ALTER TABLE referencia.cliente_publico ALTER COLUMN municipio DROP NOT NULL;
