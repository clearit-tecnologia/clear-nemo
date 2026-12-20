# Runbook — Perfil Fiscal, Mapa de Benefícios e referências (feature 003)

Público: equipe ClearAI e administradoras do painel (área fiscal).
Horários exibidos no fuso de São Paulo; o banco guarda tudo em UTC.
Tudo pode ser feito pela CLI (ADR-32) ou pelo painel (seção 8). Nos exemplos, `painel ...` equivale a
`docker compose run --rm admin ...` na VM, ou a `uv run painel ...` em desenvolvimento. O serviço `admin` só
existe para esses comandos (perfil `admin` do Compose: não sobe com `docker compose up`).

## 1. Configuração

Em `env/comum.env` (modelo em `.env.exemplo`):

| Variável | Para quê | Padrão |
| --- | --- | --- |
| `PAINEL_ADMINISTRADORAS` | Quem pode editar o Perfil, mudar o Mapa e aprovar cargas (identificadores separados por vírgula). Vale até o SSO da 010 | vazio = ninguém |
| `PAINEL_AMBIENTE` | `dev`, `homologacao` ou `producao`. Obrigatória: sem ela (ou com outro valor), `semear`, `resumo` e `pendencias` recusam | — |
| `PAINEL_REFERENCIA_FONTE` | `tabelas` (CSV carregado aqui). `api_ficticia` só em dev/homologação (fora de dev, a URL precisa ser `https://`) | `tabelas` |
| `PAINEL_REFERENCIA_RESUMO_K_MINIMO` | Contagens abaixo disso aparecem como "menos de k" no resumo para a IA e na comparação da carga (D003-09). Mínimo 3 | 3 |
| `PAINEL_REFERENCIA_AVISO_QUEDA_PCT` | Queda acima disso exige `--confirmar-queda` na aprovação (D003-15) | 50 |

Quem não está na lista recebe "erro: Somente administradoras podem ...", e a tentativa fica na
auditoria (`acesso_negado`).

## 2. Semear (Perfil e Mapa versão 0)

O serviço `semear` roda sozinho depois do `migrar`, e o `trabalhador` só sobe depois dele. Ele é
idempotente: se o Perfil e o Mapa já existem, não faz nada.

- Fontes: `config/perfil_fiscal.v0.yaml` e `config/mapa_beneficios.v0.yaml`.
- **Produção recusa** o perfil com `aprovado_pelo_fiscal: false` (D003-10). Antes de subir em produção,
  o fiscal revisa as palavras-chave e as exclusões; depois disso, mude para `true` por PR.
- Sem perfil, a classificação (002) não falha: os trabalhos ficam adiados (`perfil_ausente`) e
  voltam sozinhos a cada hora.

```bash
painel perfil mostrar
painel mapa listar
```

## 3. Editar o Perfil Fiscal

```bash
painel perfil exportar > perfil.yaml           # anote o número da versão mostrada
# edite perfil.yaml
painel perfil editar perfil.yaml --numero-base <N> --ator <seu-id> --justificativa "<motivo>"
```

- Cada edição gera uma nova versão. Nada é sobrescrito, e as versões antigas continuam disponíveis em
  `painel perfil exportar --numero <n>`.
- Se outra pessoa gravou antes, o comando recusa com conflito de versão: exporte de novo e refaça.

## 4. Mapa de Benefícios

```bash
painel mapa listar                              # status atual e sugestões da IA pendentes
painel mapa status <codigo> alterado --ator <id> --justificativa "..." --item <id-do-item> --trecho "<trecho literal>"
painel mapa decidir <sugestao> aceitar|recusar --ator <id> --justificativa "..." [--item <id>] [--trecho "..."] [--substituido-por <codigo>] [--base-legal "..."]
```

- A sugestão da IA **nunca** muda o status sozinha: o status só muda depois que uma administradora
  aceita a sugestão.
- `substituido` exige `--substituido-por`. A evidência (`--item` de um item **oficial** + `--trecho`
  literal) é obrigatória para mudar o status, exceto para voltar a `em_duvida`. O trecho é conferido no
  texto extraído do item; item sem extração é aceito com a marca `sem_extracao` (D003-11).
