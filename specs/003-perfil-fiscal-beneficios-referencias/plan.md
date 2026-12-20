# Plano 003 — Perfil Fiscal, Mapa de Benefícios e tabelas de referência

Status: **rascunho** · Spec: 003 (CHECKPOINT 1) · Constituição: v1.1 · Base: planos 001, 002 e 010 · Data: 29/10/2026

> Este plano reusa a base técnica do plano 001, a fila, o adaptador de IA e a `GuardaPrivacidade` do plano 002 e a base web da fase A do plano 010. Ele fixa três contratos de leitura que 002, 004, 005 e 008 consomem: a **porta do Perfil Fiscal** (`LeitorPerfil`), a **porta de fonte de referência** (`FonteReferencia`) e o **resumo agregado** (`ResumoReferencia`). A §2 justifica cada mudança na base.

## 1. Resumo

- **Perfil Fiscal:** documento estruturado único, validado por um modelo pydantic (`extra="forbid"`) e guardado como `jsonb` em `referencia.perfil_versao`, que é imutável. A versão 0 sai de `config/perfil_fiscal.v0.yaml` e é carregada na instalação pelo serviço `migrar`, de forma idempotente. Cada edição (só administradora, com justificativa) cria a versão N+1 com controle otimista, auditoria de antes e depois e o evento `perfil.nova_versao`. O YAML serve para semente, revisão e exportação. A edição na tela é feita por **formulários por seção**, sem YAML cru.
- **Mapa de Benefícios:** `beneficio` (código estável) + `beneficio_versao`, ambas imutáveis, seguindo o padrão §5.4 do plano 010. O status muda só por decisão de administradora, com justificativa e evidência de item **oficial** com trecho. `substituido` exige `substituido_por`, e o substituto pode ser cadastrado na mesma transação. As sugestões da IA (005) ficam em `sugestao_beneficio`, também imutável, e só mudam o status quando aprovadas. Uma **revisão do Mapa** (número monotônico + SHA-256) dá à 005 a "versão do Mapa".
- **Tabelas de referência:** cada upload de CSV é uma **carga imutável**: o original fica em `nucleo.arquivo` e as linhas aceitas e os erros por linha ficam no banco. A tabela vigente é uma **visão** sobre a última carga aceita (substituição total, suposição da D003-01). Se a resposta for "mesclar", só a visão muda. Codificação e separador são detectados pelo cabeçalho. O CNPJ é validado também no formato alfanumérico.
- **Porta `FonteReferencia`:** resumo agregado, pendências e telas leem só por ela. A implementação padrão (`tabelas`) lê as visões vigentes. A `api_ficticia` (CA003-14) lê de um servidor HTTP falso. O ERP futuro entra como mais um adaptador.
- **Resumo agregado tipado:** só enums, inteiros e percentuais, sem nenhum campo de texto livre. Contagens pequenas são suprimidas (D003-09). Um teste procura CNPJs, razões sociais e municípios das fixtures e exige 0 ocorrências.
- **Pendências (RF13)** são **derivadas em código** a partir da porta (cliente sem esfera; fornecedor sem regime ou `DESCONHECIDO`) e se resolvem com uma nova carga.
- **Ordem:** serviços e CLI primeiro, telas por último sobre a fase A da 010. Se a fase A atrasar, as telas vão para 16 a 20/11 e a 003 é aceita pela CLI (ADR-32).

## 2. Contexto técnico

**Reusa sem mudança**

| Origem | Item | Uso na 003 |
| --- | --- | --- |
| Plano 001 | Python 3.12, uv, imagem única, Compose, PostgreSQL 16, psycopg 3 + SQL explícito, migrações numeradas | Migração `NNNN_referencia.sql` (número global atribuído no commit, como na 010) |
| Plano 001 | `nucleo.tornar_imutavel()` + papéis + teste de catálogo | Todas as tabelas da 003 marcadas "I" |
| Plano 001 | `nucleo.arquivo` + `painel.nucleo.arquivos` | Original de cada CSV (SHA-256), coberto pela verificação de integridade da 010 |
| Plano 001 | `nucleo.evento` (outbox) | `perfil.nova_versao`, `mapa.*`, `referencia.carga_recebida` / `referencia.carga_decidida` |
| Plano 001 | `nucleo.auditoria`, `nucleo.tempo`, `nucleo.logs`, `nucleo.config`, PyYAML (`safe_load`), pydantic | Auditoria, datas em São Paulo, logs sem CNPJ, semente YAML, validação |
| Plano 001 | `coleta.item` (`papel`) | Evidência do Mapa: FK para item, com `papel = 'oficial'` exigido pelo serviço |
| Plano 002 | `painel.nucleo.texto.contem_trecho` | Conferência do trecho da evidência (D003-11) |
| Plano 002 | `classificacao.extracao` (texto extraído) | Texto usado na conferência do trecho |
| Plano 010 | `exige(Permissao)`, `ContextoAcesso`, `auditoria.registrar`, `receber_upload`, CSRF, `base.html`, macro `historico_versoes`, utilitário de nova versão (§5.4), `Exportavel` | Telas da 003; permissões `EDITAR_PERFIL`, `ALTERAR_MAPA`, `UPLOAD_REFERENCIA`, `VER_REFERENCIA_INDIVIDUAL`, `VER` (a matriz já tem todas) |

**Acrescenta**

| Item | Escolha |
| --- | --- |
| Pacote | `painel/referencia/{perfil,mapa,cnpj,csv_contrato,cargas,fontes/{tabelas,api_ficticia},resumo,pendencias,web}` |
| Schema | `referencia` (perfil, mapa e tabelas). Um schema por feature, como `coleta` e `classificacao` |
| Semente | `config/perfil_fiscal.v0.yaml`, `config/mapa_beneficios.v0.yaml`; comando `painel referencia semear` |
| CLI | `painel perfil mostrar|editar|exportar`, `painel mapa listar|status|sugestoes|decidir`, `painel referencia carregar|cargas|pendencias|resumo|semear` (todas com `--ator` e `--justificativa` quando alteram dado, como no 001) |
| Fixtures | `tests/fixtures/referencia/*.csv`, geradas por `tests/apoio/gerar_cnpj.py` (determinístico, CNPJs fictícios válidos, numéricos e alfanuméricos) |

**Mudanças na base (justificadas)**

