# Spec 010 — Acesso, auditoria e exportação

Status: **rascunho (CHECKPOINT 1)** · Requisitos: RF38, RF39, RNF06, RNF07, RN26 · Semana: 16/11 a 20/11

## 1. Objetivo

Garantir que só pessoas autorizadas acessem o painel (SSO Microsoft Entra ID), com dois perfis;
que toda alteração seja auditável (quem, quando, antes e depois); que registros normativos e
diagnósticos sejam imutáveis (correção = nova versão); e que dados possam ser exportados em CSV
respeitando o perfil.

## 2. Usuários

- **Administradora** (Bianca e Katiane): editam perfil, mapa, uploads e (fase 2) normas manuais;
  revisam diagnósticos e gerem ações.
- **Leitura**: consulta e exporta o que pode ver.

## 3. Rastreabilidade de requisitos

| ID | Descrição nesta spec |
| --- | --- |
| RF39 | Trilha de auditoria consultável por norma, parecer e usuária. |
| RF38 | Exportação CSV respeitando o perfil de acesso. |
| RNF06 | SSO com Microsoft Entra ID. O documento também exige MFA (ver D010-03). |
| RN26 | Imutabilidade: correção cria nova versão e mantém a anterior. |
| RNF07 | Perfis de acesso. No MVP, `administradora` e `leitura` (acordado); o documento prevê 6 perfis. |

Referência: `referencia/requisitos-v1.0.md` (documento de requisitos v1.0). Escopo e prioridade seguem o acordado com o cliente (ver `validacao-requisitos.md`, seção 0). IDs com prefixo local (ex.: `FLT-01`) não existem no documento e são escopo acordado.

## 4. Histórias de usuário

- **H1** Como usuária, quero entrar com minha conta Microsoft da ClearIT, sem senha nova.
- **H2** Como administradora, quero que só nós duas possamos editar perfil, mapa e uploads.
- **H3** Como administradora, quero saber quem mudou o quê e quando, com o antes e o depois.
- **H4** Como administradora, quero ter certeza de que uma norma ou diagnóstico nunca foi alterado por baixo dos panos.
- **H5** Como usuária, quero exportar itens, diagnósticos e ações em CSV.

## 5. Requisitos funcionais detalhados

### 5.1 Autenticação (RNF06)
- SSO via Microsoft Entra ID (OpenID Connect). Sem login local em produção.
- Perfil derivado de **grupos ou app roles** do Entra ID (D010-01); usuária sem grupo/papel é
  negada com mensagem em pt-BR.
- Sessão com expiração (D010-03); logout encerra a sessão local.
- Ambiente de desenvolvimento pode usar um provedor de teste, desligado em produção por configuração.

### 5.2 Autorização (RNF07)
| Ação | administradora | leitura |
| --- | --- | --- |
| Ver dashboard, itens, diagnósticos, ações | ✔ | ✔ |
| Editar Perfil Fiscal / lista de exclusão | ✔ | ✖ |
| Alterar status do Mapa de Benefícios | ✔ | ✖ |
| Upload de tabelas de referência | ✔ | ✖ |
| Revisar diagnóstico, gerir ações | ✔ | ✖ |
| Reclassificar relevância / corrigir vigência | ✔ | ✖ |
| Cadastro manual de norma (fase 2) | ✔ | ✖ |
| Ver tabelas de referência individualizadas | ✔ | D010-04 |
| Exportar CSV | ✔ (tudo que vê) | ✔ (só o que vê) |

Toda verificação é feita no servidor, não apenas escondendo botões.

### 5.3 Auditoria (RF39)
- Registro **somente inclusão** (append-only) para toda alteração feita por pessoa: usuária,
  data/hora (UTC; exibida em São Paulo), entidade, ID, operação, **antes** e **depois** (JSON),
  justificativa (quando exigida), IP/origem.
