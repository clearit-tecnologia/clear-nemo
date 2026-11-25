# Documento de requisitos v1.0 — transcrição dos IDs

Fonte: `~/requisitos.docx` (com `~/requisitos.pdf` de 23 páginas, de mesmo conteúdo) —
"Documentação de requisitos do projeto de análise tributária para o time fiscal", versão 1.0,
outubro/2026. Transcrição feita em 29/10/2026 para servir de referência às specs. Em caso de
dúvida, **o documento original prevalece**. O `.docx` não tem comentários nem controle de
alterações. As anotações do fiscal estão no próprio texto das tabelas.

A coluna **Validação fiscal** reproduz o que está no PDF, inclusive os comentários escritos pelo fiscal.

## Objetivos mensuráveis (seção 1)

| # | Objetivo | Meta |
| --- | --- | --- |
| O1 | Detectar novas normas e versões de notas técnicas | Em até 24 h da publicação |
| O2 | Classificar relevância para a ClearIT | 100% dos itens com nota de relevância e justificativa |
| O3 | Simular impacto financeiro em CBS e IBS | Por operação-tipo, cliente-tipo e UF/município |
| O4 | Gerar parecer de IA (efeito, ação, contorno) | Para todo item de relevância média ou alta |
| O5 | Manter a emissão fiscal conforme | Zero rejeições por layout IBS/CBS não tratado |

## Escopo e premissas (seção 2) — pontos que afetam as specs

- Dentro do escopo: CBS, IBS e IS (CBS/IBS em destaque); transição de PIS/Cofins, ICMS e ISS;
  simulação sobre operações reais (revenda NF-e; SOC, COPS, Infra Moderna em NFS-e); setor público;
  matriz na Amazônia Ocidental (benefícios de ICMS, IPI, PIS e Cofins na compra de equipamentos,
  revenda em AM, AC, RO e RR); locação e faturas de locação; notas de débito; split payment;
  alertas por e-mail e Teams.
- Fora do escopo (fase 1): emissão de documentos e alteração automática do ERP; planejamento
  societário; tributos não ligados ao consumo.
- Premissas: Lucro Real **"a confirmar com o fiscal"**; ERP expõe vendas, compras, NCM/NBS, CFOP,
  cliente, UF e cClassTrib por API ou exportação diária; alíquotas só da Calculadora de Tributos;
  todo parecer revisado pelo fiscal.

## Fontes (seção 4)

| Fonte | Tipo | O que monitorar | Método | Frequência |
| --- | --- | --- | --- | --- |
| Calculadora de Tributos (RTC) – Receita/Serpro | Oficial | Alíquotas por UF/município, cClassTrib, versão da base, cálculo por item | API REST pública (também instalável localmente) | Diária + a cada simulação |
| Portal Nacional da Tributação sobre Bens e Serviços (consumo.tributos.gov.br) e APIs de apuração da CBS | Oficial | Débitos, créditos e pagamentos da própria ClearIT | API oficial com credencial da empresa (portal exige gov.br, não é raspado) | Diária |
| DOU – INLABS | Oficial | Decretos, portarias, INs, atos conjuntos | Download XML + filtro por palavra-chave (in.gov.br bloqueia robôs) | Diária, após 6h |
| Receita – Programa da Reforma Tributária do Consumo | Oficial | Legislação (marcos, atos conjuntos, atos técnicos conjuntos), Últimas notícias, Documentos fiscais, Piloto da CBS | Scraper por hash | A cada 6 h |
| Portal do CGIBS | Oficial | Resoluções, Atos Conjuntos, Atos Técnicos Conjuntos, Comunicados Oficiais, Documentos Técnicos | Scraper por hash em cada subpágina | A cada 6 h |
| Portal Nacional da NF-e | Oficial | Notas técnicas, versões, pacotes de schema | Scraper por hash | A cada 6 h |
| Portal DF-e SVRS | Oficial | Tabelas de CST e cClassTrib IBS/CBS | Download da tabela + diff | Diária |
| Portal da NFS-e Nacional | Oficial | Notas técnicas da NFS-e | Scraper por hash | A cada 6 h |
| Portal Contábeis – Reforma Tributária | Complementar | Notícias que antecipam publicações | RSS; só manchete e link | A cada 6 h |
| Portal da Reforma Tributária | Complementar | Manchetes (parte paga) | RSS ou página de notícias; só manchete e link | A cada 6 h |
| Câmara e Senado – dados abertos | Complementar | Projetos que alterem a LC 214/2025 ou a LC 227/2026 | API de dados abertos | Diária |
| Receita – Entenda a Reforma | Referência | Cronograma oficial 2026–2033, usado pela IA | Verificação por hash | Mensal |
| TOTVS TDN – Linha RM | Condicional | Entregas do ERP, se a ClearIT usar TOTVS RM | Manual (bloqueia robôs) | Semanal |