| Mudança | Por quê |
| --- | --- |
| `GuardaPrivacidade` (002) reconhece também o **CNPJ alfanumérico** (12 posições `[0-9A-Z]` + 2 DV, com ou sem máscara) | Esse formato já pode vir nos CSVs. Sem isso, a guarda deixa passar CNPJ (P4). É uma extensão compatível: mesma interface, mais um padrão |
| O serviço `migrar` do Compose passa a rodar `painel db migrar && painel referencia semear` | A versão 0 precisa existir na instalação (CA003-01, CA003-05) e a 002 não sobe sem perfil (R9 do plano 002). É idempotente |
| A 002 troca o leitor falso pelo `LeitorPerfil` real, sem mudar a interface | Já previsto na T12 do plano 002. Um teste de contrato único roda contra as duas implementações |

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial | Mudança de status do Mapa (exceto voltar para `em_duvida`) exige evidência de `coleta.item` com `papel = 'oficial'`. Item complementar é recusado com mensagem em pt-BR. O papel vem da coleta e nunca é inferido. |
| P2 IA interpreta | A 003 não chama LLM. O resumo agregado é calculado por código. A sugestão da IA (005) é só registrada e não muda status. Percentuais do resumo são agregações dos dados de entrada, não cálculo de tributo. |
| P3 Humano no circuito | Edição do perfil, mudança de status, decisão sobre sugestão e carga exigem administradora. Justificativa obrigatória no serviço **e** por CHECK no banco. A sugestão aceita vira versão com `origem = humano` e `sugestao_id`. |
| P4 Privacidade | A IA recebe só `ResumoReferencia`, tipado e sem texto livre, com supressão de contagens pequenas (D003-09). A `GuardaPrivacidade` cobre CNPJ numérico e alfanumérico. A auditoria de carga guarda hash e contagens, nunca linhas. Erros de linha não repetem o CNPJ. Logs só com contagens. Linhas e pendências só com `VER_REFERENCIA_INDIVIDUAL` (D010-04). O perfil e o Mapa não têm dado de terceiros. |
| P5 Falhar alto | Cabeçalho, codificação ou arquivo vazio → carga `rejeitada`, com motivo visível e evento. Perfil inválido → recusa em pt-BR. Sem perfil vigente, `LeitorPerfil.vigente()` levanta erro e a 002, 004 e 005 não sobem. Não existe `except: pass`. A tela de referências mostra a data da carga vigente e as pendências. |
| P6 CPU primeiro | Tudo é leve e síncrono: CSV de até 50 mil linhas, validação em memória. Nada vai para a fila `ia`. |
| P7 Rastreabilidade | Versões do perfil e do Mapa, sugestões, decisões, cargas, linhas e erros são imutáveis. O original do CSV fica em `nucleo.arquivo`. Toda alteração humana entra em `nucleo.auditoria` na mesma transação. Consumidores gravam `perfil.numero`, `mapa.revisao` e `resumo.versao`. |
| P8 Simplicidade | Sem dependência nova, sem processo novo, um schema. Tabela vigente por visão, sem cópia. ERP fica fora, mas a porta não bloqueia a fase seguinte. |
| P9 pt-BR | Mensagens de validação, telas, CLI e eventos em pt-BR. Datas `dd/mm/aaaa hh:mm` (São Paulo) na tela e UTC no banco. Percentual aceita vírgula decimal. |
| P10 Cada informação a quem age | Eventos da 003 são da categoria `conteudo` (time fiscal) e trazem só contagens e códigos. Nenhum evento leva CNPJ ou razão social. A equipe ClearAI não recebe nada da 003. |

## 4. Arquitetura

```mermaid
flowchart LR
  subgraph WEB["processo web (fase A do plano 010)"]
    TP["Telas Perfil (EDITAR_PERFIL)"]
    TM["Telas Mapa e sugestões (ALTERAR_MAPA)"]
    TR["Telas referências: upload, cargas, pendências, resumo"]
  end
  CLI["CLI painel perfil / mapa / referencia (alternativa e operação)"]
  subgraph SRV["painel.referencia (serviços)"]
    SP["perfil: validar, nova_versao, LeitorPerfil"]
    SM["mapa: mudar_status, cadastrar_substituto, registrar_sugestao, decidir"]
    SC["cargas: detectar codificação e separador, validar cabeçalho e linhas, CNPJ"]
    FR["FonteReferencia: tabelas | api_ficticia | (erp futuro)"]
    RS["resumo agregado + pendências"]
  end
  MIG["migrar: painel referencia semear (v0)"] --> DB
  YAML[["config/*.v0.yaml"]] --> MIG
  TP --> SP
  TM --> SM
  TR --> SC
  TR --> RS
  CLI --> SP
  CLI --> SM
  CLI --> SC
  SP --> DB[("PostgreSQL: schema referencia + nucleo.auditoria + nucleo.evento")]
  SM --> DB
  SC --> DB
  SC --> ARQ[["nucleo.arquivo: CSV original"]]
  FR --> DB
  RS --> FR
  SP -- "LeitorPerfil" --> F002["002 Classificação"]
  SP -- "LeitorPerfil" --> F004["004 Filtro"]
  RS -- "ResumoReferencia" --> F004
  RS -- "ResumoReferencia" --> F005["005 Diagnóstico"]
  SP -- "LeitorPerfil" --> F005
  SM -- "MapaVigente" --> F005
  F005 -- "registrar_sugestao" --> SM
  DB -- "visões beneficio_vigente, sugestao_pendente, perfil_vigente" --> F008["008 Dashboard"]
```

**Fluxo de carga**

1. `receber_upload` (010) grava o original em `nucleo.arquivo`.
2. Detecção de codificação: UTF-8 estrito (com ou sem BOM); se falhar, Windows-1252. O valor usado fica registrado na carga.
3. Detecção de separador: a primeira linha é comparada com o contrato usando `;` e depois `,`. Se não bater, a carga é `rejeitada`, com a coluna esperada e a encontrada (CA003-10).
4. Validação por linha (CNPJ, enumerados, UF, percentual, duplicidade).
5. Numa transação: `carga`, linhas aceitas, erros, auditoria `upload` e evento `referencia.carga_recebida` / `referencia.carga_decidida`, com aceitas, rejeitadas e pendências derivadas.

## 5. Modelo de dados

Schema `referencia`, migração `NNNN_referencia.sql`. Depende de `0001_nucleo`, `0002_coleta` e da migração de acesso da 010 (colunas da auditoria). Toda tabela é "I" (`nucleo.tornar_imutavel`). Todo `*_em` é `timestamptz` UTC.

### 5.1 Perfil Fiscal

| Tabela / visão | Conteúdo |
| --- | --- |
| `perfil_versao` (I) | `id`, `numero` UNIQUE (0 = semente), `versao_anterior_id` NULL, `formato_versao` smallint, `conteudo` jsonb (modelo validado), `conteudo_sha256` (JSON canônico), `origem` (`semente`/`humano`), `autor`, `justificativa` (CHECK `length(btrim(justificativa)) > 0`), `criado_em` |
| `perfil_vigente` (visão) | Maior `numero` |

Como o perfil é único (ClearIT), dispenso a tabela de "entidade estável" do padrão §5.4. Ficam a sequência de versões e a concorrência otimista por `numero_base`.

Modelo do documento (`formato_versao: 1`, resumo):

```yaml
versao_formato: 1
empresa:
  regime: lucro_real            # enum
  optante_simples: false
  simples: { emissao: nao_interessa, recebimento: interessa }
  matriz_uf: AM
  texto: |                      # texto aprovado pelo fiscal (spec §5.1), usado no prompt da 005
    ...
operacoes:                      # revenda (nfe), servicos_ti (nfse), locacao (fatura), notas_de_debito
  - { codigo: revenda_hardware_software, documento: nfe, descricao: "..." }
temas:                          # 13 códigos da spec §5.1
  - { codigo: split_payment, nome: "Split payment", ativo: true, palavras_chave: ["split payment", ...] }
exclusoes:                      # códigos usados pela 004 em exclusao:<codigo>
  - { codigo: combustiveis, nome: "Combustíveis", palavras_chave: ["combustível", ...] }
trilha_zona_franca:
  termos: ["Suframa", "Zona Franca de Manaus", "ZFM", "Amazônia Ocidental", ...]   # spec 004 §5.1
```

