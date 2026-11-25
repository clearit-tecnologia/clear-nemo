# Spec 002 — Normalização, classificação e diff

Status: **aprovada com as respostas de 25/11/2026 (CHECKPOINT 1)** · Requisitos: RF02, RF06, RF07 · Semana: 28/10 a 06/11

## 1. Objetivo

Transformar cada item coletado (spec 001) em um registro normalizado e classificado — tipo,
tributo, temas, vigência e prazos — e, quando surgir nova versão de uma nota técnica, gerar um
diff legível que destaque campos, regras de validação e datas alteradas.

## 2. Usuários

- **Administradoras**: revisam itens com "vigência não identificada" e consultam diffs.
- **Sistema**: filtro (004), diagnóstico (005), dashboard (008) e chatbot (007) consomem a
  classificação.

## 3. Rastreabilidade de requisitos

| ID | Descrição nesta spec |
| --- | --- |
| RF02 | Diff entre versões de nota técnica: campos, regras de validação e datas alterados. O documento também cita schema e tabela (ver D002-04). |
| RF06 | Classificação por tipo e tributo. Os temas do Perfil Fiscal são acréscimo acordado. |
| RF07 | Extração de data de vigência e prazos de adequação, com marcação para revisão humana. |

Referência: `referencia/requisitos-v1.0.md` (documento de requisitos v1.0). Escopo e prioridade seguem o acordado com o cliente (ver `validacao-requisitos.md`, seção 0). IDs com prefixo local (ex.: `FLT-01`) não existem no documento e são escopo acordado.

## 4. Histórias de usuário

- **H1** Como fiscal, quero cada item classificado por tipo, tributo e tema, para filtrar o que me interessa.
- **H2** Como fiscal, quero saber a data de vigência e os prazos de cada norma, para priorizar.
- **H3** Como fiscal, quero ser avisada quando o sistema não conseguiu identificar a vigência, para eu mesma preencher.
- **H4** Como fiscal, quero ver o que mudou de uma versão de nota técnica para a outra (campos, regras, datas), sem ler as 100 páginas de novo.

## 5. Requisitos funcionais detalhados

### 5.1 Extração de texto
- Extrair texto de HTML, XML (INLABS) e PDF.
- PDF digitalizado (sem camada de texto) passa por **OCR em português** (D002-03), na fila assíncrona
  e com limite de páginas e de tempo. O texto vindo de OCR fica marcado como tal (`metodo = pdf_ocr`).
- Se nem o OCR produzir texto legível, é **falha alertada** (`texto_nao_extraivel`), não item vazio.
- Guardar o texto extraído vinculado à versão do documento original (hash).

### 5.2 Classificação
- **Tipo** (exatamente um): `lei`, `decreto`, `resolucao`, `ato_conjunto`, `ato_tecnico`,
  `nota_tecnica`, `release`, `noticia`, `tabela`, `proposicao` ou **`outro`** (D002-01). Um item `outro`
  guarda o tipo literal encontrado (ex.: portaria, instrução normativa, parecer) e entra na **fila de
  revisão** para a administradora avaliar e, se quiser, definir o tipo.
- **Tributo** (zero ou mais): `CBS`, `IBS`, `IS` e o marcador combinável `transicao` (D002-02). Lista
  vazia significa "nenhum tributo da reforma identificado" (D002-08).
- **Temas** (zero ou mais): códigos de tema definidos no Perfil Fiscal (spec 003). Um tema
  inexistente no perfil nunca é aceito.
- Estratégia: regras determinísticas primeiro (padrões de título como "Nota Técnica 2025.002",
  "Resolução CGIBS nº", origem da fonte); LLM com saída estruturada para o restante.
- Toda saída do LLM é validada por schema JSON versionado; saída inválida → nova tentativa
  (limite configurável) → se persistir, item fica `classificacao_pendente` com alerta.
- Cada classificação registra a origem (`regra`, `llm` ou `humano`), versão do prompt/schema/modelo e,
  quando LLM, o trecho que justifica.

> **⚠️ REGRA PARA VALIDAÇÃO DO FISCAL — itens complementares sem IA (D002-13)**
>
> Itens de fonte **complementar** (manchetes de RSS/portais e proposições da Câmara e do Senado)
> **nunca vão ao LLM**. São classificados só por regra, com origem `regra`:
>
> | Campo | Como é definido |
> | --- | --- |
> | Tipo | `noticia` para manchete; `proposicao` para proposição |
> | Tributo | Por palavra-chave no título/ementa ("IBS", "CBS", "Imposto Seletivo", termos de transição); pode ficar vazio (D002-08) |
> | Temas | Pelas palavras-chave dos temas do Perfil Fiscal (spec 003) |
> | Vigência | "Não aplicável" (D002-09): manchete e proposição não são norma |
>
> **Por quê:** complementar só sinaliza (Princípio 1) e nunca fundamenta diagnóstico; poupa a fila
> de IA em CPU (Princípio 6) para os documentos oficiais.
> **Consequência:** uma manchete com palavras fora das listas pode ficar sem tributo ou tema e,
> portanto, com relevância menor no filtro (spec 004). O ato oficial correspondente, quando
> coletado, passa pela classificação completa (regra + IA).
> **Alternativa, se o fiscal preferir:** mandar manchetes também ao LLM — cerca de 30 a 60 chamadas
> a mais por dia na fila de IA; muda só configuração.