Regras do scraper: respeitar robots.txt, user-agent ClearIT, 1 requisição a cada 2 s por domínio;
mudança por hash do conteúdo normalizado; baixar e arquivar o PDF de cada NT nova com versão e data
de captura; **alertar o time técnico** se o parser falhar.

## Requisitos funcionais (seção 5)

### 5.1 Coleta e monitoramento normativo

| ID | Requisito | Critério de aceite | Prioridade | Validação fiscal |
| --- | --- | --- | --- | --- |
| RF01 | Coletar as fontes da seção 4 com frequência configurável por fonte | Cada captura registra URL, data de publicação, data de captura e hash | Alta | Aceito |
| RF02 | Detectar nova versão de nota técnica, schema ou tabela e gerar o diff entre versões | O diff destaca campos, regras de validação e datas alterados | Alta | Aceito |
| RF03 | Consultar diariamente a versão da base da Calculadora de Tributos | Mudança de versão gera evento com alíquotas antes e depois por UF/município | Alta | Aceito |
| RF04 | Arquivar o documento original (PDF ou XML) de cada norma | Arquivo recuperável pelo histórico, com hash de integridade | Alta | Aceito |
| RF05 | Deduplicar a mesma norma capturada em fontes diferentes | Uma norma gera um único item, com todas as fontes vinculadas | Média | Aceito |
| RF06 | Classificar a norma por tipo (lei, decreto, resolução, ato conjunto, nota técnica, release) e tributo (CBS, IBS, IS, transição) | 100% dos itens com tipo e tributo preenchidos | Média | Aceito |
| RF07 | Extrair data de vigência e prazos de adequação | Data preenchida ou marcada como não identificada para revisão | Alta | Aceito |
| RF08 | Permitir cadastro manual de norma recebida por outro canal (ex.: contabilidade) | Item manual segue o mesmo fluxo de análise e parecer | Média | **Pendente** — "não considero viável" |

### 5.2 Cadastro e parametrização fiscal

| ID | Requisito | Critério de aceite | Prioridade | Validação fiscal |
| --- | --- | --- | --- | --- |
| RF09 | Manter operações-tipo com produto ou serviço, NCM/NBS, CFOP, CST IBS/CBS, cClassTrib e UF/município de origem e destino | Toda venda dos últimos 12 meses associada a uma operação-tipo (natureza da operação) | Alta | Aceito |
| RF10 | Classificar clientes em privado ou público e, se público, por ente (União, estado, DF, município) | Todo cliente com CNPJ de órgão público tem ente informado | Alta | Aceito |
| RF11 | Manter perfil de crédito dos fornecedores (regime, destaque de IBS/CBS) | Fornecedores responsáveis por 80% das compras com perfil preenchido | Média | Aceito |
| RF12 | Importar diariamente do ERP vendas, compras e devoluções | Carga diária concluída até 7h, com conferência de totais contra o ERP | Alta | **Pendente** — "stand by" |
| RF13 | Apontar inconsistências de cadastro (NCM sem cClassTrib, cliente público sem ente) | Cada inconsistência vira pendência com responsável | Alta | Aceito |
| RF14 | Versionar a parametrização fiscal | Toda alteração guarda autor, data, valor anterior e justificativa | Alta | Aceito |

### 5.3 Simulação e impacto financeiro