Regras de validação (pydantic + validadores):
- códigos `^[a-z][a-z0-9_]*$`, únicos entre temas e exclusões;
- todo tema e toda exclusão com pelo menos 1 palavra-chave;
- a mesma palavra-chave não pode estar num tema e numa exclusão;
- `trilha_zona_franca.termos` não vazio;
- campos obrigatórios presentes (CA003-04);
- **tema existente não some**: só pode passar a `ativo: false` (D003-13), para manter estáveis os códigos usados pela 002 e pela 008.

As mensagens de erro são em pt-BR, com o caminho do campo ("temas[3].palavras_chave: informe ao menos uma palavra-chave").

### 5.2 Mapa de Benefícios

| Tabela / visão | Conteúdo |
| --- | --- |
| `beneficio` (I) | `id` uuid, `codigo` UNIQUE (ex.: `zfm_compra_revenda_ao_icms`), `origem` (`semente`/`substituto`/`cadastro`), `criado_em` |
| `beneficio_versao` (I) | `id`, `beneficio_id`, `numero` (UNIQUE com o benefício), `versao_anterior_id`, `nome`, `tributo`, `operacao`, `regiao` text[] (UFs), `base_legal`, `status`, `substituido_por_id` NULL, `evidencia_item_id` NULL (FK `coleta.item`), `evidencia_trecho` NULL, `evidencia_verificada` (`sim`/`sem_extracao`, D003-11), `sugestao_id` NULL, `origem` (`semente`/`humano`), `autor`, `justificativa`, `criado_em` |
| `sugestao_beneficio` (I) | `id`, `beneficio_id`, `status_sugerido`, `trecho`, `diagnostico_id`, `item_id`, `criado_em` |
| `decisao_sugestao` (I) | `sugestao_id` UNIQUE, `decisao` (`aceita`/`recusada`), `beneficio_versao_id` NULL (quando aceita), `autor`, `justificativa`, `criado_em` |
| `beneficio_vigente` (visão) | Última versão por benefício + `substituido_por_codigo` |
| `sugestao_pendente` (visão) | Sugestões sem decisão |
| `mapa_revisao` (visão) | `revisao` = `count(*)` de `beneficio_versao` (monotônico, imutável) + `sha256` do vigente canônico |

```sql
CHECK (status IN ('mantido','alterado','extinto','substituido','em_duvida')),
CHECK ((status = 'substituido') = (substituido_por_id IS NOT NULL)),
CHECK (substituido_por_id IS DISTINCT FROM beneficio_id),
CHECK (status = 'em_duvida' OR evidencia_item_id IS NOT NULL),
CHECK (length(btrim(justificativa)) > 0)
```

Os CHECKs não alcançam três regras, que ficam no serviço e têm teste:
- toda mudança de status para algo diferente de `em_duvida` traz **evidência nova** nesta versão;
- o item da evidência tem `papel = 'oficial'`;
- não pode haver ciclo de substituição.

Se só a base legal for editada, sem mudar o status, a evidência anterior é copiada.

### 5.3 Tabelas de referência

| Tabela / visão | Conteúdo |
| --- | --- |
| `carga` (I) | `id` bigserial, `tabela` (`clientes_publicos`/`fornecedores`), `numero` (UNIQUE com a tabela), `origem` (`csv`/`erp`), `arquivo_sha256` NULL (FK `nucleo.arquivo`), `nome_arquivo`, `codificacao`, `separador`, `resultado` (`aceita`/`aceita_com_rejeicoes`/`rejeitada`), `motivo_rejeicao` NULL, `linhas_lidas`, `aceitas`, `rejeitadas`, `pendencias`, `autor`, `criado_em` |
| `cliente_publico` (I) | `carga_id`, `linha`, `cnpj` char(14) (normalizado, maiúsculas), `razao_social`, `esfera` NULL, `uf`, `municipio` NULL (opcional, migração 0013). PK (`carga_id`, `cnpj`) |
| `fornecedor` (I) | `carga_id`, `linha`, `cnpj`, `razao_social`, `regime` NULL, `percentual_compras` numeric(5,2) NULL. PK (`carga_id`, `cnpj`) |
| `carga_erro` (I) | `carga_id`, `linha`, `coluna` NULL, `codigo` (`cnpj_invalido`/`valor_fora_do_dominio`/`uf_invalida`/`percentual_invalido`/`cnpj_duplicado`/`campo_obrigatorio`/`colunas_divergentes`), `mensagem` (pt-BR, **sem repetir o CNPJ**) |

```sql
CREATE VIEW referencia.carga_vigente AS
  SELECT DISTINCT ON (tabela) * FROM referencia.carga
   WHERE resultado <> 'rejeitada' ORDER BY tabela, numero DESC;
-- D003-01 = substituir (suposição)
CREATE VIEW referencia.fornecedor_vigente AS
  SELECT f.* FROM referencia.fornecedor f
    JOIN referencia.carga_vigente c ON c.id = f.carga_id;
-- Se D003-01 = mesclar, só a visão muda:
--   SELECT DISTINCT ON (f.cnpj) f.* FROM referencia.fornecedor f JOIN referencia.carga c ON c.id = f.carga_id
--    WHERE c.resultado <> 'rejeitada' ORDER BY f.cnpj, c.numero DESC;
```

Regras de validação por linha:
- esfera e regime **vazios são aceitos** (viram NULL e pendência). Fora do domínio, a linha é rejeitada com a lista de valores permitidos (CA003-11);
- CNPJ aceito com ou sem máscara;
- percentual aceita `12,5` ou `12.5`;
- UF entre as 27;
- linha com número de colunas diferente do contrato é rejeitada;
- limite de 5 MB e 50 mil linhas;
- carga com 0 linhas válidas = `rejeitada` (P5).

## 6. Contratos com outras features

Interfaces (contrato, não código de produção):

```python
@dataclass(frozen=True)
class PerfilVigente:                       # 002, 004, 005, 008
    numero: int; sha256: str; criado_em: datetime
    temas: Mapping[str, Tema]              # só ativos; Tema(codigo, nome, palavras_chave)
    exclusoes: Mapping[str, Exclusao]      # Exclusao(codigo, nome, palavras_chave)
    termos_zona_franca: tuple[str, ...]
    texto_para_ia: str                     # empresa.texto + operações; sem dado de terceiros
class LeitorPerfil(Protocol):
    def vigente(self, cur) -> PerfilVigente          # sem versão -> PerfilAusente (falha alta)
    def versao(self, cur, numero: int) -> PerfilVigente

class FonteReferencia(Protocol):
    nome: ClassVar[str]                    # "tabelas" | "api_ficticia" | futuro "erp"
    def clientes_publicos(self, cur) -> Iterator[ClientePublico]
    def fornecedores(self, cur) -> Iterator[Fornecedor]
    def situacao(self, cur) -> SituacaoFonte          # origem, atualizado_em, identificador da versão

class ResumoReferencia(BaseModel, extra="forbid", frozen=True):   # só enums, inteiros e percentuais
    versao: str                                       # sha256 do JSON canônico
    atualizado_em: date | None
    clientes_por_esfera: dict[Esfera, Contagem]       # Contagem = int | "menos_de_<k>"
    esferas_por_uf: dict[UF, frozenset[Esfera]]       # presença, sem contagem (exemplo da spec)
    fornecedores_por_regime: dict[Regime, Contagem]
    compras_por_regime_pct: dict[Regime, Decimal] | None   # D003-08
    pendencias: dict[TipoPendencia, int]
    def como_texto(self) -> str                       # pt-BR determinístico, para prompts
def resumo_agregado(cur, fonte: FonteReferencia, k_minimo: int) -> ResumoReferencia
def pendencias(cur, fonte: FonteReferencia) -> list[Pendencia]   # RF13, derivadas da porta

def mapa_vigente(cur) -> MapaVigente   # revisao, sha256, beneficios[codigo, nome, tributo, regiao, status, base_legal]
def registrar_sugestao(cur, *, beneficio_codigo: str, status_sugerido: Status, trecho: str,
                       diagnostico_id: UUID, item_id: UUID) -> UUID   # código desconhecido -> BeneficioInexistente
```