- Também auditados: login/logout, acesso negado, exportações, uploads.
- Ninguém, nem administradora, edita ou apaga auditoria pela aplicação.
- Eventos de segurança (login recusado, acesso negado, alteração de perfil) registrados em log
  estruturado e alertados à equipe ClearAI (spec 009, ALR-02). O SOC não recebe (ata de 27/10/2026).
  - "Login recusado" é o que o painel enxerga: conta sem perfil, retorno ou token inválido, erro do
    provedor. Senha ou MFA errados acontecem no Entra ID e ficam nos registros de entrada dele.
  - "Alteração de perfil" é detectada no login seguinte da pessoa, porque a mudança é feita no
    Entra ID, fora do painel.
- Tela de consulta da auditoria para administradoras, com filtro por usuária, entidade, item
  normativo (histórico completo de um item, RF39) e período.

### 5.4 Imutabilidade (RN26)
- Itens normativos, versões de documento, classificações, avaliações de relevância, diagnósticos,
  versões do Perfil Fiscal e do Mapa de Benefícios, cargas de CSV e evidências **não são atualizados**: correção cria nova versão com referência à anterior; a tela mostra a
  vigente e o histórico.
- Proteção em duas camadas: aplicação (sem rota de alteração) e banco (bloqueio de UPDATE/DELETE
  nessas tabelas para o usuário da aplicação — detalhado no plano).
- Integridade verificável: originais e evidências guardam hash; verificação periódica de hash
  gera alerta se divergir.

### 5.5 Exportação (RF38)
- CSV (UTF-8 com BOM, separador `;` — D010-05) de: itens (com relevância e motivo), diagnósticos,
  ações, Mapa de Benefícios, tabelas de referência e auditoria (as duas últimas só administradora).
- Exportação respeita filtros aplicados e o perfil da usuária.
- Toda exportação é auditada.
- Proteção contra injeção de fórmula (células de texto iniciadas por `=`, `+`, `-`, `@`, tabulação
  ou CR, conforme a recomendação da OWASP).

## 6. Critérios de aceite

**CA010-01 — SSO** (RNF06)
Dado uma usuária do grupo de administradoras no Entra ID,
Quando acessar o painel,
Então é redirecionada ao login Microsoft e volta autenticada com perfil `administradora`.

**CA010-02 — Sem papel** (RNF06, RNF07)
Dado uma conta da ClearIT sem grupo/papel do painel,
Quando tentar entrar,
Então vê "Acesso não autorizado" em pt-BR, e o evento vai para a auditoria e para a equipe ClearAI.

**CA010-03 — Leitura não edita** (RNF07)
Dado uma usuária `leitura`,
Quando enviar diretamente uma requisição de upload de CSV,
Então recebe 403 e o evento é auditado.

**CA010-04 — Auditoria antes/depois** (RF39)
Dado uma administradora que muda a lista de exclusão,
Quando salvar,
Então a auditoria registra usuária, data, entidade, antes e depois.

**CA010-05 — Auditoria imutável** (RF39)
Dado qualquer registro de auditoria,
Quando a aplicação tentar alterá-lo ou apagá-lo,
Então a operação falha no banco.

**CA010-06 — Imutabilidade de diagnóstico** (RN26)
Dado um diagnóstico gravado,
Quando houver tentativa de UPDATE direto pelo usuário da aplicação,
Então o banco recusa; a correção só é possível criando nova versão.

**CA010-07 — Histórico de versões** (RN26, Princípio 7)
Dado um item com 3 versões de classificação,
Quando a usuária abrir o histórico,
Então vê as 3 com autor/origem e data, e a vigente destacada.

**CA010-08 — Integridade de arquivo** (RN26)
Dado um original arquivado cujo arquivo foi alterado fora do sistema,
Quando a verificação periódica rodar,
Então é gerado alerta de integridade para a equipe ClearAI.

**CA010-09 — Exportação por perfil** (RF38)
Dado uma usuária `leitura`,
Quando exportar,
Então o CSV não inclui auditoria nem dados que ela não vê na tela.

**CA010-10 — Injeção de fórmula** (RF38)
Dado um título de item que começa com "=HYPERLINK(",
Quando for exportado,
Então a célula é escapada e não é interpretada como fórmula.

