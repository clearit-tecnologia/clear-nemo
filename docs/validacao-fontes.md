# Validação das fontes nos portais reais (D001-02)

Executada em 01/12/2026 14:53 UTC, pelo cliente educado.

| Fonte | URL sondada | Resultado | Detalhe |
| --- | --- | --- | --- |
| `receita-rtc-legislacao` | https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/reforma-tributaria-do-consumo/legislacao | falha (http) | HTTP 404 em https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/reforma-tributaria-do-consumo/legislacao |
| `receita-rtc-noticias` | https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/reforma-tributaria-do-consumo/ultimas-noticias/noticias | falha (http) | HTTP 404 em https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/reforma-tributaria-do-consumo/ultimas-noticias/noticias |
| `receita-rtc-documentos-fiscais` | https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/reforma-tributaria-do-consumo/documentos-fiscais | falha (http) | HTTP 404 em https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/reforma-tributaria-do-consumo/documentos-fiscais |
| `receita-rtc-piloto-cbs` | https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/reforma-tributaria-do-consumo/piloto-da-cbs | falha (http) | HTTP 404 em https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/reforma-tributaria-do-consumo/piloto-da-cbs |
| `receita-rtc-entenda` | https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/reforma-tributaria-do-consumo/entenda | falha (http) | HTTP 404 em https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/reforma-tributaria-do-consumo/entenda |
| `cgibs-resolucoes` | https://cgibs.gov.br/resolucoes | seletor ausente | 'main' não encontrado |
| `cgibs-atos-conjuntos` | https://cgibs.gov.br/atos-conjuntos | seletor ausente | 'main' não encontrado |
| `cgibs-atos-tecnicos-conjuntos` | https://cgibs.gov.br/atos-tecnicos-conjuntos | seletor ausente | 'main' não encontrado |
| `cgibs-comunicados` | https://cgibs.gov.br/comunicados-oficiais | seletor ausente | 'main' não encontrado |
| `cgibs-documentos-tecnicos` | https://cgibs.gov.br/documentos-tecnicos | seletor ausente | 'main' não encontrado |
| `nfe-notas-tecnicas` | https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY= | lista itens datados | 48203 caracteres no seletor, 326 links, 350 datas |
| `nfse-documentacao-tecnica` | https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica | abre | 489 caracteres no seletor, 0 links, 1 datas |
| `dou-inlabs` | https://inlabs.in.gov.br/ | abre | HTTP 200, 5700 bytes |
| `planalto-lc214` | https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm | falha (robots_indisponivel) | robots.txt de www.planalto.gov.br inacessível (rede) e sem cópia |
| `planalto-lc214` (20/12/2026) | idem | abre com UA no formato `Mozilla/5.0 (compatible; …)` | firewall derruba UA fora do formato de navegador; robots.txt 404 (sem restrições); `formato_ua: navegador_compativel` só nesta fonte (PRESUMIDO ti-d001-planalto-ua) |
| `suframa-noticias` | https://www.gov.br/suframa/pt-br/assuntos/noticias | lista itens datados | 14088 caracteres no seletor, 250 links, 32 datas |
| `suframa-estudos` | https://www.gov.br/suframa/pt-br/centrais-de-conteudo/estudos | abre | 1589 caracteres no seletor, 32 links, 2 datas |
| `suframa-resolucoes-cas` | https://www.gov.br/suframa/pt-br/composicao/cas/resolucoes-do-cas | abre | 668 caracteres no seletor, 8 links, 2 datas |
| `suframa-decretos` | https://www.gov.br/suframa/pt-br/acesso-a-informacao/legislacao/decretos | lista itens datados | 6317 caracteres no seletor, 38 links, 59 datas |
| `suframa-leis` | https://www.gov.br/suframa/pt-br/acesso-a-informacao/legislacao/leis | lista itens datados | 5681 caracteres no seletor, 29 links, 49 datas |
| `sefaz-am-silt-ultimas` | https://sistemas.sefaz.am.gov.br/silt | falha (robots_indisponivel) | robots.txt de sistemas.sefaz.am.gov.br inacessível (tamanho_excedido) e sem cópia |
| `sefaz-am-silt-decretos` | https://sistemas.sefaz.am.gov.br/silt/norma/decreto | falha (robots_indisponivel) | robots.txt de sistemas.sefaz.am.gov.br inacessível (tamanho_excedido) e sem cópia |
| `sefaz-am-noticias` | https://www.sefaz.am.gov.br/noticias?page=0 | lista itens datados | 3539 caracteres no seletor, 61 links, 10 datas |
| `calculadora-rtc` | https://github.com/ReceitaFederal/calculadora-rtc-regime-regular/releases.atom | bloqueada | robots.txt de github.com proíbe /ReceitaFederal/calculadora-rtc-regime-regular/releases.atom |
| `contabeis-rss` | https://www.contabeis.com.br/rss | abre (sem itens) | 0 itens no feed |
| `reformatributaria-rss` | https://www.reformatributaria.com/feed/ | lista itens datados | 10 itens no feed |
| `camara-proposicoes` | https://dadosabertos.camara.leg.br/api/v2/proposicoes?keywords=CBS&itens=5 | abre | HTTP 200, 2953 bytes |
| `senado-materias` | https://legis.senado.leg.br/dadosabertos/materia/pesquisa/lista.json?palavraChave=CBS | abre | HTTP 200, 16421 bytes |