| Feature | Recebe da 003 |
| --- | --- |
| **002** | `LeitorPerfil.vigente()`: temas e palavras-chave (regras e enum do schema da IA) e `numero` → `classificacao.perfil_versao`. Teste de contrato compartilhado com o leitor falso da T12 do plano 002. Sem reclassificação automática (D002-11) |
| **004** | `LeitorPerfil` (temas, `exclusoes` com código para `exclusao:<codigo>`, `termos_zona_franca`), `ResumoReferencia.como_texto()` na camada 2. Grava `perfil.numero` e `resumo.versao` na avaliação |
| **005** | `texto_para_ia`, `mapa_vigente()` (códigos como enum de `beneficios_afetados.beneficio_id`), `ResumoReferencia`, `registrar_sugestao()` na transação do diagnóstico (CA005-14). Grava `perfil.numero`, `mapa.revisao` e `resumo.versao` |
| **008** | Visões `referencia.beneficio_vigente`, `referencia.sugestao_pendente` e `referencia.perfil_vigente` (temas para os cartões, D008-04). `Exportavel` do Mapa |
| **010** | CA010-04 fechado com a lista de exclusão (T14 da 010). `Exportavel` de cargas (`VER`) e de clientes, fornecedores e pendências (`VER_REFERENCIA_INDIVIDUAL`), usados na fase B |

Eventos (`versao_esquema = 1`, categoria `conteudo`, sem CNPJ nem razão social):

| Evento | Payload | Consumidor |
| --- | --- | --- |
| `perfil.nova_versao` | `numero`, `numero_anterior`, `sha256`, `secoes_alteradas` | 008 (cache), 002 (só se a D002-11 mudar) |
| `mapa.status_alterado` | `beneficio_codigo`, `status_anterior`, `status_novo`, `substituido_por_codigo`, `revisao`, `sugestao_id` | 008, 009 (a critério da spec 009) |
| `mapa.sugestao_registrada` / `mapa.sugestao_decidida` | `sugestao_id`, `beneficio_codigo`, `status_sugerido`, `decisao` | 008 |
| `referencia.carga_recebida` | `tabela`, `carga_id`, `resultado`, `aceitas`, `rejeitadas`, `pendencias` | 008, 009 (aviso ao fiscal, se a spec 009 pedir) |
| `referencia.carga_decidida` | `tabela`, `carga_id`, `decisao`, `remover_ausentes`, `aceitas`, `rejeitadas`, `pendencias`, `vigentes_antes`, `vigentes_depois` | 008, 009 (aviso ao fiscal, se a spec 009 pedir) |

Rotas (todas com `exige`, formulários com CSRF e `numero_base`):

| Rota | Permissão |
| --- | --- |
| `GET /perfil`, `GET /perfil/versoes/{n}` (com diff antes/depois) | `VER` |
| `GET /perfil/editar/{secao}`, `POST /perfil/{secao}` (seções: empresa, operações, temas, exclusões, trilha ZF; listas em textarea "um termo por linha") | `EDITAR_PERFIL` |
| `GET /mapa`, `GET /mapa/{codigo}` (histórico) | `VER` |
| `POST /mapa/{codigo}/status` (evidência: busca de item oficial por título + trecho; substituto existente ou novo) | `ALTERAR_MAPA` |
| `POST /mapa/sugestoes/{id}/decisao` | `ALTERAR_MAPA` |
| `GET /referencias` (cargas, resumo agregado, data da carga vigente) | `VER` (D003-14) |
| `POST /referencias/{tabela}/cargas`, `GET /referencias/cargas/{id}` (relatório com erros por linha) | `UPLOAD_REFERENCIA` |
| `GET /referencias/{tabela}`, `GET /referencias/pendencias` | `VER_REFERENCIA_INDIVIDUAL` |

## 7. Configuração

| Variável (`PAINEL_`) | Uso | Ausente |
| --- | --- | --- |
| `REFERENCIA_FONTE` | `tabelas` (padrão) / `api_ficticia` | `tabelas`. `api_ficticia` com `PAINEL_AMBIENTE=producao` → não sobe |
| `REFERENCIA_API_URL` | Só para `api_ficticia` (servidor falso de teste) | obrigatória se `api_ficticia` |
| `REFERENCIA_UPLOAD_MAX_MB` / `REFERENCIA_MAX_LINHAS` | 5 / 50 000 | padrão |
| `REFERENCIA_RESUMO_K_MINIMO` | Supressão de contagens pequenas (D003-09) | 3 |
| `REFERENCIA_AVISO_QUEDA_PCT` | Aviso na tela quando a nova carga tem X% menos registros que a vigente (D003-15) | 50 |

Arquivos versionados:
- `config/perfil_fiscal.v0.yaml`: texto aprovado, 13 temas, exclusões da §5.1, termos da trilha ZF.
- `config/mapa_beneficios.v0.yaml`: 4 benefícios `em_duvida`, base legal "a preencher pelo fiscal", `regiao: [AM, AC, RO, RR]`.

`painel referencia semear` valida os dois arquivos e grava a versão 0 só se não houver nenhuma versão (idempotente), com auditoria `tipo_ator = sistema`. Se o arquivo da semente mudar depois de aplicado, o comando **recusa** (como `nucleo.migracao`): mudança depois da instalação é nova versão, nunca semente.

Fixtures (só `tests/`):
- `clientes_publicos.validos.csv`: 20 linhas, todas as esferas;
- `clientes_publicos.pendencias.csv`: 2 sem esfera;
- `fornecedores.csv`: todos os regimes, 3 `DESCONHECIDO`, percentuais;
- `*.cp1252_ponto_virgula.csv`;
- `*.cabecalho_errado.csv`;
- `*.dv_errado.csv`;
- `*.lucro_presumido.csv`.

CNPJs fictícios com DV válido, numéricos e alfanuméricos, e razões sociais claramente fictícias ("Município Fictício de Teste").

## 8. Decisões técnicas (ADRs curtos)

A numeração continua a do plano 002. O plano 010 recomeçou em ADR-01; seus ADRs são citados como "ADR-n do plano 010".

**ADR-24 Perfil como documento único validado, guardado em `jsonb`; edição por seção.**
- Contexto: RF14, CA003-01/03/04/16. As administradoras não são técnicas. A 002 e a 004 precisam de códigos estáveis.
- Decisão: modelo pydantic como fonte da verdade do formato. `jsonb` + SHA-256 por versão. YAML só para semente, exportação e revisão em PR. Na tela, um formulário por seção, sem JS obrigatório. Cada envio cria uma versão inteira nova.
- Alternativas: textarea com YAML cru (erro de indentação frequente e mensagens pouco amigáveis); tabelas relacionais por tema e palavra-chave (mais migrações e versionamento por linha, sem ganho no volume atual).
- Consequência: o diff de antes e depois sai do JSON canônico. Mudança de formato = `formato_versao` novo + conversor testado.

