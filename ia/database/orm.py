"""
ConsultaDadosEstruturados: consultas ao MySQL via SQLAlchemy (ORM).

Corresponde à classe ConsultaDadosEstruturados do Diagrama de Classes (Figura 3).
No Fluxo B (/chat), o ChatbotService usa esta classe para buscar dados
estruturados e reais (status de vagas, perfil e candidaturas do estudante).

Os métodos de consulta retornam String, como no diagrama: um texto já formatado,
pronto para entrar no prompt da LLM. Assim, o modelo responde com base nos
dados do banco e não precisa inventar nada (RNF03 - anti-alucinação).

Observação de privacidade: dados enviados no prompt trafegam para a API da
OpenAI. Por isso o perfil do estudante NÃO inclui e-mail nem outros dados de
contato: só o que é necessário para o atendimento.
"""

from datetime import datetime
from typing import Dict, List, Optional

from sqlalchemy import and_, case, func, not_, select

from database.connection import SessionLocal
from database.models import Candidatura, DocumentoInstitucional, Estudante, Vaga

# Quantas vagas, no máximo, entram numa listagem (protege o tamanho do prompt).
LIMITE_PADRAO_VAGAS = 20

# Tamanho máximo da descrição de cada vaga na listagem. As vagas dos editais
# trazem bolsa, carga horária e período de inscrição na descrição, que precisam
# chegar inteiros à LLM.
LIMITE_DESCRICAO_LISTAGEM = 600

# Vagas sugeridas pela IA e ainda não revisadas pelo administrador: ficam fora do
# chatbot, assim como ficam fora da lista de vagas que o estudante vê no portal.
_VAGA_NAO_REVISADA = and_(Vaga.gerada_por_ia.is_(True), Vaga.status == "pausada")

# Texto legível (e com concordância correta com "candidatura") para o prompt da LLM.
_STATUS_CANDIDATURA = {
    "em_analise": "em análise",
    "aprovado": "aprovada",
    "rejeitado": "rejeitada",
}


def _data(valor: Optional[datetime]) -> str:
    return valor.strftime("%d/%m/%Y") if valor else "data não informada"


def _texto(valor: Optional[str]) -> str:
    return valor.strip() if valor and valor.strip() else "não informado"


def _resumir(valor: Optional[str], limite: int) -> str:
    texto = _texto(valor)
    return texto if len(texto) <= limite else texto[:limite].rstrip() + "..."


