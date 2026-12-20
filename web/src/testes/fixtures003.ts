// Respostas da API da 003 (Perfil Fiscal, Mapa de Benefícios e Referências) para os testes, tipadas pelo
// contrato (`api/modelos.ts`): se o contrato mudar, o type-check aponta aqui. Dados fictícios.
import type {
  DetalheBeneficio,
  DetalheCargaReferencia,
  PaginaMapa,
  PaginaPerfil,
  PainelReferencias,
  PendenciasReferencia,
  RegistrosReferencia,
  Sessao,
  VersaoPerfilDetalhe,
} from "../api/modelos";
import { fixture } from "./apoio";

const PRESUMIDOS_PERFIL = [
  {
    id: "003-d010-perfil",
    descricao: "Temas, palavras-chave e termos da trilha Zona Franca redigidos pela equipe; aguardam aprovação do fiscal.",
  },
  { id: "003-d004-exclusoes", descricao: "Lista de exclusão (temas que não se aplicam à ClearIT) aguarda validação do fiscal." },
];

const ROTULOS = {
  secoes: {
    empresa: "Empresa",
    operacoes: "Operações",
    temas: "Temas",
    exclusoes: "Lista de exclusão",
    trilha_zona_franca: "Trilha Zona Franca",
  },
  regimes: { lucro_real: "Lucro Real" },
  documentos: { nfe: "NF-e", nfse: "NFS-e" },
  origens: { humano: "Decisão de pessoa", sistema: "Sistema" },
};

const DOCUMENTO = {
  versao_formato: 1,
  aprovado_pelo_fiscal: false,
  empresa: {
    regime: "lucro_real",
    optante_simples: false,
    simples: { emissao: "nao_interessa" as const, recebimento: "interessa" as const },
    matriz_uf: "AM",
    texto: "Integradora de tecnologia com matriz em Manaus.",
  },
  operacoes: [
    { codigo: "venda_hw", documento: "nfe", descricao: "Venda de hardware" },
    { codigo: "servico_ti", documento: "nfse", descricao: "Serviços de TI" },
  ],
  temas: [
    { codigo: "locacao", nome: "Locação", ativo: true, palavras_chave: ["locação de bens", "aluguel"] },
    { codigo: "icms", nome: "ICMS", ativo: false, palavras_chave: ["icms"] },
  ],
  exclusoes: [{ codigo: "agro", nome: "Agronegócio", palavras_chave: ["safra", "rural"] }],
  trilha_zona_franca: { termos: ["Zona Franca de Manaus", "Suframa"] },
};

export function perfil(extra: Partial<PaginaPerfil> = {}): PaginaPerfil {
  return {
    documento: structuredClone(DOCUMENTO),
    vigente: { numero: 3, criado_em: "2026-12-10T13:00:00Z", autor: "Ana", justificativa: "Inclui aluguel nos temas." },
    versoes: [
      { numero: 3, criado_em: "2026-12-10T13:00:00Z", autor: "Ana", origem: "humano", justificativa: "Inclui aluguel.", vigente: true, href: "/perfil/versoes/3" },
      { numero: 2, criado_em: "2026-12-01T13:00:00Z", autor: "sistema", origem: "sistema", justificativa: null, vigente: false, href: "/perfil/versoes/2" },
    ],
    pode_editar: true,
    secoes_editaveis: ["temas", "exclusoes", "trilha_zona_franca"],
    presumidos: PRESUMIDOS_PERFIL,
    rotulos: ROTULOS,
    ...extra,
  };
}

export function perfilVersao(): VersaoPerfilDetalhe {
  return { numero: 2, documento: structuredClone(DOCUMENTO), secoes_alteradas: ["temas"], presumidos: PRESUMIDOS_PERFIL, rotulos: ROTULOS };
}

const STATUS = [
  { valor: "mantido", rotulo: "Mantido", tom: "ok" as const },
  { valor: "alterado", rotulo: "Alterado", tom: "aviso" as const },
  { valor: "extinto", rotulo: "Extinto", tom: "erro" as const },
  { valor: "substituido", rotulo: "Substituído", tom: "info" as const },
  { valor: "em_duvida", rotulo: "Em dúvida", tom: "neutro" as const },
];