**ADR-25 Carga = instantâneo imutável; vigente por visão.**
- Contexto: P7 (nada se atualiza), D003-01 em aberto, CA003-15 (fixtures substituíveis).
- Decisão: cada carga guarda todas as suas linhas aceitas. `*_vigente` = linhas da última carga não rejeitada (substituição).
- Alternativas: tabela mutável com UPSERT + histórico por gatilho (inverte a P7 e não atende o padrão §5.4 da 010); mesclagem (fixtures fictícias continuariam vigentes, o que contraria o CA003-15).
- Consequência: se a resposta da D003-01 for "mesclar", só a visão muda (§5.3). O volume (milhares de linhas por carga) não preocupa.

**ADR-26 Validação por linha com aceitação parcial; cabeçalho, codificação e vazio rejeitam tudo; detecção sem configuração.**
- Contexto: CA003-09/10/11, D003-02, D003-03 e CA003-15 ("sem mudança de configuração").
- Decisão: linha inválida é rejeitada e registrada, e as válidas entram (`aceita_com_rejeicoes`). Cabeçalho divergente, codificação ilegível ou 0 linhas válidas → `rejeitada`. Codificação: UTF-8 estrito e depois Windows-1252. Separador: o que reproduz o cabeçalho do contrato (`;` ou `,`). Aviso (não bloqueio) quando a vigente encolhe mais que `REFERENCIA_AVISO_QUEDA_PCT`.
- Alternativas: `charset-normalizer` (dependência para um problema de duas codificações); `csv.Sniffer` (heurística frágil); configurar separador e codificação por variável (quebra o CA003-15).
- Consequência: se a D003-02 pedir "rejeitar tudo", basta trocar o resultado para `rejeitada` quando houver erro. O relatório não muda.

**ADR-27 CNPJ numérico e alfanumérico.**
- Contexto: o CNPJ alfanumérico vale desde julho de 2026 e pode aparecer em exportações de ERP.
- Decisão: módulo `painel.referencia.cnpj`: normaliza (sem máscara, maiúsculas), valida `^[0-9A-Z]{12}[0-9]{2}$` e calcula o DV pelo módulo 11 com valor do caractere = código ASCII − 48 (para dígitos, é o cálculo tradicional). A `GuardaPrivacidade` usa o mesmo módulo.
- Alternativas: validar só o numérico (recusaria CNPJ legítimo; a guarda deixaria passar o alfanumérico); biblioteca externa (dependência para cerca de 30 linhas).
- Consequência: a tabela de casos de teste inclui exemplos oficiais da Receita, numéricos e alfanuméricos.

**ADR-28 Porta `FonteReferencia` na leitura; o ERP futuro entra como adaptador.**
- Contexto: CA003-14; ERP em stand-by até meados de 2027.
- Decisão: resumo, pendências e telas de listagem dependem só da porta. A implementação `tabelas` lê as visões vigentes. A `api_ficticia` lê um servidor HTTP falso (stdlib). Recomendação para o ERP: o adaptador `erp` grava cargas com `origem = 'erp'`, agendadas pelo `coletor`, e a leitura continua por `tabelas`, com auditoria, pendências e histórico uniformes e sem depender da API estar no ar.
- Alternativas: porta só na ingestão (o CA003-14 pede troca "na configuração" do lado de quem lê); consumidores lendo as tabelas direto (acopla 004 e 005 ao CSV).
- Consequência: as pendências são calculadas em código sobre a porta, não por visão SQL.

**ADR-29 Resumo agregado tipado, com supressão de contagens pequenas.**
- Contexto: P4, CA003-13, CA004-11, CA005-11.
- Decisão: `ResumoReferencia` sem nenhum campo `str` livre: chaves são enums (esfera, UF, regime) e valores são inteiros ou percentuais. Contagem abaixo de `k` vira "menos de k". `como_texto()` é determinístico. O resumo é calculado sob demanda e versionado pelo SHA-256 do JSON canônico.
- Alternativas: texto livre montado com dados (risco de vazar município ou razão social); bloquear razão social na `GuardaPrivacidade` (o prompt contém texto de norma, que pode citar um órgão cliente, e a guarda recusaria diagnósticos legítimos).
- Consequência: a garantia é estrutural (tipo) + teste (busca das fixtures no texto) + guarda de CNPJ.

**ADR-30 Mapa versionado por benefício; sugestões e decisões imutáveis; revisão global.**
- Contexto: MAP-01, CA003-05/06/07/17, CA005-14; a 005 grava a "versão do Mapa".
- Decisão: padrão §5.4 da 010 (`beneficio` + `beneficio_versao`). Substituto criado na mesma transação. Sugestão pendente = sem linha em `decisao_sugestao`. Aceitar uma sugestão abre o mesmo formulário de mudança de status, já preenchido, e ainda exige evidência oficial e justificativa. O trecho da evidência é conferido no texto extraído do item (D003-11). `mapa_revisao` = contagem de versões + hash do vigente.
- Alternativas: status mutável com histórico (viola a P7); sugestão como versão "pendente" na mesma tabela (mistura o que vale com o que foi sugerido).
- Consequência: a 008 lê duas visões; a 005 recebe um número monotônico simples.

**ADR-31 Versão 0 por semente idempotente no `migrar`, não por migração SQL.**
- Decisão: `painel referencia semear` lê e valida os YAML com o mesmo modelo da edição e só grava se não houver versão.
- Alternativa: `INSERT` numa migração (duplica o conteúdo fora do YAML e não passa pela validação pydantic).
- Consequência: o CA003-01 testa o comando. A 002 e a 004 falham alto se o perfil não existir.

**ADR-32 Serviços e CLI primeiro, telas por último.**
- Contexto: fase A da 010 até 05/11, semana com 5 dias úteis (02/11, Finados).
- Decisão: toda regra (validação, permissão de negócio, auditoria, eventos) fica nos serviços, chamados igualmente pela CLI e pelas rotas. As telas (T11 a T13) são finas.
- Alternativa: telas desde o início, presas à fase A.
- Consequência: se a fase A atrasar, a 003 entrega pela CLI (como a 001 e a 002) e as telas vão para 16 a 20/11. O CA003-02 é aceito na web só quando as telas entrarem.

## 9. Dependências

**Nenhuma dependência nova.**

| Necessidade | Atendida por | Alternativa descartada |
| --- | --- | --- |
| CSV | `csv` (stdlib) | pandas (peso e tipos implícitos) |
| Detecção de codificação | decodificação estrita UTF-8 → cp1252 (stdlib) | charset-normalizer (ADR-26) |
| Validação do perfil e do resumo | pydantic (plano 001) | jsonschema (segunda forma de validar) |
| YAML | PyYAML `safe_load` (plano 001) | — |
| Upload e formulários | python-multipart + `receber_upload` (plano 010) | — |
| API fictícia de teste | `http.server` (stdlib), como nos planos 001 e 010 | respx ou similares |

## 10. Estratégia de testes

Base dos planos 001, 002 e 010:
- banco clonado de template;
- provedor OIDC falso;
- fixtures sintéticas;
- nenhum acesso externo.

Acréscimos:
- gerador determinístico de CNPJ;
- servidor falso da `api_ficticia`;
- teste de contrato `LeitorPerfil` rodando contra a implementação real e o leitor falso da 002.