- Ao aceitar uma sugestão, `painel mapa decidir` usa o item e o trecho da sugestão; `--item` e `--trecho`
  substituem os dela (ex.: a IA leu uma notícia e a evidência oficial é outro item). Sugestão de
  `substituido` exige `--substituido-por`; `--base-legal` atualiza a base legal junto. Aceitar sugestão de
  `em_duvida` não exige evidência.
- `painel mapa status ... --sugestao <id>` aceita a sugestão pela mudança de status; o status precisa ser
  o sugerido (para outro status, recuse a sugestão e mude o status sem `--sugestao`).

## 5. Cargas de clientes públicos e fornecedores

O contrato do CSV está na spec 003, §5.4 (UTF-8 ou Windows-1252; vírgula ou ponto e vírgula).

```bash
# na VM, copie o arquivo para ./entrada (montada somente leitura em /entrada no serviço admin):
mkdir -p entrada   # antes do primeiro uso; senão o Docker cria a pasta como root
cp clientes.csv entrada/clientes.csv
docker compose run --rm admin referencia carregar clientes_publicos /entrada/clientes.csv --ator <seu-id>

painel referencia cargas                        # histórico; a proposta aparece como aguardando_aprovacao
painel referencia decidir <carga> aprovada --ator <id> --justificativa "..."
```

- A carga é sempre uma **proposta**. O comando mostra as linhas aceitas e rejeitadas (com linha, coluna
  e motivo) e a comparação com a tabela vigente: incluídos, alterados, ausentes e a queda percentual.
- Se o arquivo tiver erro de estrutura (cabeçalho, codificação), a carga inteira é rejeitada e o original
  **não** é guardado (ficam só o SHA-256 e o tamanho). Se o erro estiver só em algumas linhas, as linhas
  válidas seguem para aprovação. Campo com caractere de controle ou invisível (ex.: U+202E) rejeita a linha.
- A CLI aceita só arquivo regular de até 5 MB e confere a administradora antes de ler o arquivo.
- Ator e justificativa não podem conter CNPJ ou CPF; a justificativa tem no máximo 1000 caracteres.
- Depois da carga, apague o arquivo de `entrada/`.
- A tabela vigente é a **mesclagem** das cargas aprovadas: um CNPJ que não aparece no arquivo continua
  vigente, a menos que a aprovação use `--remover-ausentes`.
- `--remover-ausentes` e quedas acima do limite exigem `--confirmar-queda`.
- Nenhum CNPJ ou razão social vai para log, evento ou IA.

### Gerar o CSV de clientes públicos a partir do ERP

A "LISTAGEM DE CLIENTES" do ERP (xlsx, colunas `CGCCFO`, `NOMEFANTASIA`, `NOME`, `UF`, `ESTADO`, `PAÍS`,
`OPT SIMPLES ?`, `ORGAOPUBLICO`) é convertida na VM, sem passar por nenhum outro lugar:

```bash
uv run python scripts/converter_clientes.py ~/LISTAGEM.xlsx --saida entrada/clientes.csv
```

- Entram só clientes do Brasil com `ORGAOPUBLICO` preenchido. FEDERAL vira UNIAO, ESTADUAL vira ESTADO
  (ou DF, se a UF for DF), DISTRITAL vira DF e MUNICIPAL vira MUNICIPIO. N/D ou vazio significa que não
  é órgão público.
- Valor de `ORGAOPUBLICO` não reconhecido entra com esfera vazia, que vira pendência, e aparece no
  relatório.
- CNPJ inválido, CNPJ repetido e UF inválida ficam de fora. O relatório mostra só o número da linha da
  planilha, para corrigir no ERP.
- O município sai vazio: a listagem não traz a cidade, e o campo é opcional desde 27/11/2026.
- `OPT SIMPLES ?` não é usado aqui. O regime que importa é o dos **fornecedores**, que vem em outra
  planilha.
- Depois carregue normalmente (acima) e apague `entrada/clientes.csv`. Não guarde a planilha na pasta do
  repositório.

