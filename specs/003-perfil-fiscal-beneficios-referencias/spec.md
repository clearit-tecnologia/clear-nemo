# Spec 003 — Perfil Fiscal, Mapa de Benefícios e tabelas de referência

Status: **rascunho (CHECKPOINT 1)** · Requisitos: RF10, RF11, RF13, RF14, MAP-01 · Semana: 28/10 a 06/11

## 1. Objetivo

Manter, de forma versionada e auditável, o conhecimento sobre a própria ClearIT que alimenta o
filtro (004) e a IA (005): o **Perfil Fiscal** (com lista de exclusão), o **Mapa de Benefícios** e
as **tabelas de referência** de clientes públicos e fornecedores — estas carregadas por CSV hoje e,
no futuro, pela API do novo ERP, sem mudar o restante do sistema.

## 2. Usuários

- **Administradoras** (Bianca e Katiane): editam perfil, lista de exclusão, mapa e fazem uploads.
- **Leitura**: consulta.
- **Sistema**: filtro e IA consomem o perfil e **apenas resumos agregados** das tabelas.

## 3. Rastreabilidade de requisitos

| ID | Descrição nesta spec |
| --- | --- |
| RF10 | Clientes públicos classificados por esfera/ente (`clientes_publicos.csv`). |
| RF11 | Perfil dos fornecedores por regime (`fornecedores.csv`). O destaque de IBS/CBS e a meta de 80% das compras não estão no MVP. |
| RF13 | Pendências de cadastro: cliente público sem esfera, fornecedor sem regime. "NCM sem cClassTrib" e responsável da pendência dependem do ERP e ficam fora do MVP. |
| RF14 | Versionamento do Perfil Fiscal (autor, data, antes/depois e justificativa obrigatória). |
| MAP-01 | Mapa de Benefícios da Zona Franca (escopo da seção 2 do documento, sem ID). |

Referência: `referencia/requisitos-v1.0.md` (documento de requisitos v1.0). Escopo e prioridade seguem o acordado com o cliente (ver `validacao-requisitos.md`, seção 0). IDs com prefixo local (ex.: `FLT-01`) não existem no documento e são escopo acordado.

## 4. Histórias de usuário

- **H1** Como administradora, quero editar o Perfil Fiscal da ClearIT, para que o filtro e a IA reflitam a realidade da empresa.
- **H2** Como administradora, quero excluir temas que não se aplicam (combustíveis, agro etc.), para que o filtro os descarte sem gastar IA.
- **H3** Como administradora, quero acompanhar cada benefício da Zona Franca e o que a reforma faz com ele, mudando o status só quando eu aprovar.
- **H4** Como administradora, quero subir a lista de clientes públicos e de fornecedores em CSV e ver o histórico de cargas.
- **H5** Como administradora, quero ver pendências de cadastro (cliente público sem esfera, fornecedor sem regime).
- **H6** Como administradora, quero que a troca das fixtures pelos arquivos reais seja só um novo upload.

## 5. Requisitos funcionais detalhados

> **20/12/2026: Perfil, Mapa, Referências e Auditoria migrados para React; Jinja2 removido do servidor** (ADR-100 do plano 008). As telas de §5.1 a §5.4 são as do React em `/app/perfil`, `/app/mapa` e
> `/app/referencias` (envio em `/app/referencias/enviar`), sobre a API `/api/perfil`, `/api/mapa` e
> `/api/referencias`; os endereços antigos (`/perfil`, `/mapa`, `/referencias/...`) só redirecionam (303), com a
> mesma permissão. **PRESUMIDO(fis-d003-justificativa-10)** (decisão do usuário, 20/12/2026): na web, a
> justificativa do Perfil (seção), do Mapa (status e decisão de sugestão) e da aprovação/recusa da carga tem no
> mínimo 10 caracteres, como na 004 e na 006; a observação do envio da carga continua opcional, mas, se vier, segue
> o mesmo mínimo. A CLI e os serviços da 003 seguem exigindo só justificativa não vazia (até 1000 caracteres).

### 5.1 Perfil Fiscal
- Documento estruturado (YAML ou equivalente), com schema validado, versão e data.
- Só administradoras editam; cada edição gera nova versão, auditada com autor, data, antes/depois
  e **justificativa obrigatória** (RF14).