| CA | Tipo | Como testar |
| --- | --- | --- |
| 01 | integração | Banco vazio → `painel referencia semear`. `perfil_vigente.numero = 0`, conteúdo passa no modelo, 13 temas, exclusões da §5.1, termos ZF. 2ª execução não cria nada. YAML alterado depois de aplicado → recusa. Auditoria `sistema`. |
| 02 | integração | Sessão `leitura` (OIDC falso): `POST /perfil/exclusoes` com CSRF → 403, nenhuma versão nova, auditoria `acesso_negado`. Serviço chamado com contexto `leitura` → recusado (defesa em profundidade). **Fallback CLI:** só a parte de serviço até as telas. |
| 03 | integração | Administradora inclui `seguros` com justificativa → versão N+1, `versao_anterior_id`, auditoria com `antes`/`depois` iguais às versões e justificativa, evento `perfil.nova_versao`. `LeitorPerfil.vigente()` devolve N+1 (é o que a 004 usa). `numero_base` antigo → "Outra pessoa salvou uma versão mais nova". |
| 04 | unidade + integração | Unidade: tabela de documentos inválidos (sem `empresa.regime`, tema sem palavra-chave, código repetido, palavra-chave em tema e exclusão, tema removido em vez de desativado) → mensagens em pt-BR com o caminho do campo. Integração: vigente inalterada, nenhuma auditoria. |
| 05 | integração | Depois da semente: `beneficio_vigente` com ICMS, IPI, PIS e Cofins, `regiao = {AM,AC,RO,RR}`, `em_duvida`, base legal "a preencher pelo fiscal"; `mapa_revisao.revisao = 4`. |
| 06 | integração | `em_duvida` → `alterado` sem evidência → recusa. Com item **complementar** → recusa. Com item oficial, trecho literal do texto extraído e justificativa → versão 2, auditoria, `mapa.status_alterado`. Trecho que não está no texto → recusa (D003-11). Volta para `em_duvida` só com justificativa → aceita. |
| 07 | integração | `registrar_sugestao(IPI, extinto, …)` na transação de um diagnóstico de teste → status continua `em_duvida`, sugestão em `sugestao_pendente`, evento. Código inexistente → `BeneficioInexistente`. Recusar com justificativa → sai das pendentes e o status não muda. |
| 08 | integração | Upload de `clientes_publicos.validos.csv` → carga `aceita`, 20 linhas, `arquivo_sha256` = hash do arquivo, autor e data. Auditoria `upload` com `depois={tabela, sha256, aceitas, rejeitadas}` e **sem** CNPJ (busca no JSON). |
| 09 | unidade + integração | Unidade: tabela de CNPJs (DV certo e errado, máscara, alfanumérico, todos iguais). Integração: arquivo com uma linha de DV errado → `aceita_com_rejeicoes`, `carga_erro` com número da linha, coluna `cnpj`, código `cnpj_invalido`, mensagem sem o CNPJ, relatório exibe o erro. |
| 10 | integração | Cabeçalho com `esfera_admin` → `rejeitada`, 0 linhas, mensagem "coluna 3: esperado `esfera`, ..." (o texto encontrado só é repetido se for nome de coluna do contrato; auditoria de 26/11). Vigente inalterada. |
| 11 | integração | Fornecedor `LUCRO_PRESUMIDO` → linha rejeitada com "valores permitidos: SIMPLES, SIMPLES_HIBRIDO, REGULAR, MEI, DESCONHECIDO". Percentual 120 → `percentual_invalido`. CNPJ duplicado → 2ª ocorrência rejeitada. |
| 12 | integração | Fixtures de pendências → `pendencias()` devolve 5 (2 `cliente_sem_esfera`, 3 `fornecedor_regime_desconhecido`), `carga.pendencias` coerente, tela visível só com `VER_REFERENCIA_INDIVIDUAL`. Nova carga corrigida → 0 pendências. |
| 13 | integração | Tabelas carregadas → `resumo_agregado()`. Busca no `como_texto()` e no JSON por todo CNPJ (com e sem máscara), razão social e município das fixtures → 0 ocorrências. Contagem abaixo de k → "menos de 3". `GuardaPrivacidade` aceita o texto. Teste de tipo: o modelo não tem campo `str` livre. |
| 14 | integração | `PAINEL_REFERENCIA_FONTE=api_ficticia` com servidor falso servindo o mesmo conteúdo das fixtures → `resumo_agregado()` e `pendencias()` iguais aos da implementação `tabelas`. Teste de importação: resumo, pendências e telas não importam `fontes.tabelas` nem `cargas`. Produção com `api_ficticia` → não sobe. |
| 15 | integração | Fixtures carregadas e depois upload de "arquivo real" sintético (outros CNPJs, `;` e cp1252) sem mudar ambiente nem configuração → vigente só com os novos CNPJs; fixtures ausentes da vigente e preservadas no histórico. |
| 16 | integração | Edição sem justificativa (vazia ou só espaços) → recusa em pt-BR, vigente inalterada. INSERT direto sem justificativa → CHECK recusa. |
| 17 | integração | PIS → `substituido` com evidência e sem substituto → recusa. Com substituto **novo** (mesma transação) → benefício novo `em_duvida` com base legal própria, PIS versão 2 com `substituido_por_id`, auditoria das duas entidades, vínculo visível na visão. Com substituto existente → aceito. Autossubstituição e ciclo → recusa. |

Testes de base (sem CA):
- imutabilidade de todas as tabelas `referencia.*`, também como dono;
- logs da carga sem nenhum CNPJ das fixtures (como o CA001-14);
- teste de cobertura de rotas da 010 inclui as rotas da 003;
- detecção de codificação e separador (UTF-8 com BOM, UTF-8, cp1252 com acento, `;` e `,`);
- arquivo vazio → `rejeitada`.

## 11. Ordem de implementação

> **20/12/2026: Perfil, Mapa, Referências e Auditoria migrados para React; Jinja2 removido do servidor** (ADR-100 do plano 008). T11 a T13 entregues como telas React (`/app/perfil`, `/app/mapa`,
> `/app/referencias`) sobre a API `/api/perfil`, `/api/mapa` e `/api/referencias`; as rotas do servidor só
> redirecionam. PRESUMIDO(fis-d003-justificativa-10): justificativa com mínimo de 10 caracteres na API (CLI
> inalterada).

