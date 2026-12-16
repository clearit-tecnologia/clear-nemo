"""Configuração da 009. Nenhum transporte externo é carregado nesta fase."""

from urllib.parse import parse_qs, urlsplit

from pydantic import SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from painel.alertas import listas
from painel.nucleo import logs
from painel.nucleo.config import Ambiente, ConfiguracaoInvalida


class ConfigAlertas(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAINEL_", extra="ignore", frozen=True, hide_input_in_errors=True)
    ambiente: Ambiente
    alertas_ativo: bool = False
    alertas_janela_base_dias: int = 30
    alertas_canais: str = "arquivo,caixa_entrada"
    graph_certificado: SecretStr | None = None
    graph_certificado_senha: SecretStr | None = None
    teams_fiscal_url_publicar: SecretStr | None = None
    teams_fiscal_url_responder: SecretStr | None = None

    @property
    def canais(self):
        return tuple(x.strip() for x in self.alertas_canais.split(","))

    def model_post_init(self, context):
        for s in (
            self.graph_certificado,
            self.graph_certificado_senha,
            self.teams_fiscal_url_publicar,
            self.teams_fiscal_url_responder,
        ):
            if s:
                logs.registrar_segredo(s.get_secret_value())
        for s in (self.teams_fiscal_url_publicar, self.teams_fiscal_url_responder):
            if s:
                url = urlsplit(s.get_secret_value())
                host = url.hostname or ""
                if (
                    url.scheme != "https"
                    or url.username is not None
                    or url.port not in (None, 443)
                    or not host.endswith((".logic.azure.com", ".powerplatform.com"))
                    or not all(host.split("."))
                ):
                    raise ValueError("Host do Teams não permitido")
                for sig in parse_qs(url.query).get("sig", []):
                    logs.registrar_segredo(sig)
        if not set(self.canais) <= {"arquivo", "caixa_entrada"} or len(set(self.canais)) != len(self.canais):
            raise ValueError("Canal indisponível nesta fase")
        if self.ambiente == "producao" and "arquivo" in self.canais:
            raise ValueError("Canal arquivo não permitido em produção")

    def conferir_listas(self, con):
        if self.ambiente == "producao" and self.alertas_ativo:
            for nome in listas.LISTAS:
                estado = listas.estado(con, nome)
                if (
                    not estado["ativos"]
                    or not estado["numero"]
                    or listas.assinatura(con, nome) == "invalida"
                    or any(v.endswith(".invalid") for v in estado["ativos"])
                ):
                    raise ConfiguracaoInvalida(f"Lista de produção vazia ou inválida: {nome}")


def carregar():
    try:
        return ConfigAlertas()
    except ValidationError:
        raise ConfiguracaoInvalida(
            "Configuração de alertas inválida. Confira ambiente, canais e hosts do Teams."
        ) from None