- Conteúdo da **versão 0** (texto aprovado pelo fiscal):
  - Regime: Lucro Real; não optante do Simples Nacional (**confirmado em 29/10/2026**).
    - Regras de **emissão** pelo Simples: **não interessam**.
    - Regras que afetam o **recebimento** de notas de fornecedores do Simples: **interessam**.
      Confirmado na ata de 27/10/2026: há muitos fornecedores de pequeno porte (impacto na
      entrada, não na saída).
  - Operações: revenda de hardware e software (NF-e); serviços gerenciados SOC, COPS e Infra
    Moderna (NFS-e); locação de equipamentos com fatura de locação (inclui cliente público);
    notas de débito.
  - Clientes do setor público: regras de compras governamentais por ente (União, estado, DF, município).
  - Matriz no Amazonas (ZFM/Suframa), com benefícios de ICMS, IPI, PIS e Cofins na compra de
    equipamentos cuja revenda será em AM, AC, RO e RR (Amazônia Ocidental).
  - Interesse direto: split payment; cClassTrib.
- **Temas** do perfil (códigos usados pela 002/004/008): `locacao`, `notas_de_debito`,
  `split_payment`, `cclasstrib`, `fornecedores_simples`, `compras_publicas`, `zona_franca`,
  `revenda_hardware_software`, `servicos_ti`, `nfe`, `nfse`, `transicao`, `creditos`.
  Cada tema tem palavras-chave para a camada 1 do filtro.
- **Lista de exclusão** inicial (editável): combustíveis; agronegócio/produtor rural; saúde;
  imóveis/construção civil; cooperativas; seguros; serviços financeiros; emissão por MEI ou
  Simples Nacional; bens minerais; bebidas/tabaco (Imposto Seletivo sobre produtos que a ClearIT
  não comercializa) — ver D003-04. Cada exclusão tem um **código** estável (usado no motivo
  `exclusao:<codigo>` da spec 004) e palavras-chave.
- **Termos da trilha Zona Franca** (editáveis no perfil, usados pela spec 004 §5.1): Suframa, Zona
  Franca de Manaus/ZFM, Amazônia Ocidental, Áreas de Livre Comércio/ALC e outros aprovados pelo
  fiscal (ver D003-10 e D004-03).
- Tema nunca é apagado, só desativado, para manter estáveis os códigos usados pelas specs 002 e
  008 (ver D003-13).
- A lista de exclusão **nunca** vence a trilha Zona Franca (ver spec 004).

### 5.2 Mapa de Benefícios
- Um registro por benefício, com **código estável** (referenciado pela spec 005 em
  `beneficios_afetados`): nome, tributo atual, operação, região, base legal, status
  (`mantido` | `alterado` | `extinto` | `substituido` | `em_duvida`), evidência (vínculo a item
  oficial + trecho, conferido no texto extraído do item; ver D003-11) e, quando `substituido`, o
  benefício que o substitui (`substituido_por`).
- O Mapa tem uma **revisão** (número que cresce a cada mudança), gravada pela spec 005 em cada
  diagnóstico como "versão do Mapa".
- **Versão 0** derivada do perfil, todos `em_duvida`, base legal "a preencher pelo fiscal":
  1. ICMS — compra de equipamentos para revenda na Amazônia Ocidental (AM, AC, RO, RR);
  2. IPI — idem;
  3. PIS — idem;
  4. Cofins — idem.
- `substituido` (ata de 27/10/2026: benefícios podem ser "mantidos, extintos ou substituídos"):
  o benefício deixa de valer e é trocado por outro mecanismo. A mudança exige indicar o
  substituto, que pode ser cadastrado no mapa no mesmo passo, com sua própria base legal e
  status inicial `em_duvida`.
- Mudança de status só com **aprovação de administradora**, com justificativa e evidência de
  fonte oficial (exceto voltar para `em_duvida`, que só exige justificativa).
- A IA (005) pode **sugerir** mudança de status, que fica pendente até aprovação.

### 5.3 Tabelas de referência (CSV)
- Contratos fixos:
  - `clientes_publicos.csv`: `cnpj, razao_social, esfera (UNIAO|ESTADO|DF|MUNICIPIO), uf, municipio` (`municipio` opcional desde 27/11/2026: a listagem do ERP não traz a cidade; vazio não gera pendência)
  - `fornecedores.csv`: `cnpj, razao_social, regime (SIMPLES|SIMPLES_HIBRIDO|REGULAR|MEI|DESCONHECIDO), percentual_compras (opcional)`
- Validação no upload: cabeçalho exato, CNPJ com dígitos verificadores válidos (numérico ou
  alfanumérico), valores permitidos nos enumerados (esfera e regime **vazios são aceitos** e
  viram pendência, §5.4), UF válida, `percentual_compras` entre 0 e 100, CNPJ sem duplicidade
  no arquivo.
- CNPJ é a chave. Cada upload é uma **carga** registrada (quem, quando, arquivo, hash, linhas
  aceitas/rejeitadas, erros por linha).
- Comportamento da carga: ver D003-01 (substituição total vs. mesclagem).
- **Origem substituível**: o restante do sistema lê as tabelas por uma interface de "fonte de
  referência"; hoje a implementação é CSV, no futuro API do ERP.