**CA010-11 — Exportação auditada** (RF38, RF39)
Dado qualquer exportação,
Quando for concluída,
Então há registro na auditoria com usuária, tipo e filtros.

## 7. Fora do escopo

- Perfis adicionais (TI, diretoria, fornecedor).
- Login sem Entra ID.
- Assinatura digital de registros (ICP-Brasil).
- Exportação em PDF/Excel nativo.

## 8. Dúvidas em aberto

- **D010-01** `[PROPOSTA — AGUARDA ADMINISTRADOR DO M365]` Perfis por **grupos** de segurança ou **app roles** no Entra ID? Quem cria o registro do aplicativo no tenant da ClearIT, e quais os nomes dos grupos?

  **Resposta proposta:** app roles, atribuídas a grupos de segurança.
  - O aplicativo define as app roles `administradora` e `leitura`; o painel lê o papel direto no token, sem consultar grupos.
  - A atribuição é feita por grupos, para a gestão de acesso ficar com a TI no Entra ID. Nomes sugeridos: `GS-PainelFiscal-Administradora` e `GS-PainelFiscal-Leitura`.
  - O registro do aplicativo é criado pelo administrador do M365, com os dados técnicos fornecidos pela equipe ClearAI.

  **Confirmar com o administrador do M365:** se a licença do tenant permite atribuir grupos a aplicativos (recurso do Entra ID P1). Se não permitir, a atribuição é feita por usuária.

- **D010-02** ✅ **Resolvida** (ata de 27/10/2026): o acesso aos dados é restrito ao time fiscal; TI e diretoria não têm acesso no MVP.

- **D010-03** `[PROPOSTA — AGUARDA ADMINISTRADOR DO M365]` Política de sessão (expiração, MFA exigida pelo acesso condicional do tenant)? — *Documento v1.0 (RNF06): MFA obrigatório.*

  **Resposta proposta:**
  - **MFA:** exigida por política de acesso condicional do tenant aplicada a este aplicativo. Como defesa adicional, o painel recusa tokens que não indiquem autenticação com MFA.
  - **Sessão do painel:** expira após 30 minutos sem uso e, no máximo, 8 horas após o login, exigindo nova autenticação.

- **D010-04** `[RESPONDIDA]` O perfil `leitura` pode ver as tabelas de clientes públicos/fornecedores individualizadas, ou só os resumos? — *Documento v1.0 (RN25): valores por cliente só para fiscal, diretoria e comercial da conta.* — *Ata de 27/10/2026: acesso restrito ao Fiscal; a dúvida só importa se houver usuária `leitura` dentro do time fiscal.*

  **Resposta proposta:** só os resumos. Tabelas individualizadas ficam restritas ao perfil `administradora`. No MVP a regra não tem efeito prático (D010-09), mas fica definida para quando houver usuária `leitura`.

- **D010-05** `[RESPONDIDA]` CSV com `;` e BOM (abre direto no Excel pt-BR) ou `,` padrão?

  **Resposta proposta:** padrão `;` com BOM UTF-8, vírgula como separador decimal e datas no formato dd/mm/aaaa, para abrir direto no Excel em português. Para integrações, oferecer a opção "formato técnico": `,`, UTF-8 sem BOM, ponto decimal e datas ISO (aaaa-mm-dd).

- **D010-06** `[RESPONDIDA]` Prazo de retenção da auditoria. — *Documento v1.0 (RNF14): retenção mínima de 5 anos. O envio por syslog ao SOC saiu do escopo em 29/10/2026 (eventos vão para a equipe ClearAI).*

  **Resposta proposta:** 5 anos, alinhado à RNF14 e à D001-09. Os registros de auditoria são imutáveis (só inclusão, sem edição ou exclusão pelo painel), e a integridade é verificada pela rotina da D010-13.

- **D010-07** `[RESPONDIDA]` O painel será acessível só pela rede interna/VPN, ou também pela internet (impacta o celular)?

  **Resposta proposta:** no MVP, só pela rede interna/VPN; pelo celular, o acesso é feito com a VPN corporativa. A publicação na internet fica para depois de uma avaliação de segurança (teste de intrusão e publicação atrás de proxy reverso com WAF), dado que o painel reúne informação fiscal sensível.