const PRESUMIDOS_MAPA = [
  { id: "003-d006-beneficios", descricao: "Benefícios da Zona Franca derivados do Perfil Fiscal; nascem 'em dúvida' até a validação do fiscal." },
  { id: "003-d011-trecho", descricao: "Trecho da evidência conferido no texto extraído do item." },
];

const BENEFICIOS = [
  {
    codigo: "zfm_ipi",
    nome: "Isenção de IPI na ZFM",
    tributo: "IPI",
    operacao: "venda_hw",
    regiao: ["AM"],
    status: "em_duvida",
    status_rotulo: "Em dúvida",
    base_legal: "DL 288/1967",
    substituido_por: null,
    evidencia_verificada: "sem_extracao",
    sem_extracao: true,
    href: "/mapa/beneficios/zfm_ipi",
  },
  {
    codigo: "zfm_pis",
    nome: "PIS/Cofins alíquota zero",
    tributo: "PIS/Cofins",
    operacao: "venda_hw",
    regiao: ["AM", "RR"],
    status: "mantido",
    status_rotulo: "Mantido",
    base_legal: "",
    substituido_por: null,
    evidencia_verificada: null,
    sem_extracao: false,
    href: "/mapa/beneficios/zfm_pis",
  },
];

export const ID_SUGESTAO = "0b7c9d3e-1111-4a2b-9c3d-123456789abc";
export const ID_ITEM_OFICIAL = "fb92a4f2-1130-4341-8dd4-1ac506c2b06b";

export function mapa(extra: Partial<PaginaMapa> = {}): PaginaMapa {
  return {
    revisao: 7,
    sha256: "a".repeat(64),
    beneficios: structuredClone(BENEFICIOS),
    sugestoes: [
      {
        id: ID_SUGESTAO,
        beneficio_codigo: "zfm_ipi",
        beneficio_href: "/mapa/beneficios/zfm_ipi",
        status_sugerido: "substituido",
        status_rotulo: "Substituído",
        trecho: "Fica substituída a isenção do IPI pelo crédito presumido.",
        item_id: ID_ITEM_OFICIAL,
        item_titulo: "LC 214/2025, art. 444",
        item_href: `/itens/${ID_ITEM_OFICIAL}`,
        criado_em: "2026-12-15T12:00:00Z",
      },
    ],
    pode_alterar: true,
    status_opcoes: STATUS,
    presumidos: PRESUMIDOS_MAPA,
    ...extra,
  };
}

export function beneficio(extra: Partial<DetalheBeneficio> = {}): DetalheBeneficio {
  return {
    beneficio: structuredClone(BENEFICIOS[0]!),
    historico: [
      { numero: 1, criado_em: "2026-12-01T12:00:00Z", autor: "sistema", origem: "sistema", justificativa: "[em_duvida] carga inicial", vigente: true },
    ],
    itens_oficiais: [{ id: ID_ITEM_OFICIAL, titulo: "LC 214/2025, art. 444", publicado_em: "2026-12-14T00:00:00Z" }],
    substitutos: [{ codigo: "zfm_pis", nome: "PIS/Cofins alíquota zero" }],
    status_opcoes: STATUS,
    pode_alterar: true,
    limites: { evidencia_trecho: 2000, base_legal: 500, justificativa: 1000 },
    presumidos: PRESUMIDOS_MAPA,
    ...extra,
  };
}

const CARGA = {
  id: 12,
  tabela: "fornecedores",
  tabela_rotulo: "Fornecedores",
  numero: 4,
  criado_em: "2026-12-18T15:00:00Z",
  resultado: "aguardando_aprovacao",
  resultado_selo: { rotulo: "Aguardando aprovação", tom: "aviso" as const },
  motivo_rejeicao: null,
  aceitas: 120,
  rejeitadas: 2,
  pendencias: 3,
  decisao: null,
  decisao_selo: null,
  autor: "Ana",
  href: "/referencias/cargas/12",
};

