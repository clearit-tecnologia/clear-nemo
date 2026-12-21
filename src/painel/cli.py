"""Linha de comando `painel` (argparse)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from painel.nucleo import logs

log = logging.getLogger("painel.cli")


def _url_banco() -> str:
    url = os.environ.get("PAINEL_BANCO_URL")
    if not url:
        raise SystemExit("PAINEL_BANCO_URL não definida; o processo não sobe.")
    from painel.nucleo.config import registrar_url_banco

    registrar_url_banco(url)
    return url


def _cmd_db_migrar(args: argparse.Namespace) -> int:
    from painel.nucleo import migracoes

    aplicadas = migracoes.aplicar(_url_banco(), Path(args.diretorio))
    print(f"{len(aplicadas)} migração(ões) aplicada(s)" + (": " + ", ".join(aplicadas) if aplicadas else ""))
    return 0


def _cmd_eventos_listar(args: argparse.Namespace) -> int:
    import json

    from painel.nucleo import banco, eventos, tempo

    with banco.conectar(_url_banco()) as con:
        linhas = eventos.listar(con, tipo=args.tipo, categoria=args.categoria, limite=args.limite)
    for e in linhas:
        print(
            f"#{e['id']} {tempo.formatar(e['ocorrido_em'])} [{e['categoria']}] {e['tipo']} "
            + json.dumps(e["payload"], ensure_ascii=False)
        )
    if not linhas:
        print("Nenhum evento.")
    return 0


def _cmd_alertas_ativar(args: argparse.Namespace) -> int:
    from painel.alertas import ativacao, configuracao
    from painel.nucleo import banco, tempo

    cfg = configuracao.carregar()
    with banco.conectar(_url_banco()) as con:
        cfg.model_copy(update={"alertas_ativo": True}).conferir_listas(con)
        ignorados, abertos = ativacao.ativar(con, tempo.RelogioSistema().agora(), args.ator, args.justificativa)
    print(f"Ativação registrada. Eventos ignorados: {ignorados}. Episódios abertos: {abertos}.")
    return 0


def _cmd_alertas_sincronizar(args: argparse.Namespace) -> int:
    from painel.alertas import listas
    from painel.nucleo import banco

    with banco.conectar(_url_banco()) as con:
        listas.sincronizar(con, Path(args.config), args.ator, args.justificativa)
    print("Listas de alertas sincronizadas.")
    return 0


def _cmd_fontes_sincronizar(args: argparse.Namespace) -> int:
    from painel.coleta import catalogo
    from painel.nucleo import banco

    with banco.conectar(_url_banco()) as con:
        resumo = catalogo.sincronizar(con, Path(args.catalogo), ator=args.ator, justificativa=args.justificativa)
    for chave, codigos in resumo.items():
        if codigos:
            print(f"{chave.replace('_', ' ')}: {', '.join(codigos)}")
    return 0


def _cmd_fontes_listar(args: argparse.Namespace) -> int:
    from painel.nucleo import banco, tempo

    with banco.conectar(_url_banco()) as con:
        linhas = con.execute("SELECT * FROM coleta.fonte_vigente ORDER BY fonte_codigo").fetchall()
    for f in linhas:
        freq = f"a cada {f['intervalo']}" if f["intervalo"] else f"diária após {f['diaria_apos']:%H:%M}"
        estado = "ativa" if f["ativa"] else "inativa"
        validacao = f"validada em {tempo.formatar_data(f['validada_em'])}" if f["validada_em"] else "não validada"
        print(
            f"{f['fonte_codigo']} v{f['numero']} [{f['papel']}/{f['trilha']}/{f['tipo_coletor']}] {estado}, "
            f"{freq}, {validacao} — {f['url']}"
        )
    if not linhas:
        print("Catálogo vazio. Rode `painel fontes sincronizar`.")
    return 0


def _ambiente():
    from painel.coleta import executor
    from painel.nucleo import config
    from painel.nucleo.arquivos import Armazenamento
    from painel.nucleo.tempo import RelogioSistema

    cfg = config.carregar()
    return executor.Ambiente(
        url_banco=cfg.banco_url.get_secret_value(),
        armazenamento=Armazenamento(cfg.arquivos_dir),
        contato=cfg.contato_ua,
        relogio=RelogioSistema(),
        segredos=config.carregar_segredos_inlabs(),
    )


def _cmd_coletar(args: argparse.Namespace) -> int:
    from painel.coleta import executor

    r = executor.executar(_ambiente(), args.fonte, disparo="manual")
    if r is None:
        print(f"A fonte {args.fonte} já está em execução em outro processo.")
        return 1
    falha = f" ({r.tipo_falha})" if r.tipo_falha else ""
    print(f"{r.fonte}: {r.resultado}{falha}, {r.itens_novos} item(ns) novo(s), captura #{r.captura_id}")
    return 0 if r.resultado != "falha" else 2


def _cmd_fontes_retomar(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from painel.coleta import persistencia
    from painel.nucleo import banco

    with banco.conectar(_url_banco()) as con:
        persistencia.retomar(con, args.fonte, ator=args.ator, justificativa=args.justificativa, agora=datetime.now(UTC))
    print(f"Fonte {args.fonte} retomada; o agendador volta a coletá-la no próximo tique.")
    return 0


def _cmd_inlabs_refiltrar(args: argparse.Namespace) -> int:
    from datetime import date

    from painel.coleta import refiltragem

    r = refiltragem.refiltrar(
        _ambiente(),
        args.fonte,
        date.fromisoformat(args.desde),
        date.fromisoformat(args.ate),
        ator=args.ator,
        justificativa=args.justificativa,
    )
    print(f"{r['edicoes']} edição(ões) refiltrada(s); {r['itens_novos']} item(ns) novo(s) como linha de base.")
    return 0


def _cmd_fontes_refazer_base(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from painel.coleta import persistencia
    from painel.nucleo import banco

    with banco.conectar(_url_banco()) as con:
        persistencia.refazer_linha_de_base(
            con, args.fonte, ator=args.ator, justificativa=args.justificativa, agora=datetime.now(UTC)
        )
    print(f"A próxima coleta de {args.fonte} refaz a linha de base (sem alertas em massa).")
    return 0


def _cmd_coletor_executar(args: argparse.Namespace) -> int:
    from painel.coleta import agendador

    agendador.executar_laco(_ambiente())
    return 0


def _cmd_despachante(args: argparse.Namespace) -> int:
    from painel.alertas import despachante
    from painel.nucleo.tempo import RelogioSistema

    despachante.executar(_url_banco(), RelogioSistema())
    return 0


def _cmd_vigia_executar(args: argparse.Namespace) -> int:
    from painel.alertas import vigia
    from painel.nucleo.tempo import RelogioSistema

    vigia.executar_laco(_url_banco(), RelogioSistema())
    return 0


def _cmd_trabalhador_executar(args: argparse.Namespace) -> int:
    from painel import trabalhador
    from painel.nucleo.ia.configuracao import carregar_config_llm

    trabalhador.carregar_features()
    trabalhador.executar(_contexto_trabalho(), ia_workers=carregar_config_llm().workers)
    return 0


def _contexto_trabalho():
    from painel.classificacao.extracao.ocr import verificar_ocr_disponivel
    from painel.nucleo import banco, config, fila
    from painel.nucleo.arquivos import Armazenamento
    from painel.nucleo.ia.configuracao import carregar_config_llm, carregar_tarefas
    from painel.nucleo.ia.fabrica import criar_adaptador
    from painel.nucleo.ia.privacidade import GuardaPrivacidade
    from painel.nucleo.ia.servico import ServicoIA
    from painel.nucleo.tempo import RelogioSistema

    cfg = config.carregar()
    url = cfg.banco_url.get_secret_value()
    relogio = RelogioSistema()
    armazenamento = Armazenamento(cfg.arquivos_dir)
    limites = _limites_pdf(cfg.ambiente)
    verificar_ocr_disponivel(limites)  # D002-03: OCR ligado sem tesseract/por = não sobe (falhar alto)
    servico_ia = ServicoIA(
        criar_adaptador(carregar_config_llm(), cfg.ambiente),
        lambda: banco.conectar(url),
        armazenamento,
        relogio,
        carregar_tarefas(),
        GuardaPrivacidade(),
    )
    servico_ia.registrar_artefatos()
    return fila.ContextoTrabalho(
        url_banco=url,
        relogio=relogio,
        servicos={
            "armazenamento": armazenamento,
            "config": cfg,
            "ia": servico_ia,
            "limites_pdf": limites,
            "perfil": _leitor_perfil(url),
            # 004: perfil completo (temas, exclusões, trilha), resumo agregado (P4) e regras do filtro
            "perfil_vigente": _leitor_perfil_vigente(url),
            "resumo_referencia": _resumo_referencia(cfg.ambiente),
            "relevancia_config": _config_relevancia(),  # arquivo inválido: ConfiguracaoInvalida, não sobe
        },
    )


def _limites_pdf(ambiente: str):
    """`LimitesPdf` do trabalhador conforme `PAINEL_OCR` (`ligado`, padrão, ou `desligado`).

    `desligado` só vale em dev/demo (VM sem Tesseract): o PDF sem camada de texto vira `texto_nao_extraivel`.
    Em homologação/produção, ou valor desconhecido, `ConfiguracaoInvalida` (falhar alto).
    """
    from painel.classificacao.extracao.pdf import LimitesPdf
    from painel.nucleo.config import ConfiguracaoInvalida

    valor = os.environ.get("PAINEL_OCR", "ligado").strip().lower() or "ligado"
    if valor == "ligado":
        return LimitesPdf()
    if valor != "desligado":
        raise ConfiguracaoInvalida(f"PAINEL_OCR inválido ({valor!r}); use 'ligado' ou 'desligado'")
    if ambiente not in ("dev", "demo"):
        raise ConfiguracaoInvalida(f"PAINEL_OCR=desligado só é aceito em dev ou demo (ambiente: {ambiente})")
    log.warning("OCR desligado por PAINEL_OCR; PDF sem camada de texto fica sem texto", extra={"ambiente": ambiente})
    return LimitesPdf(ocr_ligado=False)


def _leitor_perfil(url: str):
    """Serviço `perfil` do trabalhador, lido a cada tarefa: uma nova versão do perfil vale no trabalho seguinte
    (CA003-03), sem reiniciar.

    - Sem perfil gravado: adia sem consumir tentativa (a semente resolve).
    - Perfil gravado corrompido (validação ou SHA-256): esperar não resolve, então o trabalho falha de vez
      (`FalhaDefinitiva`, sem novas tentativas) e o log ERROR deixa o problema visível. Corrigir exige gravar
      uma nova versão do perfil; os trabalhos que falharam ficam em `painel fila listar --estado falhou`.
    """
    from painel.nucleo import banco, fila
    from painel.referencia.perfil import LeitorPerfil, PerfilAusente, PerfilCorrompido

    def perfil_vigente():
        try:
            with banco.conectar(url) as con:
                return LeitorPerfil().vigente(con).para_regras()
        except PerfilAusente:
            raise fila.Adiar("perfil_ausente", "rode `painel referencia semear`", segundos=3600) from None
        except PerfilCorrompido as erro:
            log.error(
                "Perfil Fiscal gravado está corrompido; o trabalho falha sem nova tentativa",
                extra={"erro": type(erro).__name__, "detalhe": str(erro)},
            )
            raise fila.FalhaDefinitiva("perfil_corrompido", str(erro)) from None

    return perfil_vigente


def _config_relevancia():
    from painel.relevancia import config as rconfig

    return rconfig.carregar()


def _leitor_perfil_vigente(url: str):
    """Serviço `perfil_vigente` (004): o `PerfilVigente` inteiro, com o mesmo tratamento de ausente/corrompido."""
    from painel.nucleo import banco, fila
    from painel.referencia.perfil import LeitorPerfil, PerfilAusente, PerfilCorrompido

    def perfil_vigente():
        try:
            with banco.conectar(url) as con:
                return LeitorPerfil().vigente(con)
        except PerfilAusente:
            raise fila.Adiar("perfil_ausente", "rode `painel referencia semear`", segundos=3600) from None
        except PerfilCorrompido as erro:
            log.error(
                "Perfil Fiscal gravado está corrompido; o trabalho falha sem nova tentativa",
                extra={"erro": type(erro).__name__, "detalhe": str(erro)},
            )
            raise fila.FalhaDefinitiva("perfil_corrompido", str(erro)) from None

    return perfil_vigente


def _resumo_referencia(ambiente: str):
    """Serviço `resumo_referencia(con) -> str` (004): só o resumo agregado das tabelas de referência (P4)."""
    from painel.referencia import resumo
    from painel.referencia.fontes import criar_fonte

    fonte = criar_fonte(ambiente=ambiente)
    k = resumo.k_minimo_configurado()  # k < 3 ou inválido: ConfiguracaoInvalida, não sobe

    def resumo_texto(con) -> str:
        return resumo.resumo_agregado(con, fonte, k_minimo=k).como_texto()

    return resumo_texto


def _cmd_relevancia_reavaliar(args: argparse.Namespace) -> int:
    from datetime import date

    from painel.nucleo import banco, tempo
    from painel.relevancia import reavaliacao

    dia = date.fromisoformat(args.dia) if args.dia else tempo.hoje_local(tempo.RelogioSistema())
    with banco.conectar(_url_banco()) as con, con.transaction():
        r = reavaliacao.reavaliar_prazos(con, dia)
    print(
        f"Reavaliação de {dia:%d/%m/%Y}: {r.candidatos} candidato(s), {r.novas} nova(s) versão(ões), "
        f"{r.elevadas} elevada(s), {r.sinalizadas} sinalizada(s)."
    )
    return 0


def _cmd_relevancia_manchetes(args: argparse.Namespace) -> int:
    """Enfileira manchete e impacto pela IA (fila `ia`) para itens `alta`/`media` sem manchete da classificação
    vigente. Não muda relevância; o trabalhador processa a fila (PRESUMIDO(fis-d004-manchete-ia)).
    `--refazer-vazias`: também os que só têm tentativa do lote sem manchete, feita com prompt anterior ao vigente
    (uma vez por versão do prompt; nada é apagado: a linha nova passa a valer)."""
    from painel.nucleo import banco, tempo
    from painel.nucleo.ia.configuracao import carregar_tarefas
    from painel.relevancia import consumidor
    from painel.relevancia import manchete as rmanchete

    agora = tempo.RelogioSistema().agora()
    cfg_ia = carregar_tarefas().tarefa(rmanchete.TAREFA)
    with banco.conectar(_url_banco()) as con, con.transaction():
        n = consumidor.enfileirar_manchetes_pendentes(
            con, agora=agora, cfg_ia=cfg_ia, limite=args.limite, chave_extra=f":{agora:%Y%m%dT%H%M%S}",
            refazer_vazias=args.refazer_vazias,
        )  # fmt: skip
    extra = f" (inclui vazias de prompt anterior à v{cfg_ia.prompt.versao})" if args.refazer_vazias else ""
    print(f"{n} trabalho(s) de manchete enfileirado(s) na fila `ia`{extra}.")
    return 0


def _cmd_demo_semear(args: argparse.Namespace) -> int:
    from painel import demo
    from painel.nucleo import banco, tempo

    etapas = [e.strip() for e in args.etapas.split(",") if e.strip()] if args.etapas else None
    with banco.conectar(_url_banco(), autocommit=True) as con:  # só dev/demo; tudo numa transação
        feito = demo.semear(con, etapas, tempo.hoje_local(tempo.RelogioSistema()), armazenamento=_armazenamento())
    for etapa, resumo_etapa in feito.items():
        print(f"Etapa {etapa}: {resumo_etapa}")
    return 0


def _cmd_dev_semear(args: argparse.Namespace) -> int:
    """Volume de referência fictício (spec 008, T10; CA008-16). Só dev/demo; idempotente."""
    from datetime import date

    from painel.dev import volume
    from painel.nucleo import banco, tempo

    hoje = date.fromisoformat(args.hoje) if args.hoje else tempo.hoje_local(tempo.RelogioSistema())
    p = volume.ParametrosVolume(args.meses, args.oficiais_por_dia, args.complementares_por_dia)
    with banco.conectar(_url_banco(), autocommit=True) as con:  # a transação fica dentro de volume.semear
        r = volume.semear(con, hoje, p)
    if r.get("ja_semeado"):
        print(f"Volume já semeado neste banco ({r['itens']} itens, {r['diagnosticos']} diagnósticos); nada gravado.")
    else:
        print(
            f"Volume de {r['desde']} a {r['ate']}: {r['itens']} itens ({r['oficiais']} oficiais, "
            f"{r['complementares']} complementares), {r['diagnosticos']} diagnósticos, {r['decisoes']} decisões, "
            f"{r['acoes']} ações, {r['vigencias']} vigências."
        )
    if not r["analisado"]:
        print(
            f"atenção: sem o papel {volume.PAPEL_DONO}, o ANALYZE não rodou. Rode-o como dono das tabelas (ou espere "
            "o autovacuum) antes de medir: sem estatísticas a medição sai falsa.",
            file=sys.stderr,
        )
    return 0


def _cmd_dev_medir(args: argparse.Namespace) -> int:
    """Mede o dashboard (CA008-16). Senha: PAINEL_MEDIR_SENHA ou pergunta sem eco. Sai 1 se o CA não for atendido."""
    import getpass
    import json

    from painel.dev import medicao

    senha = os.environ.get("PAINEL_MEDIR_SENHA") or getpass.getpass(f"Senha de {args.usuario}: ")
    r = medicao.medir(args.url, args.usuario, senha, args.vezes, navegador=not args.sem_navegador)
    print(medicao.texto(r))
    if args.saida:
        Path(args.saida).write_text(json.dumps(r.como_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Resultado gravado em {args.saida}")
    return 1 if r.ca008_16 == "não atende" else 0


def _cmd_fila_listar(args: argparse.Namespace) -> int:
    from painel.nucleo import banco, tempo

    with banco.conectar(_url_banco()) as con:
        linhas = con.execute(
            """SELECT id, fila, tipo, estado, prioridade, tentativas, max_tentativas, disponivel_em, ultima_causa
               FROM nucleo.trabalho WHERE (%(e)s::text IS NULL OR estado = %(e)s)
               ORDER BY fila, prioridade, disponivel_em, id LIMIT %(l)s""",
            {"e": args.estado, "l": args.limite},
        ).fetchall()
    for r in linhas:
        causa = f" [{r['ultima_causa']}]" if r["ultima_causa"] else ""
        print(
            f"#{r['id']} {r['fila']:<6} p{r['prioridade']:<3} {r['estado']:<11} {r['tipo']} "
            f"{r['tentativas']}/{r['max_tentativas']} disponível {tempo.formatar(r['disponivel_em'])}{causa}"
        )
    if not linhas:
        print("Fila vazia.")
    return 0


def _cmd_classificacao_revisao(args: argparse.Namespace) -> int:
    from painel.nucleo import banco

    with banco.conectar(_url_banco()) as con:
        linhas = con.execute(
            "SELECT * FROM classificacao.fila_revisao ORDER BY linha_de_base, motivo, titulo LIMIT %s", (args.limite,)
        ).fetchall()
    for r in linhas:
        base = " [linha de base]" if r["linha_de_base"] else ""
        print(f"{r['item_id']}  {r['motivo']:<26}{base}  {r['titulo'][:100]}")
    if not linhas:
        print("Fila de revisão vazia.")
    return 0


def _cmd_classificacao_corrigir(args: argparse.Namespace) -> int:
    from datetime import date

    from painel.classificacao import correcao
    from painel.nucleo import banco, config
    from painel.nucleo.arquivos import Armazenamento

    cfg = config.carregar()
    datas = []
    if args.data:
        if not args.trecho:
            raise SystemExit("--trecho é obrigatório ao informar --data (D002-15)")
        datas.append(
            correcao.DataInformada(args.tipo_data, date.fromisoformat(args.data), args.trecho, args.observacao)
        )
    with banco.conectar(cfg.banco_url.get_secret_value()) as con:
        _, numero = correcao.corrigir(
            con,
            Armazenamento(cfg.arquivos_dir),
            args.item,
            ator=args.ator,
            justificativa=args.justificativa,
            datas=datas,
            tipo=args.tipo,
            tipo_detalhe=args.tipo_detalhe,
            tributos=args.tributos.split(",") if args.tributos is not None else None,
            temas=args.temas.split(",") if args.temas is not None else None,
        )
    print(f"Classificação nº {numero} criada (origem humano); a anterior foi preservada.")
    return 0


def _armazenamento():
    from painel.nucleo import config
    from painel.nucleo.arquivos import Armazenamento

    return Armazenamento(config.carregar().arquivos_dir)


def _cmd_referencia_semear(args: argparse.Namespace) -> int:
    from painel.nucleo import banco, config
    from painel.referencia import semente

    producao = config.carregar_ambiente() == "producao"  # ausente ou inválido: ConfiguracaoInvalida (falha fechada)
    with banco.conectar(_url_banco()) as con:
        feito = semente.semear(con, producao=producao, raiz=Path(args.raiz))
    print("Semente: " + ", ".join(f"{k}: {v}" for k, v in feito.items()))
    return 0


def _cmd_perfil_mostrar(args: argparse.Namespace) -> int:
    from painel.nucleo import banco
    from painel.referencia.perfil import LeitorPerfil

    with banco.conectar(_url_banco()) as con:
        p = LeitorPerfil().vigente(con)
    aprovado = "aprovado pelo fiscal" if p.aprovado_pelo_fiscal else "RASCUNHO: palavras-chave sem aprovação do fiscal"
    print(f"Perfil Fiscal versão {p.numero} ({p.versao}) — {aprovado}")
    print(f"Temas ativos: {', '.join(sorted(p.temas))}")
    print(f"Exclusões: {', '.join(sorted(p.exclusoes))}")
    print(f"Trilha Zona Franca: {', '.join(p.termos_zona_franca)}")
    return 0


def _cmd_perfil_exportar(args: argparse.Namespace) -> int:
    import yaml

    from painel.nucleo import banco
    from painel.referencia import perfil

    with banco.conectar(_url_banco()) as con:
        doc = perfil.documento(con, args.numero)
    print(yaml.safe_dump(doc.model_dump(mode="json"), allow_unicode=True, sort_keys=False))
    return 0


def _cmd_perfil_editar(args: argparse.Namespace) -> int:
    import yaml

    from painel.nucleo import banco
    from painel.referencia import perfil

    documento = yaml.safe_load(Path(args.arquivo).read_text(encoding="utf-8"))
    with banco.conectar(_url_banco()) as con:
        numero = perfil.nova_versao(
            con, documento, numero_base=args.numero_base, ator=args.ator, justificativa=args.justificativa
        )
    print(f"Perfil Fiscal versão {numero} gravada.")
    return 0


def _cmd_mapa_listar(args: argparse.Namespace) -> int:
    from painel.nucleo import banco
    from painel.referencia import mapa

    with banco.conectar(_url_banco()) as con:
        m = mapa.mapa_vigente(con)
        pendentes = con.execute("SELECT * FROM referencia.sugestao_pendente ORDER BY criado_em").fetchall()
    print(f"Mapa de Benefícios — revisão {m.revisao}")
    for b in m.beneficios:
        subst = f" -> {b.substituido_por}" if b.substituido_por else ""
        print(f"  {b.codigo:<34} {b.status:<12}{subst}  {b.tributo} · {', '.join(b.regiao)} · {b.base_legal}")
    for s in pendentes:
        print(f"  sugestão pendente {s['id']}: {s['beneficio_codigo']} -> {s['status_sugerido']}")
    return 0


def _cmd_mapa_status(args: argparse.Namespace) -> int:
    from uuid import UUID

    from painel.nucleo import banco
    from painel.referencia import mapa

    with banco.conectar(_url_banco()) as con:
        revisao = mapa.mudar_status(
            con,
            _armazenamento(),
            codigo=args.codigo,
            status=args.status,
            ator=args.ator,
            justificativa=args.justificativa,
            evidencia_item_id=UUID(args.item) if args.item else None,
            evidencia_trecho=args.trecho,
            substituido_por=args.substituido_por,
            base_legal=args.base_legal,
            sugestao_id=UUID(args.sugestao) if args.sugestao else None,
        )
    print(f"Mapa atualizado: revisão {revisao}.")
    return 0


def _cmd_mapa_decidir(args: argparse.Namespace) -> int:
    from uuid import UUID

    from painel.nucleo import banco
    from painel.referencia import mapa

    with banco.conectar(_url_banco()) as con:
        mapa.decidir_sugestao(
            con,
            _armazenamento(),
            sugestao_id=UUID(args.sugestao),
            decisao=args.decisao,
            ator=args.ator,
            justificativa=args.justificativa,
            evidencia_item_id=UUID(args.item) if args.item else None,
            evidencia_trecho=args.trecho,
            substituido_por=args.substituido_por,
            base_legal=args.base_legal,
        )
    print("Sugestão decidida.")
    return 0


def _conferir_arquivo(caminho: Path, limite: int) -> None:
    """Só arquivo regular e até `limite` bytes, pelo `stat`, sem abrir (abrir um FIFO bloquearia)."""
    import stat

    from painel.referencia.cargas import CargaInvalida

    info = os.stat(caminho)  # FileNotFoundError é erro de uso
    if not stat.S_ISREG(info.st_mode):
        raise CargaInvalida("O caminho informado não é um arquivo regular.")
    if info.st_size > limite:
        raise CargaInvalida(f"O arquivo tem {info.st_size} bytes; o limite é {limite} bytes.")


def _ler_arquivo_limitado(caminho: Path, limite: int) -> bytes:
    """Lê no máximo `limite` + 1 bytes de um arquivo regular; recusa se passar do limite (mesmo que tenha crescido
    depois do `stat`). O descritor é conferido de novo com `fstat` (o caminho pode ter sido trocado)."""
    import stat

    from painel.referencia.cargas import CargaInvalida

    _conferir_arquivo(caminho, limite)
    fd = os.open(caminho, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0))
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise CargaInvalida("O caminho informado não é um arquivo regular.")
        if info.st_size > limite:
            raise CargaInvalida(f"O arquivo tem {info.st_size} bytes; o limite é {limite} bytes.")
        partes: list[bytes] = []
        faltam = limite + 1
        while faltam > 0:
            bloco = os.read(fd, min(faltam, 1 << 20))
            if not bloco:
                break
            partes.append(bloco)
            faltam -= len(bloco)
    finally:
        os.close(fd)
    conteudo = b"".join(partes)
    if len(conteudo) > limite:
        raise CargaInvalida(f"O arquivo cresceu durante a leitura; o limite é {limite} bytes.")
    return conteudo


def _cmd_referencia_carregar(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from painel.nucleo import banco
    from painel.referencia import cargas, csv_contrato

    caminho = Path(args.arquivo)
    limite = csv_contrato.MAX_BYTES_PADRAO  # o mesmo limite do serviço (acima dele a carga seria rejeitada)
    _conferir_arquivo(caminho, limite)  # tipo e tamanho antes de conectar e de ler
    with banco.conectar(_url_banco()) as con:
        # a mesma autorização que `cargas.carregar` faz (função única): recusa auditada antes de ler o arquivo;
        # para administradora, a segunda chamada dentro do serviço não grava nada
        cargas.autorizar_carga(con, args.ator)
        conteudo = _ler_arquivo_limitado(caminho, limite)
        carga_id = cargas.carregar(
            con,
            _armazenamento(),
            tabela=args.tabela,
            conteudo=conteudo,
            nome_arquivo=caminho.name,
            ator=args.ator,
            agora=datetime.now(UTC),
        )
        c = next(x for x in cargas.listar(con, args.tabela) if x["id"] == carga_id)
        erros = cargas.erros(con, carga_id)
    print(
        f"Carga #{carga_id} ({args.tabela}): {c['resultado']} — {c['aceitas']} aceita(s), {c['rejeitadas']} "
        f"rejeitada(s), {c['pendencias']} pendência(s)."
    )
    if c.get("motivo_rejeicao"):
        print(f"Motivo: {c['motivo_rejeicao']}")
    for e in erros[:50]:
        print(f"  linha {e['linha']}: {e['coluna'] or '-'} — {e['mensagem']}")
    comp = c.get("comparacao") or {}
    if comp:
        print("Comparação com a vigente: " + ", ".join(f"{k}: {v}" for k, v in comp.items() if not isinstance(v, dict)))
    if c["resultado"] == "aguardando_aprovacao":
        print("Aguardando aprovação de uma administradora: `painel referencia decidir <id> aprovada|recusada ...`")
    return 0


def _cmd_referencia_cargas(args: argparse.Namespace) -> int:
    from painel.nucleo import banco, tempo
    from painel.referencia import cargas

    with banco.conectar(_url_banco()) as con:
        linhas = cargas.listar(con, args.tabela)
    for c in linhas:
        estado = c.get("decisao") or c["resultado"]
        print(
            f"#{c['id']} {c['tabela']:<18} nº{c['numero']} {tempo.formatar(c['criado_em'])} {estado:<22} "
            f"aceitas {c['aceitas']}, rejeitadas {c['rejeitadas']} — {c['autor']}"
        )
    if not linhas:
        print("Nenhuma carga.")
    return 0


def _cmd_referencia_decidir(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from painel.nucleo import banco
    from painel.referencia import cargas

    with banco.conectar(_url_banco()) as con:
        cargas.decidir(
            con,
            carga_id=args.carga,
            decisao=args.decisao,
            ator=args.ator,
            justificativa=args.justificativa,
            remover_ausentes=args.remover_ausentes,
            confirmar_queda=args.confirmar_queda,
            agora=datetime.now(UTC),
        )
    print(f"Carga #{args.carga} {args.decisao}.")
    return 0


def _cmd_referencia_pendencias(args: argparse.Namespace) -> int:
    from painel.nucleo import banco, config
    from painel.referencia import pendencias
    from painel.referencia.fontes import criar_fonte

    fonte = criar_fonte(ambiente=config.carregar_ambiente())
    with banco.conectar(_url_banco()) as con:
        lista = pendencias.pendencias(con, fonte)
    for pd in lista:
        print(f"{pd.tipo}: {pd.descricao}" if hasattr(pd, "descricao") else str(pd))
    print(f"{len(lista)} pendência(s).")
    return 0


def _cmd_referencia_resumo(args: argparse.Namespace) -> int:
    from painel.nucleo import banco, config
    from painel.referencia import resumo
    from painel.referencia.fontes import criar_fonte

    k = resumo.k_minimo_configurado()  # k < 3 ou inválido: ConfiguracaoInvalida
    fonte = criar_fonte(ambiente=config.carregar_ambiente())
    with banco.conectar(_url_banco()) as con:
        r = resumo.resumo_agregado(con, fonte, k_minimo=k)
    print(r.como_texto())
    return 0


def _cmd_saude_batimento(args: argparse.Namespace) -> int:
    """Healthcheck do Compose: 0 se o processo bateu há menos de 10 min."""
    from datetime import UTC, datetime

    from painel.coleta.vigilancia import LIMITE_BATIMENTO
    from painel.nucleo import banco, batimento

    with banco.conectar(_url_banco()) as con:
        if args.processo == "despachante":
            from painel.alertas.vigia import ultimo_despachante

            ultimo = ultimo_despachante(con)
        else:
            ultimo = batimento.ultimo(con, args.processo)
    ok = ultimo is not None and datetime.now(UTC) - ultimo <= LIMITE_BATIMENTO
    print(f"{args.processo}: {'ok' if ok else 'sem batimento recente'}")
    return 0 if ok else 1


def _cmd_fontes_saude(args: argparse.Namespace) -> int:
    from painel.nucleo import banco, tempo

    with banco.conectar(_url_banco()) as con:
        linhas = con.execute("SELECT * FROM coleta.fonte_saude ORDER BY estado <> 'com_falha', codigo").fetchall()
        geral = con.execute("SELECT * FROM coleta.ultima_atualizacao").fetchone()
    print(
        f"Atualizado em {tempo.formatar(geral['atualizado_em'])} (horário de São Paulo)"
        + (f" — {geral['fontes_com_falha']} fonte(s) com falha" if geral["ha_fonte_com_falha"] else "")
    )
    for s in linhas:
        falha = f" [{s['tipo_falha_atual']}, {s['falhas_consecutivas']} seguida(s)]" if s["tipo_falha_atual"] else ""
        print(f"{s['estado']:<15} {s['codigo']:<35} último sucesso {tempo.formatar(s['ultimo_sucesso_em'])}{falha}")
    return 0


def _cmd_web_executar(args: argparse.Namespace) -> int:
    """Processo web (spec 010, fase A): uvicorn com 1 worker (o limite de tentativas de entrada fica em memória)."""
    import uvicorn

    from painel.web import config as config_web
    from painel.web.app import criar_app

    app = criar_app(config_web.carregar())  # configuração inválida: ConfiguracaoInvalida, não sobe
    log.info("web iniciando", extra={"host": args.host, "porta": args.porta})
    # log_config=None: o uvicorn usa o log JSON já configurado (com filtro de segredos)
    # timeout_graceful_shutdown: fluxos do chatbot abertos no encerramento são cortados em 5 s e as perguntas ficam
    # registradas como canceladas por `encerramento` (a fila em memória não sobrevive ao processo).
    uvicorn.run(app, host=args.host, port=args.porta, workers=1, log_config=None, server_header=False,
                proxy_headers=False, timeout_graceful_shutdown=5)  # fmt: skip
    return 0


def _cmd_web_senha(args: argparse.Namespace) -> int:
    """Gera o hash de uma senha para PAINEL_LOGIN_TESTE_CONTAS. A senha é lida sem eco e nunca é exibida."""
    import getpass

    from painel.acesso import senha

    primeira = getpass.getpass("Senha: ")
    if len(primeira) < 12:
        print("erro: use ao menos 12 caracteres", file=sys.stderr)
        return 2
    if getpass.getpass("Repita a senha: ") != primeira:
        print("erro: as senhas não conferem", file=sys.stderr)
        return 2
    print(senha.gerar(primeira))
    return 0


def _cmd_web_exportar_contrato(args: argparse.Namespace) -> int:
    """Grava o OpenAPI da API JSON (`/api/*`). Só aqui o OpenAPI é gerado: o app não expõe `/openapi.json`."""
    from painel.web.api import contrato

    destino = contrato.exportar(Path(args.saida))
    print(f"Contrato da API gravado em {destino}")
    return 0


def _cmd_ia_verificar(args: argparse.Namespace) -> int:
    """Saúde da IA, em duas partes: o chatbot (007, `PAINEL_CHAT_LLM_*` + embeddings `PAINEL_EMBED_*`) e o lote
    (002/004/005, `PAINEL_LLM_*`). Saída 1 se alguma falhar. Só lê configuração e consulta os servidores; não grava
    nada. Para cada serviço: só esquema, host e porta, modelo, revisão, ok/erro e latência (nunca a chave). O lote faz
    ainda uma chamada mínima com `response_format` json_schema e valida a resposta (detecta `drop_params`)."""
    import time

    from painel.chatbot import embeddings, servidor_ia
    from painel.nucleo import config
    from painel.nucleo.config import ConfiguracaoInvalida
    from painel.nucleo.ia import fabrica, sonda
    from painel.nucleo.ia.configuracao import carregar_config_llm

    def estado(ok: bool, motivo: str | None, ms: int) -> str:
        texto = ("ok" + (f" ({motivo})" if motivo else "")) if ok else f"FALHA: {motivo}"
        return f"{texto}; latência {ms} ms"

    def saude(alvo) -> tuple[bool, str]:
        t0 = time.monotonic()
        s = alvo.saude()
        return s.ok, estado(s.ok, s.motivo, int((time.monotonic() - t0) * 1000))

    def identificacao(url: str | None, modelo: str | None, revisao: str | None) -> str:
        extra = f", revisão {revisao}" if revisao else ""
        return f"{servidor_ia.descrever_url(url)} (modelo {modelo}{extra})"

    def fechar(alvo) -> None:
        metodo = getattr(alvo, "fechar", None)
        if callable(metodo):
            metodo()

    ambiente = config.carregar_ambiente()
    ok = True
    print("== Chatbot (PAINEL_CHAT_LLM_*, PAINEL_EMBED_*) ==")
    adaptador, _cfg_chat = servidor_ia.criar_adaptador(ambiente)
    try:
        if adaptador is None:
            print("LLM: gerador extrativo da demonstração (sem servidor de IA).")
        else:
            bom, texto = saude(adaptador)
            print(f"LLM {identificacao(adaptador.url, adaptador.modelo, adaptador.revisao)}: {texto}")
            ok = ok and bom
    finally:
        fechar(adaptador)
    embedder = embeddings.carregar(ambiente=ambiente)
    try:
        if embedder is None:
            # PRESUMIDO(ti-d007-embed-pendente): sem embeddings, a busca é só textual
            print("Embeddings: desligados (PAINEL_EMBED_ADAPTADOR=nenhum); a busca do chatbot é só textual.")
        elif isinstance(embedder, embeddings.EmbedderLocal):
            bom, texto = saude(embedder)
            print(f"Embeddings {identificacao(embedder.url, embedder.modelo, embedder.revisao)}: {texto}")
            ok = ok and bom
        else:
            print(f"Embeddings: {embedder.nome} (demonstração, dimensão {embedder.dimensao}).")
    finally:
        fechar(embedder)

    print("== Lote: diagnóstico e classificação (PAINEL_LLM_*) ==")
    try:
        lote = fabrica.criar_adaptador(carregar_config_llm(), ambiente)
    except ConfiguracaoInvalida as erro:
        print(f"LLM do lote: FALHA: {erro}")
        return 1
    try:
        url = getattr(lote, "url", None)
        if url:
            revisao = getattr(lote, "revisao", None)
            sha = getattr(lote, "modelo_sha256", None)
            if not revisao and sha:
                revisao = f"SHA-256 {sha[:12]}…"
            alvo = f" {identificacao(url, getattr(lote, 'modelo', None), revisao)}"
        else:
            alvo = ""
        bom, texto = saude(lote)
        print(f"LLM do lote ({lote.nome}){alvo}: {texto}")
        ok = ok and bom
        if bom and lote.nome == "local":  # só o servidor próprio/gateway (nunca o `externo` pago nem o `fixo`)
            r = sonda.saida_estruturada(lote)
            print(f"Saída estruturada do lote (json_schema): {estado(r.ok, r.motivo, r.latencia_ms)}")
            ok = ok and r.ok
    finally:
        fechar(lote)
    return 0 if ok else 1


def _cmd_classificacao_reprocessar_capitulos(args: argparse.Namespace) -> int:
    from painel.classificacao import tarefas
    from painel.nucleo import banco, tempo

    with banco.conectar(_url_banco()) as con:
        resumo = tarefas.reprocessar_capitulos(
            con,
            ator=args.ator,
            justificativa=args.justificativa,
            agora=tempo.RelogioSistema().agora(),
            fonte=args.fonte,
        )
    for r in resumo:
        print(
            f"Versão {r['numero']} (documento_versao {r['documento_versao_id']}): {r['capitulos_pendentes']} "
            f"capítulo(s) sem extração; {r['trabalhos_novos']} trabalho(s) novo(s)."
        )
    if not resumo:
        print("Nenhum texto compilado por capítulo coletado.")
    return 0


def _cmd_classificacao_reextrair_html(args: argparse.Namespace) -> int:
    from painel.classificacao import tarefas
    from painel.classificacao.extracao import documento
    from painel.nucleo import banco, tempo

    with banco.conectar(_url_banco()) as con:
        resumo = tarefas.reextrair_documentos_html(
            con,
            ator=args.ator,
            justificativa=args.justificativa,
            agora=tempo.RelogioSistema().agora(),
            fontes=args.fonte or None,
            simular=args.simular,
        )
    for r in resumo:
        situacao = "simulado" if args.simular else ("enfileirado" if r["trabalho_novo"] else "já na fila")
        print(f"documento_versao {r['documento_versao_id']} ({situacao}): {r['titulo']} <{r['url']}>")
    print(
        f"{len(resumo)} documento(s) HTML com extração anterior a {documento.VERSAO}"
        + ("" if args.simular else f"; {sum(r['trabalho_novo'] for r in resumo)} trabalho(s) novo(s)")
        + "."
    )
    return 0


def _cmd_chatbot_revetorizar(args: argparse.Namespace) -> int:
    """Enfileira `chatbot.vetorizar` para os trechos sem vetor na geração atual (troca do modelo de embeddings).
    Idempotente: a chave inclui a geração."""
    from painel import chatbot
    from painel.chatbot import embeddings, indice
    from painel.chatbot.consumidor import PRIORIDADE
    from painel.nucleo import banco, config, fila, tempo

    ambiente = config.carregar_ambiente()
    cfg = chatbot.carregar()
    embedder = embeddings.carregar(ambiente=ambiente)
    if embedder is None:
        print("Embeddings desligados (PAINEL_EMBED_ADAPTADOR=nenhum): nada a vetorizar.")
        return 0
    agora = tempo.RelogioSistema().agora()
    novos = 0
    with banco.conectar(_url_banco()) as con, con.transaction():
        g = embeddings.geracao(con, embedder, cfg.fatiador.versao)
        pendentes = indice.pendentes_vetorizacao(con, cfg, embedder)
        for origem, ref in pendentes:
            criado = fila.enfileirar(con, fila="geral", tipo="chatbot.vetorizar",
                                     chave=f"chatbot:vet:{origem}:{ref}:g{g}", payload={"origem": origem, "id": ref},
                                     prioridade=PRIORIDADE, agora=agora)  # fmt: skip
            novos += criado is not None
    print(f"Geração {g} ({embedder.modelo}): {len(pendentes)} origem(ns) sem vetor; {novos} trabalho(s) novo(s).")
    return 0


def construir_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="painel", description="Painel Tributário ClearIT")
    sub = p.add_subparsers(dest="comando", required=True)

    alertas = sub.add_parser("alertas", help="alertas do painel").add_subparsers(dest="acao", required=True)
    ativar = alertas.add_parser("ativar")
    ativar.add_argument("--ator", default=os.environ.get("USER", "cli"))
    ativar.add_argument("--justificativa", required=True)
    ativar.set_defaults(func=_cmd_alertas_ativar)
    sincronizar = alertas.add_parser("sincronizar")
    sincronizar.add_argument("--config", default="config/alertas.yaml")
    sincronizar.add_argument("--ator", default=os.environ.get("USER", "cli"))
    sincronizar.add_argument("--justificativa", required=True)
    sincronizar.set_defaults(func=_cmd_alertas_sincronizar)

    db = sub.add_parser("db", help="banco de dados").add_subparsers(dest="acao", required=True)
    migrar = db.add_parser("migrar", help="aplica as migrações pendentes")
    migrar.add_argument("--diretorio", default=os.environ.get("PAINEL_MIGRACOES_DIR", "migracoes"))
    migrar.set_defaults(func=_cmd_db_migrar)

    fontes = sub.add_parser("fontes", help="catálogo de fontes").add_subparsers(dest="acao", required=True)
    sinc = fontes.add_parser("sincronizar", help="aplica config/fontes.yaml (nova versão só do que mudou)")
    sinc.add_argument("--catalogo", default=os.environ.get("PAINEL_CATALOGO", "config/fontes.yaml"))
    sinc.add_argument("--ator", required=True, help="quem está aplicando (vai para a auditoria)")
    sinc.add_argument("--justificativa", required=True)
    sinc.set_defaults(func=_cmd_fontes_sincronizar)
    fontes.add_parser("listar", help="lista a versão vigente de cada fonte").set_defaults(func=_cmd_fontes_listar)
    fontes.add_parser("saude", help="estado de cada fonte e última atualização").set_defaults(func=_cmd_fontes_saude)
    rb = fontes.add_parser("refazer-linha-de-base", help="próxima coleta vira linha de base (D001-14)")
    rb.add_argument("fonte")
    rb.add_argument("--ator", required=True)
    rb.add_argument("--justificativa", required=True)
    rb.set_defaults(func=_cmd_fontes_refazer_base)
    ret = fontes.add_parser("retomar", help="retoma fonte suspensa por bloqueio (D001-17)")
    ret.add_argument("fonte")
    ret.add_argument("--ator", required=True)
    ret.add_argument("--justificativa", required=True)
    ret.set_defaults(func=_cmd_fontes_retomar)

    coletar = sub.add_parser("coletar", help="executa uma fonte agora (disparo manual)")
    coletar.add_argument("fonte")
    coletar.set_defaults(func=_cmd_coletar)

    inl = sub.add_parser("inlabs", help="DOU via INLABS").add_subparsers(dest="acao", required=True)
    rf = inl.add_parser("refiltrar", help="reaplica o filtro de termos a edições arquivadas (D001-15)")
    rf.add_argument("--fonte", default="dou-inlabs")
    rf.add_argument("--desde", required=True, help="aaaa-mm-dd")
    rf.add_argument("--ate", required=True, help="aaaa-mm-dd")
    rf.add_argument("--ator", required=True)
    rf.add_argument("--justificativa", required=True)
    rf.set_defaults(func=_cmd_inlabs_refiltrar)

    coletor = sub.add_parser("coletor", help="processo coletor").add_subparsers(dest="acao", required=True)
    coletor.add_parser("executar", help="agendador em processo").set_defaults(func=_cmd_coletor_executar)

    desp = sub.add_parser("despachante", help="processo de alertas").add_subparsers(dest="acao", required=True)
    desp.add_parser("executar").set_defaults(func=_cmd_despachante)

    vig = sub.add_parser("vigia", help="processo vigia").add_subparsers(dest="acao", required=True)
    vig.add_parser("executar", help="regra das 24 h e batimentos").set_defaults(func=_cmd_vigia_executar)

    trab = sub.add_parser("trabalhador", help="processo trabalhador").add_subparsers(dest="acao", required=True)
    trab.add_parser("executar", help="consumidor de eventos e filas geral e ia").set_defaults(
        func=_cmd_trabalhador_executar
    )

    fl = sub.add_parser("fila", help="fila de trabalho").add_subparsers(dest="acao", required=True)
    fl_listar = fl.add_parser("listar", help="lista trabalhos")
    fl_listar.add_argument("--estado", choices=["pendente", "em_execucao", "concluido", "falhou"])
    fl_listar.add_argument("--limite", type=int, default=50)
    fl_listar.set_defaults(func=_cmd_fila_listar)

    cl = sub.add_parser("classificacao", help="classificação (spec 002)").add_subparsers(dest="acao", required=True)
    rev = cl.add_parser("revisao", help="fila de revisão da administradora")
    rev.add_argument("--limite", type=int, default=100)
    rev.set_defaults(func=_cmd_classificacao_revisao)
    cor = cl.add_parser("corrigir", help="correção humana: cria versão nova com auditoria")
    cor.add_argument("item")
    cor.add_argument("--ator", required=True)
    cor.add_argument("--justificativa", required=True)
    cor.add_argument("--tipo")
    cor.add_argument("--tipo-detalhe", dest="tipo_detalhe")
    cor.add_argument("--tributos", help="lista separada por vírgula (vazio = nenhum)")
    cor.add_argument("--temas", help="lista separada por vírgula (vazio = nenhum)")
    cor.add_argument(
        "--tipo-data", dest="tipo_data", default="vigencia", choices=["vigencia", "homologacao", "producao", "prazo"]
    )
    cor.add_argument("--data", help="aaaa-mm-dd")
    cor.add_argument("--trecho", help="trecho literal da norma que contém a data (obrigatório com --data)")
    cor.add_argument("--observacao")
    cor.set_defaults(func=_cmd_classificacao_corrigir)
    rpc = cl.add_parser(
        "reprocessar-capitulos",
        help="extrai para o chatbot os capítulos do texto compilado ainda sem extração (idempotente; sem alertas)",
    )
    rpc.add_argument("--fonte", help="só os textos compilados desta fonte (ex.: planalto-lc214)")
    rpc.add_argument("--ator", required=True)
    rpc.add_argument("--justificativa", required=True)
    rpc.set_defaults(func=_cmd_classificacao_reprocessar_capitulos)
    rxh = cl.add_parser(
        "reextrair-html",
        help="refaz com o extrator atual o texto das páginas HTML extraídas por versão anterior "
        "(só base do chatbot; idempotente; sem alertas)",
    )
    rxh.add_argument("--fonte", action="append", help="só os documentos desta fonte (pode repetir)")
    rxh.add_argument("--simular", action="store_true", help="só lista o que seria reextraído")
    rxh.add_argument("--ator", required=True)
    rxh.add_argument("--justificativa", required=True)
    rxh.set_defaults(func=_cmd_classificacao_reextrair_html)

    ref = sub.add_parser("referencia", help="tabelas de referência e semente (spec 003)").add_subparsers(
        dest="acao", required=True
    )
    sem = ref.add_parser("semear", help="grava o Perfil Fiscal e o Mapa versão 0 (idempotente)")
    sem.add_argument("--raiz", default="config")
    sem.set_defaults(func=_cmd_referencia_semear)
    car = ref.add_parser("carregar", help="envia um CSV como proposta de carga (só administradora)")
    car.add_argument("tabela", choices=["clientes_publicos", "fornecedores"])
    car.add_argument("arquivo")
    car.add_argument("--ator", required=True)
    car.set_defaults(func=_cmd_referencia_carregar)
    lc = ref.add_parser("cargas", help="histórico de cargas")
    lc.add_argument("--tabela", choices=["clientes_publicos", "fornecedores"])
    lc.set_defaults(func=_cmd_referencia_cargas)
    dec = ref.add_parser("decidir", help="aprova ou recusa uma proposta de carga (só administradora)")
    dec.add_argument("carga", type=int)
    dec.add_argument("decisao", choices=["aprovada", "recusada"])
    dec.add_argument("--ator", required=True)
    dec.add_argument("--justificativa", required=True)
    dec.add_argument(
        "--remover-ausentes",
        dest="remover_ausentes",
        action="store_true",
        help="CNPJs que não estão no arquivo saem da tabela vigente (ex.: trocar fixtures pelo real)",
    )
    dec.add_argument(
        "--confirmar-queda",
        dest="confirmar_queda",
        action="store_true",
        help="obrigatório com --remover-ausentes ou queda acima de 50%% (D003-15)",
    )
    dec.set_defaults(func=_cmd_referencia_decidir)
    ref.add_parser("pendencias", help="cliente sem esfera, fornecedor sem regime (RF13)").set_defaults(
        func=_cmd_referencia_pendencias
    )
    ref.add_parser("resumo", help="resumo agregado (o que a IA recebe)").set_defaults(func=_cmd_referencia_resumo)

    pf = sub.add_parser("perfil", help="Perfil Fiscal (spec 003)").add_subparsers(dest="acao", required=True)
    pf.add_parser("mostrar", help="resumo da versão vigente").set_defaults(func=_cmd_perfil_mostrar)
    exp = pf.add_parser("exportar", help="documento em YAML (vigente ou --numero)")
    exp.add_argument("--numero", type=int)
    exp.set_defaults(func=_cmd_perfil_exportar)
    ed = pf.add_parser("editar", help="grava nova versão a partir de um YAML editado (só administradora)")
    ed.add_argument("arquivo")
    ed.add_argument(
        "--numero-base", dest="numero_base", type=int, required=True, help="versão que você editou (concorrência)"
    )
    ed.add_argument("--ator", required=True)
    ed.add_argument("--justificativa", required=True)
    ed.set_defaults(func=_cmd_perfil_editar)

    mp = sub.add_parser("mapa", help="Mapa de Benefícios (spec 003)").add_subparsers(dest="acao", required=True)
    mp.add_parser("listar", help="benefícios, status e sugestões pendentes").set_defaults(func=_cmd_mapa_listar)
    st = mp.add_parser("status", help="muda o status de um benefício (só administradora)")
    st.add_argument("codigo")
    st.add_argument("status", choices=["mantido", "alterado", "extinto", "substituido", "em_duvida"])
    st.add_argument("--ator", required=True)
    st.add_argument("--justificativa", required=True)
    st.add_argument("--item", help="id do item oficial da evidência")
    st.add_argument("--trecho", help="trecho literal da evidência")
    st.add_argument("--substituido-por", dest="substituido_por")
    st.add_argument("--base-legal", dest="base_legal")
    st.add_argument("--sugestao", help="id da sugestão da IA que esta mudança aceita (status igual ao sugerido)")
    st.set_defaults(func=_cmd_mapa_status)
    dc = mp.add_parser("decidir", help="aceita ou recusa sugestão da IA (só administradora)")
    dc.add_argument("sugestao")
    dc.add_argument("decisao", choices=["aceitar", "recusar"])
    dc.add_argument("--ator", required=True)
    dc.add_argument("--justificativa", required=True)
    dc.add_argument("--item", help="id do item oficial da evidência (substitui o da sugestão)")
    dc.add_argument("--trecho", help="trecho literal da evidência (substitui o da sugestão)")
    dc.add_argument("--substituido-por", dest="substituido_por", help="substituto (sugestão de 'substituido')")
    dc.add_argument("--base-legal", dest="base_legal")
    dc.set_defaults(func=_cmd_mapa_decidir)

    web = sub.add_parser("web", help="painel web (spec 010, fase A)").add_subparsers(dest="acao", required=True)
    wex = web.add_parser("executar", help="sobe o processo web (uvicorn, 1 worker)")
    wex.add_argument("--host", default="127.0.0.1")
    wex.add_argument("--porta", type=int, default=8000)
    wex.set_defaults(func=_cmd_web_executar)
    web.add_parser("senha", help="lê uma senha (sem eco) e imprime o hash para PAINEL_LOGIN_TESTE_CONTAS").set_defaults(
        func=_cmd_web_senha
    )
    wct = web.add_parser("exportar-contrato", help="grava o OpenAPI da API JSON (versionado em web/contrato/)")
    wct.add_argument("--saida", default="web/contrato/openapi.json", help="arquivo de saída (padrão: %(default)s)")
    wct.set_defaults(func=_cmd_web_exportar_contrato)

    saude = sub.add_parser("saude", help="saúde").add_subparsers(dest="acao", required=True)
    bat = saude.add_parser("batimento", help="confere o batimento de um processo (healthcheck)")
    bat.add_argument(
        "processo",
        choices=["coletor", "vigia", "despachante", "trabalhador:consumidor", "trabalhador:geral", "trabalhador:ia"],
    )
    bat.set_defaults(func=_cmd_saude_batimento)

    rel = sub.add_parser("relevancia", help="filtro de relevância (spec 004)")
    rel = rel.add_subparsers(dest="acao", required=True)
    rea = rel.add_parser("reavaliar", help="reavaliação diária das regras de prazo (só regras, idempotente)")
    rea.add_argument("--dia", help="aaaa-mm-dd (padrão: hoje em São Paulo)")
    rea.set_defaults(func=_cmd_relevancia_reavaliar)
    man = rel.add_parser("manchetes", help="enfileira manchete e impacto pela IA dos itens alta/média sem manchete")
    man.add_argument("--limite", type=int, help="no máximo N itens (padrão: todos)")
    man.add_argument(
        "--refazer-vazias",
        action="store_true",
        help="também refaz itens do lote sem manchete gerados com prompt anterior ao vigente (uma vez por versão)",
    )
    man.set_defaults(func=_cmd_relevancia_manchetes)

    ia = sub.add_parser("ia", help="servidor de IA").add_subparsers(dest="acao", required=True)
    ia.add_parser("verificar", help="saúde da IA do chatbot (modelo e embeddings); saída 1 se falhar").set_defaults(
        func=_cmd_ia_verificar
    )
    cb = sub.add_parser("chatbot", help="chatbot (spec 007)").add_subparsers(dest="acao", required=True)
    cb.add_parser("revetorizar", help="enfileira os vetores que faltam na geração atual de embeddings").set_defaults(
        func=_cmd_chatbot_revetorizar
    )

    dm = sub.add_parser("demo", help="dados fictícios da demonstração").add_subparsers(dest="acao", required=True)
    sd = dm.add_parser("semear", help="semente da demo (só dev/demo; idempotente)")
    sd.add_argument("--etapas", help="lista separada por vírgula (ex.: 004); padrão: todas")
    sd.set_defaults(func=_cmd_demo_semear)

    dv = sub.add_parser("dev", help="ferramentas de desenvolvimento (spec 008, T10)").add_subparsers(
        dest="acao", required=True
    )
    sv = dv.add_parser("semear", help="volume de referência fictício (só dev/demo; idempotente; D008-14)")
    sv.add_argument("--meses", type=int, default=12, help="meses até hoje (1 a 24; padrão: %(default)s)")
    sv.add_argument(
        "--oficiais-por-dia", type=int, default=40, help="itens oficiais por dia útil (padrão: %(default)s)"
    )
    sv.add_argument(
        "--complementares-por-dia", type=int, default=15, help="itens complementares por dia útil (padrão: %(default)s)"
    )
    sv.add_argument("--hoje", help="aaaa-mm-dd (padrão: hoje em São Paulo)")
    sv.set_defaults(func=_cmd_dev_semear)
    md = dv.add_parser("medir", help="mede o dashboard contra um servidor no ar (CA008-16)")
    md.add_argument("--url", default="http://127.0.0.1:8000", help="servidor (padrão: %(default)s)")
    md.add_argument("--usuario", required=True, help="conta de login (senha: PAINEL_MEDIR_SENHA ou pergunta)")
    md.add_argument("--vezes", type=int, default=30, help="medições por rota (5 a 1000; padrão: %(default)s)")
    md.add_argument("--saida", help="grava o resultado em JSON neste arquivo")
    md.add_argument("--sem-navegador", action="store_true", help="só o tempo do servidor (sem Playwright)")
    md.set_defaults(func=_cmd_dev_medir)

    ev = sub.add_parser("eventos", help="eventos (outbox)").add_subparsers(dest="acao", required=True)
    listar = ev.add_parser("listar", help="lista os eventos mais recentes")
    listar.add_argument("--tipo")
    listar.add_argument("--categoria", choices=["conteudo", "operacional", "seguranca"])
    listar.add_argument("--limite", type=int, default=50)
    listar.set_defaults(func=_cmd_eventos_listar)
    return p


def main(argv: list[str] | None = None) -> int:
    logs.configurar(os.environ.get("PAINEL_LOG_NIVEL", "INFO"))
    args = construir_parser().parse_args(argv)
    try:
        return args.func(args)
    except _erros_de_uso() as e:  # erro esperado (permissão, arquivo, conflito): mensagem curta, sem traceback
        log.warning("comando recusado", extra={"comando": args.comando, "erro": type(e).__name__})
        print(f"erro: {e}", file=sys.stderr)
        return 2
    except Exception:
        log.exception("comando falhou", extra={"comando": args.comando})
        return 1


def _erros_de_uso() -> tuple[type[Exception], ...]:
    from painel.demo import SementeDemoRecusada
    from painel.dev.medicao import MedicaoRecusada
    from painel.nucleo.config import ConfiguracaoInvalida
    from painel.referencia import acesso, cargas, mapa, perfil, semente
    from painel.relevancia.persistencia import ConflitoDeVersao as ConflitoRelevancia
    from painel.relevancia.servico import DecisaoInvalida

    return (
        SementeDemoRecusada,
        MedicaoRecusada,
        ConflitoRelevancia,
        DecisaoInvalida,
        ConfiguracaoInvalida,
        acesso.AcessoNegado,
        acesso.TextoLivreRecusado,
        cargas.CargaInvalida,
        cargas.CargaInexistente,
        mapa.MapaInvalido,
        mapa.BeneficioInexistente,
        mapa.SugestaoInexistente,
        perfil.PerfilInvalido,
        perfil.ConflitoDeVersao,
        perfil.PerfilAusente,
        perfil.PerfilCorrompido,
        semente.SementeInvalida,
        semente.SementeRecusada,
        FileNotFoundError,
    )


if __name__ == "__main__":
    sys.exit(main())