- **Fixtures fictícias** com CNPJs fictícios porém válidos, cobrindo todas as esferas e regimes,
  inclusive linhas com esfera/regime ausente para testar RF13.
- **Resumo agregado** para a IA (Princípio 4): ex. "há clientes de esfera MUNICIPIO em AM e RR",
  "x% das compras de fornecedores SIMPLES". Nunca CNPJ, razão social ou município isolado.

### 5.4 Pendências (RF13)
- Cliente público sem esfera → pendência.
- Fornecedor sem regime ou com `DESCONHECIDO` → pendência.
- Pendências são listadas para as administradoras e resolvidas por nova carga.

## 6. Critérios de aceite

**CA003-01 — Perfil versão 0** (RF14)
Dado o sistema recém-instalado,
Quando o Perfil Fiscal for carregado,
Então existe a versão 0 com o texto aprovado, temas e lista de exclusão (com palavras-chave e termos da trilha Zona Franca aprovados pelo fiscal, D003-10), e ela passa na validação de schema.

**CA003-02 — Edição só por administradora** (RF14, RNF07)
Dado uma usuária com perfil `leitura`,
Quando tentar editar o Perfil Fiscal,
Então a operação é negada e registrada.

**CA003-03 — Nova versão do perfil** (RF14)
Dado uma administradora que adiciona "seguros" à lista de exclusão,
Quando salvar com justificativa,
Então é criada a versão N+1, a auditoria guarda antes/depois e a justificativa, e o filtro passa a usar a nova versão.

**CA003-04 — Perfil inválido** (RF14)
Dado uma edição que remove um campo obrigatório,
Quando salvar,
Então a edição é rejeitada com mensagem em pt-BR e a versão vigente não muda.

**CA003-05 — Mapa versão 0** (MAP-01)
Dado o sistema recém-instalado,
Quando o Mapa de Benefícios for consultado,
Então lista ICMS, IPI, PIS e Cofins para Amazônia Ocidental, todos `em_duvida`, base legal "a preencher pelo fiscal".

**CA003-06 — Mudança de status exige aprovação e evidência** (MAP-01, Princípio 3)
Dado um benefício `em_duvida`,
Quando uma administradora mudar para `alterado` sem evidência oficial,
Então a mudança é recusada; com evidência e justificativa, é aceita e auditada.

**CA003-07 — Sugestão da IA fica pendente** (MAP-01, Princípio 3)
Dado um diagnóstico que sugere status `extinto` para o benefício de IPI,
Quando o diagnóstico for gerado,
Então o mapa continua `em_duvida` e aparece uma sugestão pendente de aprovação.

**CA003-08 — Upload válido** (RF10)
Dado o `clientes_publicos.csv` de fixture com 20 linhas válidas,
Quando a administradora fizer upload,
Então 20 registros são carregados e a carga aparece no histórico com usuária, data e hash.

**CA003-09 — CNPJ inválido** (RF10, RF11)
Dado um CSV com uma linha com dígito verificador errado,
Quando for enviado,
Então a linha é rejeitada com o número da linha e o motivo, e o relatório da carga mostra o erro.

**CA003-10 — Cabeçalho errado** (RF10)
Dado um CSV com coluna `esfera_admin` no lugar de `esfera`,
Quando for enviado,
Então a carga inteira é rejeitada com mensagem indicando a coluna esperada.

**CA003-11 — Valor fora do domínio** (RF11)
Dado um fornecedor com regime `LUCRO_PRESUMIDO`,
Quando for enviado,
Então a linha é rejeitada indicando os valores permitidos.

**CA003-12 — Pendências** (RF13)
Dado a fixture com 2 clientes públicos sem esfera e 3 fornecedores `DESCONHECIDO`,
Quando a carga terminar,
Então são geradas 5 pendências visíveis para as administradoras.

**CA003-13 — Resumo agregado sem dados individuais** (Princípio 4)
Dado as tabelas carregadas,
Quando o resumo para a IA for gerado,
Então ele contém apenas contagens/percentuais por esfera, UF e regime, e um teste garante que nenhum CNPJ ou razão social aparece.

**CA003-14 — Troca de origem**
Dado uma implementação fictícia de "fonte de referência" via API,
Quando ela substituir a de CSV na configuração,
Então filtro, IA e pendências funcionam sem alteração de código fora do adaptador.

**CA003-15 — Fixtures substituíveis**
Dado as fixtures carregadas,
Quando os arquivos reais forem enviados por upload,
Então eles passam a valer sem nenhuma mudança de código ou configuração.

**CA003-16 — Edição sem justificativa** (RF14)
Dado uma administradora que edita o Perfil Fiscal,
Quando salvar sem justificativa,
Então a edição é recusada com mensagem em pt-BR e a versão vigente não muda.

