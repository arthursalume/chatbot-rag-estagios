"""ChatbotService: histórico, reescrita da pergunta, escolha dos documentos e prompt."""

from datetime import date

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from database.historico import REMETENTE_ESTUDANTE, REMETENTE_IA, HistoricoConversa
from rag.pipeline import RAGPipeline
from services.chatbot_service import (
    PROMPT_SISTEMA_REESCRITA,
    ChatbotService,
    EstudanteNaoEncontradoError,
    RespostaVaziaError,
)


class RAGFalso(RAGPipeline):
    """Registra onde a busca foi feita, sem consultar o ChromaDB."""

    def __init__(self):
        self._k = 6
        self._distancia_maxima = 1.5
        self.buscas = []

    def recuperar_contexto_semantico(self, pergunta, ids_documentos=None, titulos=None,
                                     ids_complementares=None, k=None):
        self.buscas.append({"pergunta": pergunta, "ids": ids_documentos,
                            "complemento": ids_complementares, "k": k})
        return "TRECHOS DE TESTE"


class LLMFalsa:
    """Responde à reescrita e à resposta final, guardando os prompts recebidos."""

    def __init__(self, resposta="Resposta de teste.", reescrita=None, falhar_reescrita=False):
        self.prompts = []
        self.resposta, self.reescrita, self.falhar_reescrita = resposta, reescrita, falhar_reescrita

    def __call__(self, prompt):
        mensagens = prompt.to_messages()
        self.prompts.append(mensagens)
        if PROMPT_SISTEMA_REESCRITA[:40] in mensagens[0].content:
            if self.falhar_reescrita:
                raise RuntimeError("falha simulada")
            return AIMessage(content=self.reescrita or "pergunta reescrita")
        return AIMessage(content=self.resposta)


def _servico(llm=None):
    rag = RAGFalso()
    llm = llm or LLMFalsa()
    return ChatbotService(llm=RunnableLambda(llm), rag=rag), rag, llm


def test_estudante_inexistente(banco):
    servico, _, _ = _servico()
    with pytest.raises(EstudanteNaoEncontradoError):
        servico.processar_mensagem("Oi", "s1", 999)


def test_sem_edital_citado_busca_em_todos_os_ativos(banco):
    servico, rag, _ = _servico()
    assert servico.processar_mensagem("Qual a bolsa do Jovens Valores?", "s1", 1) == "Resposta de teste."
    busca = rag.buscas[-1]
    assert sorted(busca["ids"]) == [1, 2, 3, 4, 5]  # o regulamento não vetorizado fica de fora
    assert busca["complemento"] == [] and busca["k"] is None


def test_edital_citado_restringe_a_busca_e_dobra_os_trechos(banco):
    servico, rag, _ = _servico()
    servico.processar_mensagem("Qual o prazo do edital 125?", "s1", 1)
    assert rag.buscas[-1]["ids"] == [5]
    assert rag.buscas[-1]["complemento"] == [3]  # edital de regras gerais que rege o 125
    assert rag.buscas[-1]["k"] == 12


def test_prompt_tem_data_trechos_vagas_e_perfil_sem_contato(banco):
    servico, _, llm = _servico()
    servico.processar_mensagem("Quais vagas estão abertas?", "s1", 1)
    sistema = llm.prompts[-1][0].content
    assert date.today().strftime("%d/%m/%Y") in sistema
    assert "TRECHOS DE TESTE" in sistema
    assert "Estágio em Direito — Aracruz (MPES)" in sistema
    assert "Estudante: Ana Souza" in sistema
    assert "ana@exemplo.com" not in sistema
    assert "ainda não revisada" not in sistema


def test_pergunta_de_continuacao_e_reescrita_antes_da_busca(banco):
    HistoricoConversa().registrar(1, "s1", REMETENTE_ESTUDANTE, "Qual a bolsa do edital 125?")
    HistoricoConversa().registrar(1, "s1", REMETENTE_IA, "R$ 1.100,00.")
    HistoricoConversa().registrar(1, "s1", REMETENTE_ESTUDANTE, "E o prazo?")  # gravada pelo PHP
    servico, rag, llm = _servico(LLMFalsa(reescrita="Qual o prazo de inscrição do edital 125?"))
    servico.processar_mensagem("E o prazo?", "s1", 1)
    assert rag.buscas[-1]["pergunta"] == "Qual o prazo de inscrição do edital 125?"
    assert rag.buscas[-1]["ids"] == [5]  # a citação veio da reescrita
    conversa = [m.content for m in llm.prompts[-1][1:]]
    assert conversa == ["Qual a bolsa do edital 125?", "R$ 1.100,00.", "E o prazo?"]  # sem repetir a atual


def test_falha_na_reescrita_usa_a_pergunta_original(banco):
    HistoricoConversa().registrar(1, "s1", REMETENTE_ESTUDANTE, "Oi")
    HistoricoConversa().registrar(1, "s1", REMETENTE_IA, "Olá!")
    servico, rag, _ = _servico(LLMFalsa(falhar_reescrita=True))
    assert servico.processar_mensagem("E a bolsa?", "s1", 1) == "Resposta de teste."
    assert rag.buscas[-1]["pergunta"] == "E a bolsa?"


def test_reescrita_longa_demais_e_descartada(banco):
    HistoricoConversa().registrar(1, "s1", REMETENTE_ESTUDANTE, "Oi")
    HistoricoConversa().registrar(1, "s1", REMETENTE_IA, "Olá!")
    servico, rag, _ = _servico(LLMFalsa(reescrita="x" * 600))  # a LLM respondeu em vez de reescrever
    servico.processar_mensagem("E a bolsa?", "s1", 1)
    assert rag.buscas[-1]["pergunta"] == "E a bolsa?"


def test_resposta_vazia_vira_erro(banco):
    servico, _, _ = _servico(LLMFalsa(resposta="   "))
    with pytest.raises(RespostaVaziaError):
        servico.processar_mensagem("Oi", "s1", 1)