- **D010-08** `[RESPONDIDA]` O aplicativo no Entra ID exigirá "atribuição obrigatória"? Com "Sim", a conta sem papel é barrada no próprio Entra ID e o painel não consegue auditar o caso (o CA010-02 precisaria ser reescrito). Proposta do plano 010: "Não".

  **Resposta proposta:** "Sim" (diverge da proposta do plano). Com "Não", qualquer conta do tenant consegue se autenticar no aplicativo, e a única barreira passa a ser o painel. Com "Sim", o acesso é barrado antes, no Entra ID, seguindo o menor privilégio.
  - As tentativas barradas ficam registradas nos logs de entrada do Entra ID, consultáveis pelo administrador do M365.
  - O painel mantém, como defesa adicional, a recusa de qualquer token sem papel.
  - Reescrever o CA010-02 para testar essa recusa no painel (com token de teste sem papel) e indicar os logs do Entra ID como fonte de auditoria das tentativas barradas.

- **D010-09** `[RESPONDIDA]` Quem tem perfil `leitura` no MVP? Pela ata e pelo Princípio 10, só Bianca e Katiane acessam, ambas `administradora`; o perfil `leitura` existiria sem titular.

  **Resposta proposta:** ninguém no MVP. O perfil `leitura` existe no sistema e é testado, mas fica sem titular. Atribuí-lo a alguém exige aprovação das administradoras e respeita a restrição da ata (D010-02).

- **D010-10** `[PROPOSTA — AGUARDA ADMINISTRADOR DO M365]` O aplicativo usa segredo de cliente ou certificado? Quem guarda e quem faz a rotação (proposta: equipe ClearAI)?

  **Resposta proposta:**
  - **Certificado, não segredo de cliente.** É a opção recomendada pela Microsoft e não fica exposto como texto em arquivos de configuração.
  - **Guarda:** na VM, com acesso restrito ao serviço do painel, ou em cofre de segredos, se houver.
  - **Rotação:** equipe ClearAI. Validade de 12 meses e alerta operacional 30 dias antes do vencimento (D009-07).
  - **Separação:** usar um registro de aplicativo para o login do painel e outro para o envio de e-mail pelo Graph (D009-04), cada um só com a permissão de que precisa.

  **Observação**: Usará certificado autoassinado e não certificadora (por enquanto)

- **D010-11** `[PROPOSTA — AGUARDA INFRAESTRUTURA]` Onde termina o TLS: no próprio painel ou num proxy/balanceador corporativo?

  **Resposta proposta:** se houver proxy ou balanceador corporativo, o TLS termina nele, com certificado gerido pela TI, e o tráfego até o painel segue criptografado na rede interna. Se não houver, termina num proxy reverso na própria VM do painel. Em qualquer caso, só TLS 1.2 ou superior.

- **D010-12** `[RESPONDIDA]` O "Sair" encerra só a sessão do painel ou também a sessão Microsoft?

  **Resposta proposta:** só a sessão do painel. Encerrar a sessão Microsoft desconectaria a usuária também do Outlook e do Teams. O próximo acesso ao painel continua exigindo as regras da D010-03.

- **D010-13** `[RESPONDIDA]` Frequência da verificação de integridade (proposta: diária, às 03:00 de São Paulo).

  **Resposta proposta:** diária, às 03:00 no horário de São Paulo (America/Sao_Paulo), o fuso de todo o sistema (decisão de 30/11/2026, D009-02). Configurar para não coincidir com as coletas nem com backup. Falha na verificação gera alerta operacional à equipe ClearAI (D009-07) e aparece no cartão de pendências do dashboard (D008-07).

- **D010-14** `[RESPONDIDA]` Limite de linhas por exportação (proposta: 50 000).

  **Resposta proposta:** sim, seguir a proposta: 50 000 linhas. Acima disso, o painel pede para refinar os filtros. Cada exportação é registrada na auditoria (usuária, data/hora, filtros e quantidade de linhas).