### 5.3 Vigência e prazos
- Extrair a data de início de vigência e demais prazos (ex.: "a partir de 01/01/2027", "prazo
  de adequação até ...").
- Cada data extraída vem com o trecho de origem.
- Em notas técnicas, cada data é **tipada**: `vigencia`, `homologacao` ou `producao`. A data de
  produção alimenta a relevância (spec 004, RN10) e a ação de adequação do sistema fiscal (spec 005, RN19).
- Além disso, o tipo `prazo` cobre os prazos de adequação (RF07, D002-14).
- Datas relativas de padrões fechados ("na data de sua publicação", "N dias após a publicação",
  "primeiro dia do Nº mês subsequente") são **calculadas por código** a partir da data de publicação,
  com o trecho como prova (D002-07). Os demais padrões vão para a revisão humana.
- Manchetes, proposições, tabelas e versões da Calculadora têm vigência **não aplicável** (D002-09).
- Sem data identificável → estado `vigencia_nao_identificada`, entra na fila de revisão humana.
  Itens da linha de base aparecem na fila agrupados e recolhidos (D002-10).
- Data extraída pelo LLM que **não aparece literalmente** no trecho citado é rejeitada.
- Correção humana cria nova versão da classificação (imutabilidade, spec 010). Na correção de data,
  o **trecho da norma é obrigatório** e precisa existir no texto do item (D002-15); a observação é opcional.
- Uma nova versão do Perfil Fiscal não reclassifica os itens antigos sozinha; o reprocessamento é
  sob demanda e gera nova versão (D002-11).

### 5.4 Diff de nota técnica (RF02)
- Disparado quando a spec 001 registra nova versão (hash diferente) de um documento do tipo
  `nota_tecnica`, ou quando é publicada NT com mesmo número e versão superior
  (ex.: NT 2025.002 v1.10 → v1.20). Cada versão de NT é um item; as versões são ligadas pelo número (D002-12).
- **Escopo no MVP (D002-04, stand-by):** até nova definição, vale o escopo do documento v1.0 (RF02:
  nota técnica, schema ou tabela). Documentos técnicos do CGIBS e notas técnicas da Suframa ficam fora
  (lista de fontes em configuração).
- Validação com NTs fictícias até existir uma NT real com duas versões (D002-06).
- O diff apresenta três seções:
  1. **Campos alterados** — campos de leiaute (grupo, ID, tag, descrição, tipo, tamanho,
     ocorrência) incluídos, removidos ou modificados;
  2. **Regras de validação alteradas** — códigos de rejeição/regra incluídos, removidos ou com
     texto/condição alterados;
  3. **Datas alteradas** — datas de vigência/produção/homologação alteradas.
- Além disso, um **diff textual** completo como apoio.
- Cada diferença aponta a página/trecho das duas versões.
- Itens estruturados extraídos pelo LLM são validados por schema; diferença que não puder ser
  localizada no texto é descartada.

### 5.5 Diff de tabela de CST e cClassTrib (RF02)
- Disparado quando a spec 001 registra nova versão da tabela do Portal DF-e SVRS.
- Comparação **determinística**, sem LLM, usando o código como chave: códigos incluídos, removidos
  e alterados, com o valor anterior e o novo de cada coluna alterada.
- A classificação do item da tabela (criado pela spec 001) tem tipo `tabela`, tributos [CBS, IBS] e
  tema `cclasstrib`, com origem `regra`.

## 6. Critérios de aceite

**CA002-01 — Tipo por regra** (RF06)
Dado um item com título "Nota Técnica 2025.002 — v1.30" vindo do Portal NF-e,
Quando for classificado,
Então o tipo é `nota_tecnica`, a origem é `regra` e o LLM não é chamado para o tipo.

**CA002-02 — Tributo e temas** (RF06)
Dado um ato conjunto que trata de split payment para CBS e IBS,
Quando for classificado,
Então tributos = [CBS, IBS] e temas contém `split_payment`, com trecho justificando.

**CA002-03 — Tema inexistente** (RF06)
Dado uma saída do LLM com um tema que não existe no Perfil Fiscal vigente,
Quando for validada,
Então o tema é rejeitado e o fato é registrado em log.

**CA002-04 — Schema inválido** (RF06, Princípio 2)
Dado uma saída do LLM que não respeita o schema,
Quando for validada após o limite de tentativas,
Então o item fica `classificacao_pendente`, é gerado alerta e nada é gravado como classificação válida.

**CA002-05 — Vigência encontrada** (RF07)
Dado um texto com "Esta Resolução entra em vigor em 1º de janeiro de 2027",
Quando a vigência for extraída,
Então a vigência é 01/01/2027 e o trecho citado contém a frase.

**CA002-06 — Vigência não identificada** (RF07)
Dado um texto sem nenhuma data de vigência reconhecível,
Quando for processado,
Então o item fica `vigencia_nao_identificada` e aparece na fila de revisão da administradora.

**CA002-07 — Data alucinada** (RF07, Princípio 2)
Dado uma data devolvida pelo LLM que não aparece no trecho citado,
Quando for validada,
Então é rejeitada e o item cai em `vigencia_nao_identificada`.

**CA002-08 — Correção humana** (RF07)
Dado um item com vigência não identificada,
Quando a administradora informar a data com justificativa,
Então é criada nova versão da classificação com origem `humano` e a anterior é preservada.

**CA002-09 — Diff de NT: campos** (RF02)
Dado as versões 1.20 e 1.30 de uma NT fictícia onde o campo "cClassTrib" teve tamanho alterado e um campo novo foi incluído,
Quando o diff for gerado,
Então a seção "Campos alterados" lista os dois, com página de cada versão.

**CA002-10 — Diff de NT: regras** (RF02)
Dado duas versões em que uma regra de validação mudou de condição e outra foi incluída,
Quando o diff for gerado,
Então a seção "Regras de validação alteradas" lista ambas com texto anterior e novo.

**CA002-11 — Diff de NT: datas** (RF02)
Dado duas versões em que a data de produção mudou,
Quando o diff for gerado,
Então a seção "Datas alteradas" mostra data anterior e nova.

**CA002-12 — Sem diferença estrutural** (RF02)
Dado duas versões que só diferem em formatação,
Quando o diff for gerado,
Então as três seções aparecem vazias com a indicação "sem alterações estruturais" e o diff textual fica disponível.

**CA002-13 — PDF sem texto** (Princípio 5)
Dado um PDF digitalizado sem camada de texto,
Quando a extração rodar,
Então o OCR é tentado; se ele também não produzir texto, é gerada falha `texto_nao_extraivel` com alerta.

**CA002-18 — OCR** (D002-03)
Dado um PDF digitalizado com o texto "Esta Resolução entra em vigor em 1º de janeiro de 2027" só como imagem,
Quando a extração rodar,
Então o texto é obtido por OCR (`metodo = pdf_ocr`) e a classificação segue normalmente.

**CA002-19 — Tipo fora da lista** (D002-01)
Dado um item com título "Portaria RFB nº 10/2026",
Quando for classificado,
Então o tipo é `outro`, o detalhe é `portaria` e o item aparece na fila de revisão da administradora.

**CA002-20 — Correção com trecho** (D002-15)
Dado uma correção humana de data cujo trecho não existe no texto do item,
Quando for enviada,
Então é recusada com mensagem em pt-BR e nenhuma versão nova é criada.

**CA002-14 — Fila assíncrona** (Princípio 6)
Dado 20 itens novos para classificar,
Quando o processamento iniciar,
Então eles são processados um por vez em fila, com timeout e nova tentativa, sem bloquear a coleta nem os demais trabalhos.

**CA002-15 — Datas tipadas da NT** (RF07)
Dado uma NT com "ambiente de homologação a partir de 05/01/2027" e "produção a partir de 01/02/2027",
Quando as datas forem extraídas,
Então há uma data `homologacao` 05/01/2027 e uma `producao` 01/02/2027, cada uma com o trecho de origem.

**CA002-16 — Diff de tabela cClassTrib** (RF02)
Dado duas versões da tabela em que um código foi incluído e outro teve a descrição alterada,
Quando o diff for gerado,
Então ele lista o código incluído e o alterado, com valor anterior e novo, sem chamar o LLM.

**CA002-17 — Proposição legislativa** (RF06)
Dado um item vindo da API de dados abertos da Câmara ou do Senado,
Quando for classificado,
Então o tipo é `proposicao`, a origem é `regra` e o LLM não é chamado para o tipo.

## 7. Fora do escopo

- Validação de XML de notas contra a NT (RF23–RF25, RF27, RF28).
- Cálculo de qualquer valor.
- Interpretação de impacto para a ClearIT (spec 005).
- Decisão de relevância (spec 004).

## 8. Dúvidas em aberto

- **D002-01** `[RESPONDIDO]` Tipos fora da lista (instrução normativa, portaria, parecer, perguntas e respostas, leiaute/esquema XSD, comunicado): criar `outro`, mapear para algum tipo existente, ou ampliar a lista? — *O tipo `tabela` já foi incluído para as tabelas de CST/cClassTrib (§5.5).*

  **Resposta:** criar o tipo `outro`. Itens classificados como `outro` ficam disponíveis para o fiscal avaliar e definir para qual tipo devem ser mapeados ou se a lista deve ser ampliada.

- **D002-02** `[RESPONDIDO]` "Transição" é um tributo à parte ou um marcador adicional (ex.: item de CBS **e** de transição)? A spec assume marcador combinável.

  **Resposta:** é um marcador adicional, combinável com os tributos, conforme a spec já assume.

- **D002-03** `[RESPONDIDO]` OCR para PDFs digitalizados está no MVP? (Custa CPU e adiciona dependência.)

  **Resposta:** não estava previsto no MVP, mas está autorizada a sua inclusão.

- **D002-04** `[STAND-BY]` O diff de RF02 vale só para NTs do Portal NF-e e NFS-e, ou também para documentos técnicos do CGIBS e notas técnicas da Suframa? — *Documento v1.0 (RF02): "nota técnica, schema ou tabela"; não menciona CGIBS nem Suframa.*

  **Resposta:** em stand-by. Até nova definição, o diff vale apenas para o escopo do documento v1.0.

- **D002-05** ✅ **Resolvida** (documento v1.0): RF06 = classificar a norma por tipo e tributo; RF07 = extrair data de vigência e prazos de adequação.

- **D002-06** `[RESPONDIDO]` Existe uma NT real com duas versões que o fiscal considere referência para validar o diff (ex.: NT 2025.002)? — *Ata de 27/10/2026: o painel será validado com a nota técnica prevista para novembro/2026.*

  **Resposta:** a princípio, considerar que não existe NT de referência. A validação segue o previsto na ata de 27/10/2026.

- **D002-07** `[RESPONDIDO]` Datas relativas ("na data de sua publicação", "primeiro dia do quarto mês subsequente") podem ser calculadas por código a partir da data de publicação, com o trecho como prova? Proposta do plano 002: sim, só para padrões fechados; os demais vão para revisão.

  **Resposta:** sim, seguir a proposta.

- **D002-08** `[RESPONDIDO]` Item sem tributo da reforma (ex.: matéria do DOU ou proposição sobre imposto de renda) pode ficar com lista de tributos vazia? A spec diz "um ou mais". Proposta: lista vazia permitida.

  **Resposta:** sim, lista vazia permitida. Ajustar a spec de "um ou mais" para "zero ou mais".

- **D002-09** `[RESPONDIDO]` Manchetes, proposições, tabelas e versões da Calculadora não têm vigência própria. Podem ficar com vigência "não aplicável", em vez de cair na fila de "vigência não identificada"? Proposta: sim.

  **Resposta:** sim, seguir a proposta.

- **D002-10** `[RESPONDIDO]` Itens da linha de base (D001-14) aparecem na fila de revisão? Proposta: sim, agrupados e recolhidos.

  **Resposta:** sim, seguir a proposta.

- **D002-11** `[RESPONDIDO]` Uma nova versão do Perfil Fiscal reclassifica os itens antigos? Proposta: não automaticamente (custo alto em CPU); reprocessamento sob demanda, gerando nova versão.

  **Resposta:** sim, seguir a proposta.

- **D002-12** `[RESPONDIDO]` A chave canônica de nota técnica na spec 001 inclui a versão (cada versão é um item)? Proposta: sim; a 002 liga as versões pelo número da NT.

  **Resposta:** sim, seguir a proposta.

- **D002-13** `[AGUARDA VALIDAÇÃO]` Itens complementares (manchetes e proposições) são classificados só por regra, sem IA? Proposta: sim, para poupar a fila de IA.

  **Resposta:** destacar essa regra na spec para validação antes de aprovar.

- **D002-14** `[RESPONDIDO]` Além de vigência, homologação e produção, criar o tipo de data `prazo` para os prazos de adequação do RF07? Proposta: sim.

  **Resposta:** sim, criar o tipo `prazo`.

- **D002-15** `[RESPONDIDO]` Na correção humana de data, a fonte da informação é opcional (campo de observação) ou o trecho da norma é obrigatório? Proposta: observação opcional.

  **Resposta:** o trecho da norma é obrigatório (diverge da proposta).

- **D002-16** `[RESPONDIDO]` Tamanho da VM: o plano supõe pelo menos 16 vCPU (com AVX2) e 32 GB de RAM para o banco e o modelo de IA de cerca de 8B. Com menos, cai para um modelo de cerca de 4B e o prazo de 1 h dos diagnósticos (spec 005) precisa ser revisto.

  **Resposta:** confirmado: 16 vCPU (com AVX2) e 32 GB de RAM.
