"""Endpoints da API (contratos com o módulo PHP), com a OpenAI substituída."""

import httpx
import openai
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langchain_openai import OpenAIEmbeddings

import routers.chat
import routers.extrair_vagas
import routers.vetorizar
from main import app
from services.chatbot_service import ChatbotService
from services.extrator_vagas import ExtratorVagas, ListaVagasSugeridas, VagaSugerida
from tests.conftest import PASTA_IA, TEXTOS_EMBEDDADOS, TITULOS

cliente = TestClient(app)
PDF_EXEMPLO = PASTA_IA / "regulamento_exemplo.pdf"


def test_verificacao_de_saude():
    assert cliente.get("/").json()["status"] == "ok"


def _erro_openai(classe, status, codigo):
    """Erro como o cliente da OpenAI o levanta (o código vem no corpo da resposta)."""
    requisicao = httpx.Request("POST", "https://api.openai.com/v1/embeddings")
    return classe("erro simulado", response=httpx.Response(status, request=requisicao), body={"code": codigo})


# Cada falha da OpenAI e o trecho que a mensagem do 503 precisa ter.
FALHAS_OPENAI = [
    pytest.param(lambda: _erro_openai(openai.AuthenticationError, 401, "invalid_api_key"),
                 "OPENAI_API_KEY", id="chave-recusada"),
    pytest.param(lambda: _erro_openai(openai.PermissionDeniedError, 403, None),
                 "OPENAI_API_KEY", id="sem-permissao"),
    pytest.param(lambda: _erro_openai(openai.RateLimitError, 429, "insufficient_quota"),
                 "sem créditos", id="sem-creditos"),
    pytest.param(lambda: _erro_openai(openai.RateLimitError, 429, "rate_limit_exceeded"),
                 "temporariamente", id="limite-de-requisicoes"),
    pytest.param(lambda: openai.APITimeoutError(request=httpx.Request("POST", "https://api.openai.com")),
                 "temporariamente", id="timeout"),
]


# ---------------------------------------------------------------- /chat
@pytest.fixture
def chatbot_de_teste(monkeypatch):
    servico = ChatbotService(llm=RunnableLambda(lambda prompt: AIMessage(content="Resposta de teste.")))
    monkeypatch.setattr(routers.chat, "_get_servico", lambda: servico)


def test_chat_responde(banco, colecao_vazia, chatbot_de_teste):
    r = cliente.post("/chat", json={"id_estudante": 1, "id_sessao": "s1", "mensagem": "Qual a bolsa?"})
    assert r.status_code == 200
    assert r.json() == {"resposta": "Resposta de teste."}


def test_chat_estudante_inexistente(banco, colecao_vazia, chatbot_de_teste):
    r = cliente.post("/chat", json={"id_estudante": 999, "id_sessao": "s1", "mensagem": "Oi"})
    assert r.status_code == 404
    assert r.json() == {"sucesso": False, "mensagem": "Estudante não encontrado."}


@pytest.mark.parametrize(
    "corpo",
    [
        {"id_estudante": 1, "id_sessao": "s1", "mensagem": "   "},
        {"id_estudante": 1, "id_sessao": "s1", "mensagem": "x" * 2001},
        {"id_estudante": 0, "id_sessao": "s1", "mensagem": "Oi"},
        {"id_estudante": 1, "mensagem": "Oi"},
    ],
)
def test_chat_payload_invalido(corpo):
    r = cliente.post("/chat", json=corpo)
    assert r.status_code == 422
    assert r.json()["sucesso"] is False


@pytest.mark.parametrize("erro, trecho", FALHAS_OPENAI)
def test_chat_explica_a_falha_da_openai(banco, colecao_vazia, monkeypatch, erro, trecho):
    def falhar(prompt):
        raise erro()

    servico = ChatbotService(llm=RunnableLambda(falhar))
    monkeypatch.setattr(routers.chat, "_get_servico", lambda: servico)
    r = cliente.post("/chat", json={"id_estudante": 1, "id_sessao": "s-openai", "mensagem": "Qual a bolsa?"})
    assert r.status_code == 503
    assert trecho in r.json()["mensagem"]