export function painelReferencias(extra: Partial<PainelReferencias> = {}): PainelReferencias {
  return {
    situacao: [
      { tabela: "clientes_publicos", rotulo: "Clientes públicos", atualizado_em: "2026-12-10T12:00:00Z", href: "/referencias/tabelas/clientes_publicos" },
      { tabela: "fornecedores", rotulo: "Fornecedores", atualizado_em: null, href: "/referencias/tabelas/fornecedores" },
    ],
    cargas: [structuredClone(CARGA)],
    resumo: null,
    resumo_texto: "Clientes públicos: 42 (União: 10; Estado: menos de 3)\nFornecedores: 120",
    fonte_indisponivel: false,
    tabelas: [
      { codigo: "clientes_publicos", rotulo: "Clientes públicos", cabecalhos: "cnpj,razao_social,esfera,uf,municipio" },
      { codigo: "fornecedores", rotulo: "Fornecedores", cabecalhos: "cnpj,razao_social,regime,percentual_compras" },
    ],
    max_mb: 5,
    pode_upload: true,
    pode_individual: true,
    presumidos: [{ id: "003-d009-ufs", descricao: "Resumo para a IA por esfera, UF e regime; aguarda validação fiscal." }],
    ...extra,
  };
}

export function detalheCarga(extra: Partial<DetalheCargaReferencia> = {}): DetalheCargaReferencia {
  return {
    carga: structuredClone(CARGA),
    comparacao: { proposta: 120, vigentes: 200, incluidos: 5, alterados: 10, inalterados: 105, ausentes: 85, queda_pct: 42.5, acima_do_limite: true },
    erros_linha: [
      { linha: 7, coluna: "cnpj", codigo: "cnpj_invalido", mensagem: "CNPJ com dígito verificador inválido." },
      { linha: 9, coluna: null, codigo: null, mensagem: "Linha com colunas a menos." },
    ],
    limite_queda_pct: 20,
    pode_decidir: true,
    ...extra,
  };
}

export function pendenciasReferencia(): PendenciasReferencia {
  return {
    pendencias: [
      { tipo: "cliente_sem_esfera", rotulo: "Cliente público sem esfera", descricao: "Clientes sem esfera informada.", quantidade: 4 },
      { tipo: "fornecedor_regime_desconhecido", rotulo: "Fornecedor sem regime ou com regime DESCONHECIDO", descricao: "Fornecedores sem regime.", quantidade: 1 },
    ],
  };
}

export function registros(extra: Partial<RegistrosReferencia> = {}): RegistrosReferencia {
  return {
    tabela: "fornecedores",
    rotulo: "Fornecedores",
    so_pendentes: false,
    linhas: [
      { cnpj: "00.000.000/0001-91", razao_social: "Fornecedora Fictícia Ltda", regime: "REGULAR", regime_rotulo: "Regular", pendencia: null },
      { cnpj: "11.111.111/0001-11", razao_social: "Exemplo Comércio ME", regime: null, regime_rotulo: null, pendencia: "Pendente: regime ausente" },
    ],
    limite: 500,
    ...extra,
  };
}

/** Sessão do perfil leitura (só `ver`): sem edição, sem upload e sem dado individualizado. */
export function sessaoLeitura(): Sessao {
  return { ...fixture<Sessao>("sessao"), perfil: "leitura", permissoes: ["ver"] };
}

/** Rotas padrão da 003 para `instalarApi`. */
export function rotas003() {
  return {
    "GET /api/perfil": { corpo: perfil() },
    "GET /api/perfil/versoes/2": { corpo: perfilVersao() },
    "GET /api/mapa": { corpo: mapa() },
    "GET /api/mapa/beneficios/zfm_ipi": { corpo: beneficio() },
    "GET /api/referencias": { corpo: painelReferencias() },
    "GET /api/referencias/cargas/12": { corpo: detalheCarga() },
    "GET /api/referencias/pendencias": { corpo: pendenciasReferencia() },
    "GET /api/referencias/tabelas/fornecedores": { corpo: registros() },
  };
}