Um commit por tarefa, em pt-BR, com teste junto (ID `003-Tnn`). Nada começa antes da aprovação da spec 003 e deste plano. Dias úteis: 30/10, 03, 04, 05 e 06/11 (02/11 é feriado).

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| T00 | `NNNN_referencia.sql`: tabelas e visões da §5 + `tornar_imutavel` + teste de catálogo | base | 001 T02, T05; migração de acesso da 010 (T00) |
| T01 | Modelo do perfil (pydantic, regras da §5.1) + `config/perfil_fiscal.v0.yaml` + `painel referencia semear` (perfil) + serviço `migrar` no Compose | 01, 04 (unidade) | Conteúdo: **D003-04**, **D003-10** (o código não espera; a semente de produção espera) |
| T02 | Serviço `perfil.nova_versao` (justificativa, `numero_base`, auditoria, evento) + `LeitorPerfil` real + CLI `perfil mostrar|editar|exportar` + teste de contrato com o leitor falso da 002 | 03, 04, 16 | 010 T05 (`registrar`); sem ela, auditoria do 001 com `--ator` |
| T03 | `painel.referencia.cnpj` (numérico e alfanumérico) + extensão da `GuardaPrivacidade` + gerador de CNPJ para fixtures | 09 (unidade) | 002 T05 |
| T04 | Fixtures fictícias (§7) | 08, 12, 15 | — |
| T05 | Leitor do contrato CSV: codificação, separador, cabeçalho exato, validação por linha, erros | 09, 10, 11 (unidade) | D003-02, D003-03 (suposições) |
| T06 | Serviço de carga (arquivo, carga, linhas, erros, auditoria `upload`, evento, aviso de queda) + CLI `referencia carregar|cargas` | 08, 09, 10, 11, 15 | D003-01 (suposição); 010 T05 (`receber_upload`), ou leitura direta do arquivo pela CLI |
| T07 | Porta `FonteReferencia` + `tabelas` + `api_ficticia` (servidor falso) + configuração + pendências em código + CLI `referencia pendencias` | 12, 14 | — |
| T08 | `ResumoReferencia` + `como_texto()` + supressão + teste de privacidade + CLI `referencia resumo` | 13 | D003-08, D003-09 (suposições) |
| T09 | Mapa: semente `mapa_beneficios.v0.yaml`, serviço de status (evidência oficial, trecho, substituto, volta a `em_duvida`), `mapa_revisao`, eventos, CLI `mapa listar|status` | 05, 06, 17 | D003-05, D003-06 (só a semente); D003-11; 002 T08 (extração) para a conferência do trecho |
| T10 | Sugestões: `registrar_sugestao` (interface da 005), `decidir`, visão de pendentes, CLI `mapa sugestoes|decidir` | 07 | — |
| T11 | Telas do Perfil (visão, edição por seção, histórico com diff) | 02, 03, 04, 16 (web) | **010 T01 a T06** |
| T12 | Telas do Mapa (lista, histórico, mudança de status com busca de evidência, substituto, sugestões) | 05, 06, 07, 17 (web) | 010 T01 a T06 |
| T13 | Telas de referências (upload, histórico, relatório da carga, vigentes, pendências, resumo, data da carga vigente) + registro dos `Exportavel` | 08 a 12 (web) | 010 T01 a T06; D003-14 |
| T14 | Fechamento: 002 passa a usar o `LeitorPerfil` real; runbook curto (semear, trocar fixtures pelos arquivos reais, ler pendências) | integração com 002 | 002 T12 |

Calendário proposto:
- **30/10:** T00, T01 e T03 em paralelo.
- **03/11:** T02, T04, T05 e T06.
- **04/11:** T07, T08 e T09. **Ponto de decisão no fim do dia:** se as T04 a T06 da 010 não estiverem prontas, as T11 a T13 vão para 16 a 20/11 (ADR-32).
- **05/11:** T10 e T11.
- **06/11:** T12, T13 e T14.

## 12. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| Fase A da 010 atrasa ou termina só em 05/11 | Telas da 003 sem tempo | ADR-32: serviços e CLI primeiro; decisão em 04/11; telas em 16 a 20/11 sem retrabalho |
| Semana curta (Finados, 02/11) com 001, 002 e 010 em paralelo | Atraso geral | T00 a T10 pequenas e sem dependência de IA; T09 pode usar evidência sem conferência de trecho até a 002 T08 (marca `sem_extracao`) |
| Carga substitutiva com muitas linhas rejeitadas apaga registros da vigente | Resumo e pendências distorcidos | Relatório de carga, aviso de queda (D003-15), histórico preservado; nova carga corrige |
| CSV real do ERP com colunas extras, nomes diferentes ou CNPJ como número (zeros à esquerda perdidos) | Carga rejeitada | Mensagem mostra a coluna esperada; CNPJ curto → erro `cnpj_invalido` explícito (sem completar zeros sozinho); mapeamento de colunas fica para quando houver arquivo real (D003-03) |
| Reidentificação pelo resumo (ex.: um único cliente municipal em RR) | Exposição indireta à IA | Contagens com k mínimo (D003-09); presença por UF × esfera segue o exemplo da spec e fica na D003-09 |
| Palavras-chave ruins na versão 0 | Classificação (002) e filtro (004) piores | Aprovação do fiscal (D003-10); conjunto de teste da 004 mede o efeito; edição é só nova versão |
| Tema desativado ou exclusão nova muda a 002 e a 004 sem reprocessar o passado | Itens antigos classificados com perfil anterior | `perfil_versao` gravado em cada classificação e avaliação; reprocessamento sob demanda (D002-11) |
| CNPJ alfanumérico não reconhecido em algum ponto | Dado válido recusado, ou CNPJ vazando para a IA | Módulo único de CNPJ usado pela carga e pela `GuardaPrivacidade`; casos de teste oficiais |
| Duas administradoras editando ao mesmo tempo | Perda de edição | Concorrência otimista por `numero_base` |
| Evidência com trecho não verificável (PDF só com imagem) | Mudança de status travada | Aceita com `evidencia_verificada = sem_extracao` e destaque na tela (D003-11) |

## 13. Suposições e dúvidas