def test_chat_erro_inesperado_nao_vaza_detalhes(monkeypatch):
    def falhar():
        raise RuntimeError("senha=123 no erro interno")

    monkeypatch.setattr(routers.chat, "_get_servico", falhar)
    r = cliente.post("/chat", json={"id_estudante": 1, "id_sessao": "s1", "mensagem": "Oi"})
    assert r.status_code == 500
    assert "senha" not in r.text


# ---------------------------------------------------------------- /vetorizar
def test_vetorizar_inclui_o_titulo_no_embedding(banco, colecao_vazia, pdf_no_upload):
    caminho = pdf_no_upload(PDF_EXEMPLO, "edital5.pdf")
    r = cliente.post("/vetorizar", json={"id_documento": 5, "caminho_arquivo": str(caminho)})
    assert r.status_code == 200 and r.json()["sucesso"] is True
    assert TEXTOS_EMBEDDADOS and all(t.startswith(TITULOS[5] + "\n\n") for t in TEXTOS_EMBEDDADOS)


def test_vetorizar_documento_sem_cadastro_vai_sem_titulo(banco, colecao_vazia, pdf_no_upload):
    caminho = pdf_no_upload(PDF_EXEMPLO, "avulso.pdf")
    r = cliente.post("/vetorizar", json={"id_documento": 77, "caminho_arquivo": str(caminho)})
    assert r.status_code == 200
    assert not any(t.startswith("MPES") for t in TEXTOS_EMBEDDADOS)


@pytest.mark.parametrize("erro, trecho", FALHAS_OPENAI)
def test_vetorizar_explica_a_falha_da_openai_e_mantem_os_vetores(
    banco, colecao_vazia, pdf_no_upload, monkeypatch, erro, trecho
):
    caminho = pdf_no_upload(PDF_EXEMPLO, "edital5_openai.pdf")
    assert cliente.post("/vetorizar", json={"id_documento": 5, "caminho_arquivo": str(caminho)}).status_code == 200

    def falhar(self, textos, *args, **kwargs):
        raise erro()

    monkeypatch.setattr(OpenAIEmbeddings, "embed_documents", falhar)
    r = cliente.post("/vetorizar", json={"id_documento": 5, "caminho_arquivo": str(caminho)})
    assert r.status_code == 503
    assert trecho in r.json()["mensagem"]
    # A revetorização que falhou não apaga a versão anterior do documento.
    assert colecao_vazia.get(where={"id_documento": 5})["ids"]


def test_vetorizar_recusa_pdf_fora_da_pasta_de_uploads():
    r = cliente.post("/vetorizar", json={"id_documento": 1, "caminho_arquivo": str(PDF_EXEMPLO)})
    assert r.status_code == 400


def test_vetorizar_pdf_corrompido(pdf_no_upload, tmp_path):
    falso = tmp_path / "corrompido.pdf"
    falso.write_bytes(b"isto nao e um pdf")
    caminho = pdf_no_upload(falso)
    r = cliente.post("/vetorizar", json={"id_documento": 1, "caminho_arquivo": str(caminho)})
    assert r.status_code == 422


# ---------------------------------------------------------------- /remover-vetores
def test_remover_vetores_apaga_so_o_documento_excluido(banco, colecao_vazia, pdf_no_upload):
    for id_documento in (4, 5):
        caminho = pdf_no_upload(PDF_EXEMPLO, f"doc{id_documento}_remover.pdf")
        r = cliente.post("/vetorizar", json={"id_documento": id_documento, "caminho_arquivo": str(caminho)})
        assert r.status_code == 200
    trechos = len(colecao_vazia.get(where={"id_documento": 5})["ids"])
    assert trechos > 0

    r = cliente.post("/remover-vetores", json={"id_documento": 5})
    assert r.status_code == 200
    assert r.json() == {"sucesso": True, "mensagem": f"{trechos} trecho(s) removido(s) do ChromaDB.",
                        "trechos_removidos": trechos}
    assert colecao_vazia.get(where={"id_documento": 5})["ids"] == []
    assert colecao_vazia.get(where={"id_documento": 4})["ids"]  # os outros documentos continuam