#### Corrigir esferas em lote

Quando o ERP está errado (órgão marcado N/D, esfera trocada, empresa privada marcada como pública), a área
fiscal mantém um CSV com as colunas `cnpj` e `esfera_correta`. Os valores aceitos são UNIAO, ESTADO, DF,
MUNICIPIO ou NAO_PUBLICO, e o arquivo pode ser salvo pelo Excel. Ele é reaplicado a cada exportação:

```bash
uv run python scripts/converter_clientes.py ~/LISTAGEM.xlsx --correcoes ~/esferas_corrigidas.csv
```

- A correção tem prioridade sobre o ERP. Ela vale também para quem o ERP marcou N/D, que passa a entrar
  com a esfera informada.
- NAO_PUBLICO tira o cliente da carga.
- Valor fora da lista ou CNPJ inválido abortam a conversão (a mensagem cita só a linha).
- Guarde `esferas_corrigidas.csv` fora do repositório, com acesso só da área fiscal.

### Gerar o CSV de fornecedores a partir do ERP

A "LISTAGEM DE FORNECEDORES" do ERP (xlsx, colunas `CGCCFO`, `NOMEFANTASIA`, `NOME`, `UF`, `ESTADO`,
`PAÍS`, `OPT SIMPLES ?`):

```bash
uv run python scripts/converter_fornecedores.py ~/LISTAGEM_FORNECEDORES.xlsx --saida entrada/fornecedores.csv
```

- Só entram fornecedores do Brasil.
- A coluna `OPT SIMPLES ?` do ERP não é confiável: vários MEI estão marcados como NÃO. Decisão de
  27/11/2026:
  - razão social no formato de MEI (base do CNPJ na frente ou CPF no nome) vira **MEI**;
  - SIM vira **SIMPLES**;
  - NÃO vira **DESCONHECIDO**, que aparece como pendência para a área fiscal confirmar o regime;
  - REGULAR e SIMPLES_HIBRIDO só entram por correção da área fiscal.
- O relatório conta os "MEI marcados como NÃO optante": corrija esses casos no ERP.
- A base do CNPJ e o CPF são retirados da razão social antes de gravar (minimização, LGPD).
- `percentual_compras` sai vazio, porque o ERP não exporta esse dado. O resumo mostra "não informada".

### Corrigir regimes em lote (área fiscal)

A correção fica num arquivo da área fiscal e é reaplicada a cada nova exportação do ERP, até o ERP ser
corrigido.

1. Gere a planilha de revisão. Ela traz os DESCONHECIDO e os MEI marcados como NÃO; para S.A., sugere
   REGULAR, porque S.A. não pode optar pelo Simples (LC 123/2006, art. 3º, §4º, X):
   ```bash
   uv run python scripts/converter_fornecedores.py ~/LISTAGEM_FORNECEDORES.xlsx \
     --a-revisar entrada/fornecedores_a_revisar.csv
   ```
2. A área fiscal abre o arquivo no Excel, preenche a coluna `regime_correto` (SIMPLES, SIMPLES_HIBRIDO,
   REGULAR, MEI ou DESCONHECIDO) e salva como CSV. Linha sem preenchimento fica como está.
3. Converta de novo aplicando as correções (elas têm prioridade sobre o ERP):
   ```bash
   uv run python scripts/converter_fornecedores.py ~/LISTAGEM_FORNECEDORES.xlsx \
     --correcoes ~/regimes_corrigidos.csv --saida entrada/fornecedores.csv
   ```
4. Carregue `entrada/fornecedores.csv` e aprove (acima). Como o arquivo é completo, não use
   `--remover-ausentes`.

Detalhes:
- O arquivo de correções pode vir do Excel com `;` ou `,`, em UTF-8 ou Windows-1252, e com o CNPJ sem
  os zeros à esquerda: o conversor completa os zeros e confere o DV.
- Regime fora da lista, CNPJ inválido ou duas correções diferentes para o mesmo CNPJ abortam a
  conversão. A mensagem cita a linha, sem repetir o valor.