| ID | Requisito | Critério de aceite | Prioridade | Validação fiscal |
| --- | --- | --- | --- | --- |
| RF15 | Recalcular CBS e IBS de cada operação-tipo pela calculadora oficial a cada mudança de regra ou versão da base | Recálculo disparado automaticamente, sem ação manual | Alta | Aceito |
| RF16 | Comparar antes e depois em alíquota efetiva e em R$ | Comparativo por operação-tipo, cliente e linha de negócio | Alta | Aceito |
| RF17 | Projetar o impacto em 12 meses com base no faturamento e nas compras dos últimos 12 meses | Projeção mostra premissas usadas e pode ser refeita | Alta | Aceito |
| RF18 | Comparar a carga do modelo atual com a do modelo novo, ano a ano até 2033 | Série anual por linha de negócio | Média | Aceito |
| RF19 | Calcular créditos aproveitáveis por fornecedor e o efeito no custo líquido | Crédito estimado conciliável com a apuração da CBS | Média | Aceito |
| RF20 | Calcular o preço de venda necessário para manter a margem atual | Preço-alvo por operação-tipo após cada mudança | Média | Aceito |
| RF21 | Simular preço líquido em propostas para entes públicos (compras governamentais) | Simulação por ente e por item da proposta | Alta | Aceito |
| RF22 | Salvar e comparar cenários manuais de preço, margem e mix de clientes | Até 5 cenários lado a lado | Baixa | Aceito |

### 5.4 Nota fiscal

| ID | Requisito | Critério de aceite | Prioridade | Validação fiscal |
| --- | --- | --- | --- | --- |
| RF23 | Validar diariamente uma amostra de XMLs de NF-e contra o schema e as regras vigentes | Amostra mínima de 10% das notas do dia, com relatório de erros | Alta | Aceito |
| RF24 | Validar NFS-e quanto ao indicador de operação (cIndOp) e ao local de recolhimento do IBS | 100% das NFS-e de serviços gerenciados verificadas | Alta | Aceito |
| RF25 | Conferir IBS e CBS destacados nas notas contra o recálculo da calculadora | Divergência acima da tolerância (RN17) vira pendência | Alta | Aceito |
| RF26 | Listar, para cada nova nota técnica, os campos e regras alterados e os ajustes no emissor | Lista com prazo de homologação e produção | Alta | Aceito |
| RF27 | Validar notas de entrada para garantir o direito ao crédito | Nota de fornecedor sem IBS/CBS destacado gera alerta (RN20) | Média | Aceito |
| RF28 | Exibir rejeições por código de regra de validação | Ranking mensal das 10 regras com mais rejeições | Média | Aceito |

### 5.5 IA e parecer

| ID | Requisito | Critério de aceite | Prioridade | Validação fiscal |
| --- | --- | --- | --- | --- |
| RF29 | Gerar parecer de IA (seção 7) para itens de relevância média ou alta | Parecer gerado em até 1 h após a captura | Alta | Aceito |
| RF30 | Exigir fundamento com fonte e trecho em todo parecer | Parecer sem fundamento é descartado (RN13) | Alta | Aceito |
| RF31 | Registrar a revisão do fiscal: aprovado, ajustado ou descartado, com justificativa | Nenhum parecer chega à diretoria sem revisão registrada | Alta | Aceito |
| RF32 | Criar ações no plano de ação a partir do parecer aprovado | Cada ação nasce com responsável e prazo sugeridos | Alta | Aceito |
| RF33 | Usar pareceres validados como base de conhecimento dos próximos | Parecer novo cita pareceres anteriores relacionados | Média | Aceito |

### 5.6 Comunicação e gestão

| ID | Requisito | Critério de aceite | Prioridade | Validação fiscal |
| --- | --- | --- | --- | --- |
| RF34 | Enviar alertas por e-mail e Teams conforme a matriz de relevância (RN21) | Alerta de relevância alta entregue em até 15 min | Alta | Aceito |
| RF35 | Enviar resumo semanal para fiscal (apenas fiscal no momento) | Resumo toda segunda-feira até 9h | Média | Aceito |
| RF36 | Gerir o plano de ação com responsável, prazo, status e lembretes | Lembrete 3 dias antes do vencimento | Alta | Aceito |
| RF37 | Gerar relatório mensal em PDF para a diretoria | Disponível até o 5º dia útil do mês | Baixa | Aceito |
| RF38 | Exportar qualquer tabela em CSV | Exportação respeita o perfil de acesso | Média | Aceito |
| RF39 | Consultar a trilha de auditoria por norma, cálculo, parecer e usuário | Busca retorna o histórico completo de um item | Alta | Aceito |

## Regras de negócio (seção 6)

Os limites numéricos (R$ 100 mil, confiança 0,6, 90 dias, tolerâncias) são propostas iniciais a
definir pela responsável fiscal; todos parametrizáveis.