| ID | Situação | Suposição do plano | Se a resposta for outra |
| --- | --- | --- | --- |
| D003-01 | aberta | **Substitui** a tabela inteira (vigente = última carga não rejeitada); o histórico preserva tudo. Necessária para o CA003-15 | Mesclar: só a visão `*_vigente` muda (§5.3); exige forma de remover registro (coluna `situacao = removido` no CSV ou carga de remoção), senão o CA003-15 não se cumpre |
| D003-02 | aberta | Aceita as válidas e rejeita as inválidas (`aceita_com_rejeicoes`); cabeçalho, codificação ou 0 válidas rejeitam tudo | Rejeitar a carga inteira se houver erro: muda uma regra no serviço; relatório igual |
| D003-03 | aberta | Detecção sem configuração: UTF-8 (com ou sem BOM) ou Windows-1252; `;` ou `,` pelo cabeçalho; vírgula decimal aceita | Outro formato (ex.: largura fixa, XLSX): novo leitor atrás do mesmo contrato de linha; XLSX traria o openpyxl (já condicional no 001) |
| D003-04 | aberta | Lista de exclusão da spec §5.1 na versão 0, inclusive "serviços financeiros", "bens minerais" e "bebidas/tabaco" | Só o YAML da semente muda (antes da instalação) ou nova versão (depois) |
| D003-05 | aberta | 4 registros (um por tributo) com `regiao = [AM, AC, RO, RR]` | 16 registros (tributo × UF): só a semente muda; o modelo já comporta |
| D003-06 | aberta | Versão 0 só com os 4; a administradora pode cadastrar benefício novo com justificativa (`origem = cadastro`, `em_duvida`), pelo mesmo serviço do substituto | Outros benefícios na versão 0: só a semente; se o cadastro avulso for proibido, a rota sai e fica só o fluxo de substituto |
| D003-07 | resolvida | — | — |
| D003-08 | aberta | `compras_por_regime_pct` = soma de `percentual_compras` por regime, só se ≥ 80% dos fornecedores tiverem o campo; senão `None`, e o resumo usa só a contagem por regime | Outra regra: só a função do resumo muda; `resumo.versao` registra qual valia |
| **D003-09** | **nova** (registrada na spec) | Contagens abaixo de 3 aparecem como "menos de 3"; presença por UF × esfera é mantida (exemplo da spec) | k diferente: configuração; se a presença por UF também for sensível, o campo `esferas_por_uf` sai do resumo |
| **D003-10** | **nova** (registrada na spec) | O texto da versão 0 está aprovado, mas as **palavras-chave** dos 13 temas e os **termos da trilha ZF** (que a spec 004 diz estarem no perfil) não estão. A equipe redige e o fiscal aprova antes da semente de produção | Se o fiscal preferir começar só com os nomes dos temas: a semente vai assim e a qualidade da 002 e da 004 cai até a v1 |
| **D003-11** | **nova** (registrada na spec) | O trecho da evidência tem de existir no texto extraído do item (`contem_trecho`); item sem extração bem-sucedida → aceito com `sem_extracao` e destaque | Sem conferência: a regra sai do serviço; conferência obrigatória sempre: item sem texto não serve de evidência |
| **D003-12** | **nova** (registrada na spec) | Soma de `percentual_compras` > 100 (tolerância 0,5) → carga aceita com aviso no relatório | Rejeitar a carga: uma regra a mais no validador |
| **D003-13** | **nova** (registrada na spec) | Tema não é apagado, só desativado (`ativo: false`), para manter estáveis os códigos da 002 e da 008 | Remoção livre: 002 e 008 precisam tratar códigos órfãos em classificações antigas |
| **D003-14** | **nova** (registrada na spec) | `leitura` vê o Perfil, o Mapa, o histórico de cargas (sem linhas) e o resumo agregado; linhas e pendências só administradora (D010-04) | Uma linha na matriz da 010 |
| **D003-15** | **nova** (registrada na spec) | Queda de mais de 50% nos registros vigentes gera só aviso na tela e no relatório | Exigir confirmação explícita com justificativa: uma etapa de prévia antes de gravar a carga |
| D010-04 | aberta (010) | `leitura` não vê tabelas individualizadas | Uma linha na matriz |
| D002-11 | aberta (002) | Nova versão do perfil não reclassifica itens antigos | Evento `perfil.nova_versao` já publicado; a 002 enfileira o lote |
| D004-03 | aberta (004) | Termos da trilha ZF da versão 0 incluem "crédito presumido" e "revenda presencial" só se o fiscal aprovar (D003-10) | Só o conteúdo do perfil |
| D008-04 | aberta (008) | A 003 expõe todos os temas ativos; a 008 escolhe quais viram cartão | — |
| fis-d003-justificativa-10 | PRESUMIDO (usuário, 20/12/2026) | Na web (API), justificativa da 003 com no mínimo 10 caracteres, como na 004 e na 006; observação do envio opcional, mas com o mesmo mínimo quando vier. CLI e serviços seguem só exigindo texto não vazio | Outro mínimo: só `JUSTIFICATIVA_MIN` em `painel.web.api.apoio` |
| — | suposição | O CNPJ alfanumérico já pode aparecer nos CSVs | Se só vier numérico, nada muda (o validador aceita os dois) |
| — | suposição | Em produção, as tabelas começam vazias e as fixtures só são carregadas em dev e homologação; resumo vazio = "sem dados de referência carregados" | Carregar fixtures em produção não é recomendado (dados fictícios chegariam à IA) |
| — | suposição | Docker/Compose na VM (igual aos planos 001 e 010) | Unidade systemd roda `painel referencia semear` depois de migrar |

## Adendo (26/11/2026) — respostas do time às dúvidas D003 e decisões de implementação

| Dúvida | Resposta | Decisão de implementação |
| --- | --- | --- |
| D003-01 | **Mesclagem**, com validação do fiscal "com auxílio da IA" | Carga vira **proposta**: o upload valida as linhas e grava a carga com `resultado = 'aguardando_aprovacao'`, junto com a **comparação com a vigente** (incluídos, alterados, ausentes). Só depois da **aprovação de uma administradora** (justificativa obrigatória) ela passa a valer. A tabela vigente é a **mesclagem** das cargas aprovadas (último registro de cada CNPJ). Os CNPJs ausentes no arquivo novo continuam, a menos que a administradora marque **"remover os ausentes"** na aprovação: é assim que as fixtures saem quando chega o arquivo real (CA003-15). **"Auxílio da IA": conflita com o Princípio 4** (a IA nunca recebe listas de clientes ou fornecedores). A IA **não** recebe linhas; a proposta mostra ao fiscal um **resumo agregado da diferença** (contagens por esfera/regime/UF, com a mesma supressão do resumo), calculado por código. Se o fiscal quiser IA de fato, isso exige mudar a constituição — ponto levado ao usuário |
| D003-02 | Aceitar as válidas, rejeitar as inválidas e informar | Mantido (ADR-26): linhas inválidas vão para `carga_erro` e aparecem no relatório; as válidas entram na proposta |
| D003-03 | Sim | Detecção de `;`/`,` e UTF-8/Windows-1252 (ADR-26) |
| D003-04 | Informar posteriormente | Lista de exclusão da spec §5.1 entra na semente marcada **rascunho**; troca é nova versão do perfil |
| D003-05 | "Pode deixar ambos" | Mantida a semente com **um registro por tributo** (4), com `regiao = [AM, AC, RO, RR]`; o desdobramento por estado, se o fiscal quiser, é cadastro (`origem = cadastro`) sem mudança de código |
| D003-06 | Incluir também incentivos privados | A semente não inventa benefícios: o Mapa ganha **cadastro de benefício** por administradora (`origem = cadastro`, `em_duvida`, base legal a preencher). A lista de incentivos a cadastrar fica com o fiscal |
| D003-08 | Sim | Percentual do Simples = soma de `percentual_compras`; sem a coluna, o resumo usa contagem de fornecedores |
| D003-09 | Sem resposta à explicação | Mantido k = 3 (`PAINEL_REFERENCIA_RESUMO_K_MINIMO`), **dúvida continua aberta** (só configuração) |
| D003-10 | A equipe redige, o fiscal aprova antes da produção | Palavras-chave dos 13 temas, das exclusões e da trilha ZF redigidas na semente com a marca `aprovado_pelo_fiscal: false`; a semente de **produção** recusa subir com essa marca (`painel referencia semear --ambiente producao`), em dev e homologação sobe |
| D003-11 | Sem resposta | Proposta do plano: trecho conferido no texto extraído; item sem texto extraível aceito com `evidencia_verificada = sem_extracao` |
| D003-12 | Aceita com aviso | Soma de `percentual_compras` > 100 vira aviso na proposta |
| D003-13 | Desativado | Tema nunca é apagado (validação) |
| D003-14 | Seguir a proposta | Leitura vê perfil, Mapa, histórico de cargas sem linhas e resumo; linhas e pendências só administradora |
| D003-15 | **Confirmação** (diverge da proposta) | Proposta com queda maior que `REFERENCIA_AVISO_QUEDA_PCT` (50%) em relação à vigente, ou com "remover os ausentes", exige **confirmação explícita** na aprovação (`--confirmar-queda`); sem ela, a aprovação é recusada |

**Permissão antes do SSO (010):** as administradoras são uma lista fechada em `PAINEL_ADMINISTRADORAS` (identificadores, sem e-mail no repositório). A CLI exige `--ator` dessa lista para editar perfil, mudar o Mapa e aprovar cargas; ator fora da lista é recusado e auditado como `acesso_negado` (CA003-02 no nível do serviço; na web, quando a 010 entrar).

**Migração:** `0010_referencia.sql` (numeração global real).