- Guarde `regimes_corrigidos.csv` fora do repositório, numa pasta com acesso restrito à área fiscal: é o
  registro da decisão até o ERP ser corrigido.

### Trocar as fixtures pelos arquivos reais

Em dev e homologação, as tabelas podem ter sido carregadas com `tests/fixtures/referencia/*.csv`
(fictícios). Para substituir:

1. `painel referencia carregar clientes_publicos <arquivo-real> --ator <id>`;
2. confira a comparação: os CNPJs fictícios aparecem como "ausentes";
   - a carga precisa ter **0 linhas rejeitadas**. Com `--remover-ausentes`, os CNPJs das linhas rejeitadas
     sairiam da vigente junto com os fictícios, por isso a aprovação é recusada ("a carga tem N linha(s)
     rejeitada(s)..."). Corrija o arquivo pelo relatório de erros, envie de novo e recuse a carga anterior;
3. `painel referencia decidir <carga> aprovada --remover-ausentes --confirmar-queda --ator <id> --justificativa "troca das fixtures pelo arquivo real"`;
4. repita para `fornecedores`;
5. `painel referencia resumo` para conferir os totais.

Em produção, nunca carregue fixtures.

## 6. Pendências e resumo

```bash
painel referencia pendencias    # cliente sem esfera, fornecedor sem regime (RF13): tipo e descrição
painel referencia resumo        # exatamente o texto agregado que a IA pode receber
```

- `pendencias` não mostra CNPJ na saída do terminal. Para corrigir uma pendência, ajuste o CSV de
  origem e faça uma nova carga.
- O resumo traz só contagens por esfera e por regime, e presença de esfera por UF, com supressão abaixo
  de k: contagem de 1 a k−1 aparece como "menos de k"; total ou pendência que a inclui aparece como faixa
  ("entre 19 e 20"), para que nenhuma célula suprimida saia por subtração. Percentual de compras só de regime
  com pelo menos k fornecedores. A presença de esfera numa UF só aparece com pelo menos k clientes daquela
  esfera naquela UF (mitigação provisória; a presença por UF × esfera está em discussão na D003-09).
- A comparação da proposta (incluídos, alterados, ausentes) mostra os totais exatos à administradora; o
  resumo de cada recorte segue a mesma supressão.

## 7. Auditoria e eventos

```bash
painel eventos listar --tipo referencia.carga_decidida
painel eventos listar --tipo mapa.status_alterado
painel eventos listar --tipo perfil.nova_versao
```

Perfil, Mapa, cargas e aprovações são imutáveis no banco. Corrigir algo significa criar uma nova
versão, carga ou decisão, sempre com autor e justificativa.

## 8. Pelo painel (web)

Desde 20/12/2026 as telas são as do React (ADR-100); os endereços antigos (`/perfil`, `/mapa`, `/referencias/...`)
ainda funcionam e redirecionam para estes:

| Tela | Endereço | Quem |
| --- | --- | --- |
| Perfil Fiscal e histórico de versões | `/app/perfil`, `/app/perfil/versoes/<n>` | todos |
| Editar uma seção do Perfil (temas, exclusões, trilha Zona Franca) | `/app/perfil/editar/<secao>` | administradora |
| Mapa de Benefícios e sugestões da IA | `/app/mapa`, `/app/mapa/beneficios/<codigo>` | todos (mudar: administradora) |
| Situação das tabelas, resumo agregado e histórico de cargas | `/app/referencias` | todos (sem linhas para `leitura`) |
| Enviar uma carga (proposta) | `/app/referencias/enviar` | administradora |
| Relatório e decisão da carga | `/app/referencias/cargas/<id>` | todos (decidir: administradora) |
| Pendências e registros vigentes | `/app/referencias/pendencias`, `/app/referencias/tabelas/<tabela>` | administradora |

Na web, a justificativa tem no mínimo 10 caracteres (PRESUMIDO fis-d003-justificativa-10); a observação do envio
da carga é opcional, mas, se preenchida, segue o mesmo mínimo. A CLI continua aceitando qualquer justificativa não
vazia.