def test_remover_vetores_de_documento_sem_vetores(colecao_vazia):
    r = cliente.post("/remover-vetores", json={"id_documento": 123})
    assert r.status_code == 200
    assert r.json()["trechos_removidos"] == 0


def test_remover_vetores_payload_invalido():
    assert cliente.post("/remover-vetores", json={"id_documento": 0}).status_code == 422
    assert cliente.post("/remover-vetores", json={}).status_code == 422


# ---------------------------------------------------------------- /extrair-vagas
@pytest.fixture
def extrator_de_teste(monkeypatch):
    prompts = []

    def llm(prompt):
        prompts.append(prompt.to_messages())
        return ListaVagasSugeridas(vagas=[
            VagaSugerida(titulo="Estágio em Direito — Aracruz (MPES)", descricao="Bolsa R$ 1.100,00.", requisitos="3º período"),
            VagaSugerida(titulo="Estágio em Direito — Aracruz (MPES)", descricao="Repetida.", requisitos=""),
            VagaSugerida(titulo="  ", descricao="Sem título.", requisitos=""),
        ])

    extrator = ExtratorVagas(llm_estruturada=RunnableLambda(llm))
    monkeypatch.setattr(routers.extrair_vagas, "_get_extrator", lambda: extrator)
    return prompts


def test_extrair_vagas_limpa_a_lista(banco, extrator_de_teste, pdf_no_upload):
    caminho = pdf_no_upload(PDF_EXEMPLO, "edital5_vagas.pdf")
    r = cliente.post("/extrair-vagas", json={"id_documento": 5, "caminho_arquivo": str(caminho),
                                             "caminho_arquivo_base": ""})
    assert r.status_code == 200
    assert r.json() == {"vagas": [{"titulo": "Estágio em Direito — Aracruz (MPES)",
                                   "descricao": "Bolsa R$ 1.100,00.", "requisitos": "3º período"}]}
    usuario = extrator_de_teste[-1][1].content
    assert TITULOS[5] in usuario  # o título orienta a LLM a ignorar os outros atos do Diário Oficial
    assert "<edital_base>\n(nenhum)" in usuario


def test_extrair_vagas_com_edital_base(banco, extrator_de_teste, pdf_no_upload):
    edital = pdf_no_upload(PDF_EXEMPLO, "edital5_b.pdf")
    base = pdf_no_upload(PDF_EXEMPLO, "edital3_base.pdf")
    r = cliente.post("/extrair-vagas", json={"id_documento": 5, "caminho_arquivo": str(edital),
                                             "caminho_arquivo_base": str(base)})
    assert r.status_code == 200
    assert "<edital_base>\n(nenhum)" not in extrator_de_teste[-1][1].content


@pytest.mark.parametrize("erro, trecho", FALHAS_OPENAI)
def test_extrair_vagas_explica_a_falha_da_openai(banco, pdf_no_upload, monkeypatch, erro, trecho):
    def falhar(prompt):
        raise erro()

    extrator = ExtratorVagas(llm_estruturada=RunnableLambda(falhar))
    monkeypatch.setattr(routers.extrair_vagas, "_get_extrator", lambda: extrator)
    caminho = pdf_no_upload(PDF_EXEMPLO, "edital5_openai_vagas.pdf")
    r = cliente.post("/extrair-vagas", json={"id_documento": 5, "caminho_arquivo": str(caminho)})
    assert r.status_code == 503
    assert trecho in r.json()["mensagem"]


def test_extrair_vagas_edital_base_fora_da_pasta(banco, extrator_de_teste, pdf_no_upload):
    edital = pdf_no_upload(PDF_EXEMPLO, "edital5_c.pdf")
    r = cliente.post("/extrair-vagas", json={"id_documento": 5, "caminho_arquivo": str(edital),
                                             "caminho_arquivo_base": str(PDF_EXEMPLO)})
    assert r.status_code == 400
    assert extrator_de_teste == []  # a OpenAI nem chegou a ser chamada