class ConsultaDadosEstruturados:
    """Consulta informações dinâmicas e estruturadas da agência no MySQL."""

    def estudante_existe(self, id_estudante: int) -> bool:
        """Confirma se o id_estudante recebido do PHP existe no banco."""
        with SessionLocal() as db:
            return db.get(Estudante, id_estudante) is not None

    def documentos_ativos(self) -> Dict[int, str]:
        """
        Documentos que o chatbot pode usar, como {id_documento: titulo}: os que
        existem no banco e estão marcados como vetorizados (status_vetorizacao),
        ou seja, os mesmos que o administrador vê como disponíveis no painel.

        Um documento excluído no painel some daqui, então os trechos dele
        deixam de ser usados mesmo que os vetores ainda estejam no ChromaDB.
        O título serve para identificar, no prompt, de qual edital é cada trecho.
        """
        with SessionLocal() as db:
            linhas = db.execute(
                select(DocumentoInstitucional.id_documento, DocumentoInstitucional.titulo).where(
                    DocumentoInstitucional.status_vetorizacao.is_(True)
                )
            ).all()
        return {id_documento: titulo for id_documento, titulo in linhas}

    def ids_documentos_ativos(self) -> List[int]:
        """Ids dos documentos ativos (veja documentos_ativos)."""
        return list(self.documentos_ativos())

    def documentos_base(self, ids_documentos: List[int]) -> List[int]:
        """
        Editais de regras gerais que regem os documentos indicados (coluna
        id_documento_base). Ex.: o edital 125 do MPES é regido pelo edital 100.
        """
        if not ids_documentos:
            return []
        with SessionLocal() as db:
            ids = db.execute(
                select(DocumentoInstitucional.id_documento_base).where(
                    DocumentoInstitucional.id_documento.in_(ids_documentos),
                    DocumentoInstitucional.id_documento_base.is_not(None),
                )
            ).scalars().all()
        return sorted(set(ids))

    def titulo_documento(self, id_documento: int) -> Optional[str]:
        """Título do documento cadastrado no painel (None se não existir)."""
        with SessionLocal() as db:
            documento = db.get(DocumentoInstitucional, id_documento)
            return documento.titulo if documento else None

    def consultar_status_vaga(self, id_vaga: int) -> str:
        """Retorna os detalhes completos de uma vaga, incluindo o status."""
        with SessionLocal() as db:
            vaga = db.get(Vaga, id_vaga)
            if vaga is None:
                return f"Nenhuma vaga encontrada com o id {id_vaga}."

            edital = db.get(DocumentoInstitucional, vaga.id_documento) if vaga.id_documento else None
            return (
                f"Vaga #{vaga.id_vaga} — {vaga.titulo}\n"
                + (f"Edital: {edital.titulo}\n" if edital else "")
                + f"Status: {vaga.status}\n"
                f"Descrição: {_texto(vaga.descricao)}\n"
                f"Requisitos: {_texto(vaga.requisitos)}\n"
                f"Publicada em: {_data(vaga.data_criacao)}"
            )

    def consultar_perfil_estudante(self, id_estudante: int) -> str:
        """Retorna o perfil do estudante e o andamento de suas candidaturas."""
        with SessionLocal() as db:
            estudante = db.get(Estudante, id_estudante)
            if estudante is None:
                return f"Nenhum estudante encontrado com o id {id_estudante}."

            candidaturas = db.execute(
                select(Candidatura, Vaga)
                .join(Vaga, Vaga.id_vaga == Candidatura.id_vaga)
                .where(Candidatura.id_estudante == id_estudante)
                .order_by(Candidatura.data_inscricao.desc())
            ).all()

            linhas = [
                f"Estudante: {estudante.nome}",
                f"Curso: {_texto(estudante.curso)}",
                f"Habilidades: {_texto(estudante.perfil_habilidades)}",
            ]

            if candidaturas:
                linhas.append("Candidaturas do estudante:")
                for candidatura, vaga in candidaturas:
                    status = _STATUS_CANDIDATURA.get(candidatura.status, candidatura.status)
                    linhas.append(
                        f"- {vaga.titulo} (vaga #{vaga.id_vaga}, vaga {vaga.status}): "
                        f"candidatura {status}, inscrição em {_data(candidatura.data_inscricao)}"
                    )
            else:
                linhas.append("Candidaturas do estudante: nenhuma até o momento.")

            return "\n".join(linhas)

    def listar_vagas(
        self, status: Optional[str] = None, limite: int = LIMITE_PADRAO_VAGAS
    ) -> str:
        """
        Lista as vagas (todas, ou só as de um status, ex.: 'aberta'): primeiro as
        abertas, depois as demais, das mais recentes para as mais antigas.

        Existe porque o estudante pergunta pelo nome da vaga ("requisitos da vaga
        de desenvolvedor PHP?") e a LLM precisa ver as vagas para responder.
        Vagas sugeridas pela IA e ainda não revisadas ficam de fora.
        """
        with SessionLocal() as db:
            filtro = [not_(_VAGA_NAO_REVISADA)]
            if status:
                filtro.append(Vaga.status == status)

            total = db.scalar(select(func.count()).select_from(Vaga).where(*filtro))
            if not total:
                if status:
                    return f"Nenhuma vaga com status '{status}' cadastrada."
                return "Nenhuma vaga cadastrada."

            vagas = db.execute(
                select(Vaga, DocumentoInstitucional.titulo)
                .outerjoin(
                    DocumentoInstitucional,
                    DocumentoInstitucional.id_documento == Vaga.id_documento,
                )
                .where(*filtro)
                .order_by(
                    case((Vaga.status == "aberta", 0), else_=1),
                    Vaga.data_criacao.desc(),
                    Vaga.id_vaga.desc(),
                )
                .limit(limite)
            ).all()

            qualificador = f" com status '{status}'" if status else ""
            linhas = [f"Vagas cadastradas{qualificador} ({total} no total):"]
            for vaga, titulo_edital in vagas:
                linhas.append(
                    f"- Vaga #{vaga.id_vaga} — {vaga.titulo} [status: {vaga.status}]\n"
                    + (f"  Edital: {titulo_edital}\n" if titulo_edital else "")
                    + f"  Descrição: {_resumir(vaga.descricao, LIMITE_DESCRICAO_LISTAGEM)}\n"
                    f"  Requisitos: {_texto(vaga.requisitos)}"
                )
            if total > len(vagas):
                linhas.append(
                    f"(Exibindo {len(vagas)} vagas, com as abertas primeiro; existem outras "
                    f"{total - len(vagas)} vagas não listadas.)"
                )
            return "\n".join(linhas)