| ID | Regra | Exemplo ou parâmetro | Validação fiscal |
| --- | --- | --- | --- |
| RN01 | Alíquotas, bases e reduções vêm só da Calculadora oficial; valor manual exige aprovação do fiscal | Ajuste manual marcado como exceção no histórico | Aceito |
| RN02 | Todo cálculo registra a versão da base da calculadora; cálculos de versões diferentes não são somados sem recálculo | Base V0039 x V0040 | **Revisar** — "não entendi" |
| RN03 | O ano das regras aplicadas é o do fato gerador (emissão da nota), não o da data do cálculo | Nota de dez/2026 recalculada em 2027 usa regras de 2026 | Aceito |
| RN04 | Em 2026, CBS 0,9% e IBS 0,1% são destaque sem recolhimento, desde que as obrigações acessórias estejam cumpridas; nota que falha na validação é exposição ao recolhimento | Exposição somada no indicador de risco | Aceito |
| RN05 | Na transição, PIS/Cofins (até 2026) e ICMS/ISS (até 2032) entram no comparativo conforme a regra de exclusão da base da calculadora | Evita dupla incidência | Aceito |
| RN06 | Toda operação-tipo precisa de NCM/NBS, CST IBS/CBS e cClassTrib; sem eles, fica pendente e fora das projeções | Pendência atribuída ao fiscal | Aceito |
| RN07 | Cliente com CNPJ de órgão público exige o ente; sem ele, a venda é simulada como privada e como pública e marcada como pendência | Prefeitura sem ente informado | Aceito |
| RN08 | Em NFS-e, o IBS municipal vai para o município do local da operação; divergência cadastro × nota gera pendência | SOC remoto a cliente em outra UF | Aceito |
| RN09 | Contrato com bens e serviços juntos é simulado item a item | Hardware + instalação + suporte | Aceito |
| RN10 | Relevância **alta**: altera alíquota, base, crédito, layout da nota ou prazo com vigência em até 90 dias, ou impacto ≥ R$ 100 mil em 12 meses. **Média**: impacto de R$ 10 mil a R$ 100 mil ou vigência de 90 a 365 dias. **Baixa**: demais | NT com produção em 60 dias = alta | Aceito |
| RN11 | Efeito **positivo**: reduz carga ou aumenta crédito líquido. **Negativo**: aumenta carga, reduz crédito ou cria exposição a multa. **Misto**: os dois sentidos. **Neutro**: impacto < R$ 1 mil em 12 meses | Compras governamentais = misto | Aceito |
| RN12 | Mudança sem dados suficientes recebe efeito **a avaliar** e fica fora do impacto líquido do dashboard | Norma que depende de regulamentação futura | Aceito |
| RN13 | Parecer sem fundamento (fonte e trecho) é descartado automaticamente | Parecer que não cita artigo nem item da NT | Aceito |
| RN14 | Revisão humana obrigatória quando confiança < 0,6, impacto ≥ R$ 100 mil ou contorno envolver contrato, licitação ou estrutura societária | Limites parametrizáveis | Aceito |
| RN15 | Parecer só gera alerta à diretoria e ações no plano depois de aprovado pelo fiscal | Status aprovado com autor e data | Aceito |
| RN16 | Contorno com aditivo contratual ou pedido de revisão de preço em contrato público vai obrigatoriamente ao jurídico | Lei 14.133/2021, art. 134 | Aceito |
| RN17 | Tolerância entre IBS/CBS da nota e o recálculo: R$ 0,01 por item ou 0,5% do tributo, o que for maior | Acima disso vira pendência | Aceito |
| RN18 | Nota emitida a partir de 01/08/2026 sem o grupo IBS/CBS é exposição a penalidade e entra como pendência crítica | Fim da carência do Ato Conjunto | Aceito |
| RN19 | Nova versão de NT com data de produção gera ação para TI com prazo 15 dias antes dessa data | Produção em 01/02 = prazo TI em 17/01 | Aceito |
| RN20 | Nota de fornecedor sem IBS/CBS destacado gera alerta de crédito em risco para Compras | Fornecedor que não atualizou o emissor | Aceito |
| RN21 | Relevância alta: Teams imediato e e-mail para fiscal **e responsável da área**. Média: resumo diário. Baixa: resumo semanal | Matriz de destinatários mantida pelo fiscal | Aceito |
| RN22 | Mudança com vigência em até 30 dias sobe para relevância alta, qualquer que seja o impacto | Prazo curto de adequação | Aceito |
| RN23 | Toda ação tem um único responsável e prazo; ação vencida é escalada ao gestor da área após 2 dias úteis | Escalonamento automático | Aceito |
| RN24 | Ação só é concluída com evidência anexada | Nota homologada, aditivo assinado, print do emissor | Aceito |
| RN25 | Valores por cliente só aparecem para fiscal, diretoria e comercial responsável pela conta; demais perfis veem totais agregados | TI vê apenas totais | **Aceito com ressalvas** (ressalva não descrita) |
| RN26 | Normas, cálculos e pareceres são imutáveis; correção cria nova versão e mantém a anterior | Histórico preservado | Aceito |