**CA003-17 — Benefício substituído** (MAP-01)
Dado o benefício de PIS `em_duvida`,
Quando uma administradora mudar para `substituido` com evidência oficial e justificativa, sem indicar o substituto,
Então a mudança é recusada; indicando ou cadastrando o substituto, ela é aceita, auditada, e o mapa mostra o vínculo entre os dois.

## 7. Fora do escopo

- Integração com o ERP (RF12) — só a interface fica pronta.
- Cálculo de impacto dos benefícios em R$.
- Consulta automática de CNPJ na Receita para descobrir regime/esfera.

## 8. Dúvidas em aberto

- **D003-01** `mesclagem, passa por uma validação do fiscal com auxilio da IA` Um novo upload **substitui** a tabela inteira (registros ausentes somem) ou **mescla** (atualiza e insere, sem remover)?
- **D003-02** `aceitar as válidas e rejeitar as inválidas e informar o que tá pendente` Upload com algumas linhas inválidas: aceitar as válidas e rejeitar as inválidas, ou rejeitar a carga inteira?
- **D003-03** `sim` Separador e codificação dos CSVs reais (`;` e Windows-1252 são comuns em exportação de ERP; o contrato não diz).
- **D003-04** `informar posteriormente` Confirmar a lista de exclusão inicial; em especial "serviços financeiros", "bens minerais" e "bebidas/tabaco", que eu incluí além dos exemplos.
- **D003-05** `pode deixar ambos` O benefício da Zona Franca na compra deve ser um registro por tributo (4 registros, como proposto) ou um por tributo × estado de revenda?
- **D003-06** `todo tipo de incentivo privado também` Há outros benefícios a incluir na versão 0 (ex.: incentivos da Sefaz-AM sobre serviços, crédito presumido)?
- **D003-07** ✅ **Resolvida** (documento v1.0): RF10 = classificar clientes em público/privado e por ente; RF11 = perfil de crédito dos fornecedores. O Perfil Fiscal passou a RF14 (versionar a parametrização fiscal); o Mapa de Benefícios não tem ID (MAP-01).
- **D003-08** `Sim` O percentual de compras do Simples usado no resumo agregado vem da soma de `percentual_compras` do CSV? Se a coluna vier vazia, o resumo usa contagem de fornecedores?
- **D003-09** `Esclarecer melhor essa, não deu para entender direito` No resumo agregado para a IA, contagens pequenas podem identificar alguém (ex.: um único cliente municipal em RR). Proposta do plano 003: contagens abaixo de 3 aparecem como "menos de 3". Confirma o limite?
  - *Explicação (25/11/2026):* a IA nunca recebe a lista de clientes, só um resumo com números (Princípio 4),
    por exemplo "clientes municipais em RR: 1". Mesmo sem nome nem CNPJ, quem conhece a carteira deduz
    **quem** é esse único cliente, e a informação deixa de ser anônima. A proposta é trocar números muito
    pequenos por uma faixa: a IA passa a ver "clientes municipais em RR: menos de 3".
    Exemplo — carteira real: 40 municipais em SP, 2 em RR, 1 federal no AM. O que a IA recebe:
    "municipais em SP: 40; municipais em RR: menos de 3; federais no AM: menos de 3".
    Para o diagnóstico nada muda: a IA continua sabendo que **existem** clientes municipais em RR.
    **Pergunta:** 3 está bom como limite (abaixo disso vira "menos de 3")? Outras opções: 5 (mais
    proteção, menos detalhe) ou não esconder nada (aceitar o risco).
- **D003-10** `a equipe redige e o fiscal aprova antes da carga em produção.` O texto do perfil versão 0 está aprovado, mas as **palavras-chave** dos 13 temas e das exclusões e os **termos da trilha Zona Franca** não. Proposta: a equipe redige e o fiscal aprova antes da carga em produção.
- **D003-11** `[PRECISA ESCLARECER]` O trecho da evidência do Mapa precisa existir no texto extraído do item? Proposta: sim; quando o item não tem texto extraível, aceita com marca "sem extração" e destaque na tela.
- **D003-12** `aceita com aviso` Se a soma de `percentual_compras` passar de 100, a carga é aceita com aviso ou rejeitada? Proposta: aceita com aviso.
- **D003-13** `Desativado` Tema do perfil pode ser apagado ou só desativado? Proposta: só desativado.
- **D003-14** `Seguir o que foi proposto` O que o perfil `leitura` vê nas referências? Proposta: Perfil, Mapa, histórico de cargas sem linhas e resumo agregado; linhas e pendências só administradora (ligada a D010-04 e D010-09).
- **D003-15** `Confirmação` Uma nova carga com muito menos registros que a vigente (ex.: queda de mais de 50%) só gera aviso ou exige confirmação? Proposta: só aviso.
