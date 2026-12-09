"""Consultas ao banco (ConsultaDadosEstruturados) e histórico da conversa (HistoricoConversa)."""

from database.historico import REMETENTE_ESTUDANTE, REMETENTE_IA, HistoricoConversa
from database.orm import ConsultaDadosEstruturados
from tests.conftest import TITULOS


def test_documentos_ativos_sao_so_os_vetorizados(banco):
    ativos = ConsultaDadosEstruturados().documentos_ativos()
    assert ativos == TITULOS  # o regulamento não vetorizado (id 6) fica de fora


def test_edital_de_regras_gerais(banco):
    consulta = ConsultaDadosEstruturados()
    assert consulta.documentos_base([5]) == [3]
    assert consulta.documentos_base([1, 2]) == []
    assert consulta.documentos_base([]) == []


def test_estudante_existe(banco):
    consulta = ConsultaDadosEstruturados()
    assert consulta.estudante_existe(1)
    assert not consulta.estudante_existe(999)


def test_listagem_de_vagas_esconde_sugestoes_da_ia_nao_revisadas(banco):
    texto = ConsultaDadosEstruturados().listar_vagas()
    assert "Vagas cadastradas (3 no total)" in texto
    assert "ainda não revisada" not in texto


def test_listagem_mostra_abertas_primeiro_com_o_edital(banco):
    texto = ConsultaDadosEstruturados().listar_vagas()
    assert texto.index("Vaga #1") < texto.index("Vaga #4") < texto.index("Vaga #2")
    assert f"Edital: {TITULOS[5]}" in texto
    assert "R$ 1.100,00" in texto


def test_listagem_por_status(banco):
    consulta = ConsultaDadosEstruturados()
    assert "Vaga #2" not in consulta.listar_vagas(status="aberta")
    assert consulta.listar_vagas(status="cancelada") == "Nenhuma vaga com status 'cancelada' cadastrada."


def test_perfil_tem_candidaturas_e_nao_tem_contato(banco):
    texto = ConsultaDadosEstruturados().consultar_perfil_estudante(1)
    assert "Estudante: Ana Souza" in texto
    assert "candidatura em análise" in texto
    assert "ana@exemplo.com" not in texto  # e-mail nunca vai para o prompt


def test_registros_inexistentes(banco):
    consulta = ConsultaDadosEstruturados()
    assert consulta.consultar_perfil_estudante(999) == "Nenhum estudante encontrado com o id 999."
    assert consulta.consultar_status_vaga(999) == "Nenhuma vaga encontrada com o id 999."
    assert "Status: fechada" in consulta.consultar_status_vaga(2)


# ---------------------------------------------------------------- histórico
def _gravar(*mensagens, sessao="s1", estudante=1):
    historico = HistoricoConversa()
    for remetente, conteudo in mensagens:
        historico.registrar(estudante, sessao, remetente, conteudo)
    return historico


def test_historico_retira_a_mensagem_atual_e_reenvios(banco):
    historico = _gravar(
        (REMETENTE_ESTUDANTE, "Qual a bolsa?"),
        (REMETENTE_IA, "R$ 1.100,00."),
        # o PHP grava a pergunta antes de chamar o /chat; se a IA falhou, o estudante reenviou
        (REMETENTE_ESTUDANTE, "E o prazo?"),
        (REMETENTE_ESTUDANTE, "E o prazo?"),
    )
    assert historico.consultar(1, "s1", mensagem_atual="E o prazo?") == [
        (REMETENTE_ESTUDANTE, "Qual a bolsa?"),
        (REMETENTE_IA, "R$ 1.100,00."),
    ]


def test_historico_mantem_pergunta_repetida_que_ja_foi_respondida(banco):
    historico = _gravar(
        (REMETENTE_ESTUDANTE, "Qual a bolsa?"),
        (REMETENTE_IA, "R$ 1.100,00."),
        (REMETENTE_ESTUDANTE, "Qual a bolsa?"),
    )
    assert len(historico.consultar(1, "s1", mensagem_atual="Qual a bolsa?")) == 2


def test_historico_respeita_o_limite_e_a_ordem(banco):
    historico = _gravar(*[(REMETENTE_ESTUDANTE if i % 2 == 0 else REMETENTE_IA, f"m{i}") for i in range(14)])
    ultimas = historico.consultar(1, "s1", limite=10)
    assert [c for _, c in ultimas] == [f"m{i}" for i in range(4, 14)]


def test_historico_nunca_mistura_estudantes_ou_sessoes(banco):
    historico = _gravar((REMETENTE_ESTUDANTE, "Minha pergunta"))
    assert historico.consultar(1, "sessao-bruno") == []  # sessão de outra pessoa
    assert historico.consultar(2, "s1") == []
    assert historico.consultar(1, "s1") == [(REMETENTE_ESTUDANTE, "Minha pergunta")]