## Módulo de IA (seção 7) — resumo

- A IA interpreta e redige; **os números vêm sempre da Calculadora**.
- Entradas: texto integral + diff (RF02); recálculo antes/depois (RF15–RF17); perfil da ClearIT;
  base RAG com LC 214/2025, regulamentos de CBS/IBS, NTs vigentes e pareceres validados.
- Perguntas: como nos afeta (efeito, R$ em 12 meses, áreas, confiança); o que fazer (ações com
  responsável, prazo, dependência); como contornar (alternativas legais com prós, contras, efeito).
- Saída JSON validada: `mudanca_id, relevancia, efeito, impacto_12m_brl, confianca, areas, resumo,
  fundamento[{fonte, trecho}], acoes[{acao, responsavel, prazo}], contornos[{alternativa,
  efeito_estimado_brl, riscos}], requer_revisao_juridica`.
- Segurança: fundamento obrigatório; IA não calcula; contornos lícitos (societário/litígio →
  jurídico); confiança < 0,6 ou impacto > R$ 100 mil → revisão humana antes de alerta à diretoria;
  dados de clientes/contratos anonimizados; **API corporativa com retenção zero**.

## Dashboard (seção 9) — resumo

| Bloco | Conteúdo | Filtros |
| --- | --- | --- |
| Indicadores de topo | Alíquota efetiva CBS e IBS (UF + município), carga sobre faturamento, saldo de créditos, impacto líquido acumulado 12 meses | Período, linha de negócio |
| Variação de alíquota | Linha do tempo CBS/IBS 2026–2033 com modelo atual sobreposto | UF, município, operação-tipo |
| Feed de mudanças | Norma, fonte, data, relevância e efeito, link para o parecer | Fonte, relevância, efeito |
| Impacto por mudança | Barras com efeito em R$ (positivo acima de zero, negativo abaixo) | Período |
| Linhas de negócio | Carga e margem antes/depois (revenda, serviços gerenciados, setor público) | Cliente público/privado |
| Conformidade da nota | % de notas sem erro IBS/CBS, rejeições por regra, versão de schema | Modelo (NF-e, NFS-e) |
| Plano de ação | Ações abertas dos pareceres, responsável, prazo, status | Área, status |

Requisitos: atualização automática após cada coleta com data/hora visível; toda variação leva à
fonte e ao parecer; acesso por perfil (diretoria resumida; fiscal e TI completo; comercial preço e
margem); desktop e celular, claro e escuro.

## Requisitos não funcionais (seção 10) — todos com validação fiscal **Pendente**

| ID | Requisito | Meta ou medição |
| --- | --- | --- |
| RNF01 | Disponibilidade | 99,5% em horário comercial (8h–20h, dias úteis) |
| RNF02 | Resiliência dos coletores | 3 novas tentativas com intervalo crescente; fonte sem coleta > 24 h alerta TI |
| RNF03 | Tempo de recálculo | Todas as operações-tipo em até 15 min após uma mudança |
| RNF04 | Carga do dashboard | Até 3 s com 12 meses de dados |
| RNF05 | Capacidade | 50 mil notas/mês e 5 mil operações-tipo (confirmar volume) |
| RNF06 | Autenticação | SSO Microsoft 365 (Entra ID) e **MFA obrigatório** |
| RNF07 | Perfis de acesso | Diretoria, fiscal, TI, comercial, jurídico e auditor (só leitura), conforme RN25 |
| RNF08 | Gestão de segredos | Certificado, INLABS e chaves de API em cofre; nunca no código |
| RNF09 | Criptografia | TLS ≥ 1.2 em trânsito; AES-256 em repouso |
| RNF10 | LGPD | Dados pessoais minimizados e base legal registrada por tratamento |
| RNF11 | Dados enviados à IA | Cliente e CNPJ anonimizados; provedor com retenção zero contratada |
| RNF12 | Monitoramento de segurança | Eventos ao SOC da ClearIT; pentest antes da produção |
| RNF13 | Trilha de auditoria | Toda alteração registra usuário, data e valores antes e depois |
| RNF14 | Retenção | Normas, cálculos, pareceres e decisões por 5 anos no mínimo (confirmar com o fiscal) |
| RNF15 | Reprodutibilidade | Cálculo refeito com a mesma versão da base chega ao mesmo valor |
| RNF16 | Backup e recuperação | Backup diário; RPO 24 h; RTO 8 h |
| RNF17 | Observabilidade | Métricas por coletor, latência da calculadora e custo de IA no Dynatrace |
| RNF18 | Ambientes | Dev, homologação e produção; homologação usa ambientes de teste da Receita e Sefaz |
| RNF19 | Extensibilidade | Nova fonte por configuração, sem alterar o núcleo |
| RNF20 | Testes dos coletores | Teste automático diário de cada parser contra página de referência |
| RNF21 | Custo de IA | Teto mensal parametrizável, alerta a 80% |
| RNF22 | Idioma | Interface, alertas e pareceres em pt-BR |
| RNF23 | Acessibilidade e responsividade | Desktop e celular, claro e escuro, WCAG 2.1 AA |
| RNF24 | Transparência | Toda tela mostra data/hora da última atualização e a fonte de cada número |
| RNF25 | API interna | REST documentada em OpenAPI para o ERP consultar cálculos e alertas |
| RNF26 | Contingência da calculadora | Fila de recálculo e instância local quando a API oficial estiver fora |

## Arquitetura, roadmap e questões em aberto (seções 11–13)

### Arquitetura de referência (figura da seção 11)

"Toda mudança passa por cálculo oficial e revisão humana antes do alerta."

| Camada | Componentes |
| --- | --- |
| Fontes | APIs oficiais (Calculadora RTC, apuração da CBS); Diário Oficial (INLABS, XML diário); Portais (NF-e, NFS-e, SVRS, CGIBS e Receita); ERP ClearIT (vendas, compras e cadastro fiscal) |
| Coleta | Coletores (API, INLABS e scraper por hash) → Base normativa (textos, PDFs, versões e diffs) |
| Núcleo | Motor de impacto (recalcula CBS/IBS na calculadora; recebe a base normativa e o ERP) → IA de parecer (efeito, ação e contorno) → **Revisão fiscal (aprova ou ajusta)** |
| Saídas (após a revisão) | Dashboard (variações em R$); Alertas (e-mail e Teams); Plano de ação (responsável e prazo) |
| Transversal | Observabilidade: Dynatrace (métricas e falhas de coleta) · SOC ClearIT (segurança) |

Stack sugerida: coletores Python (Airflow ou cron em container), PostgreSQL com busca vetorial,
Calculadora com instância local de contingência, IA via API corporativa, dashboard web com SSO
Microsoft 365. Hospedagem na Infra Moderna (Nutanix) ou nuvem.

### Roadmap (figura da seção 12)

"Monitoramento entra antes da CBS plena; impacto e IA seguem em 2027." Fases em sequência; cada
uma só começa quando o critério de passagem da anterior é atingido. Datas sujeitas à prioridade de
outros projetos; estimativa para 2 devs, 1 analista fiscal e 1 responsável de dados.

| Fase | Período | Entregas | Critério para passar à seguinte |
| --- | --- | --- | --- |
| 1 — Monitoramento | nov/2026 | Coletores e base; alertas Teams/e-mail; validação de XML | Coleta estável por 2 semanas |
| 2 — Impacto | dez/2026 a fev/2027 | Integração com ERP; operações-tipo; motor e dashboard; CBS plena em jan/2027 | Cálculo confere com a apuração |
| 3 — IA de parecer | mar a abr/2027 | Parecer de IA; fluxo de revisão; plano de ação | 80% dos pareceres aceitos sem ajuste |
| 4 — Evolução | mai/2027 em diante | Créditos e cenários; split payment; relatório mensal | — |

### Riscos e questões em aberto (seção 13)

- Riscos: mudança de layout dos portais; calculadora fora do ar/beta; IA com interpretação errada;
  cadastro do ERP incompleto (saneamento é pré-requisito da fase 2); volume de normas acima da
  capacidade de revisão.
- Questões em aberto: regime (lucro real ou presumido) e regimes especiais; ERP e emissor em uso
  e se têm API; participação de clientes públicos por esfera; credencial das APIs de apuração da CBS.
