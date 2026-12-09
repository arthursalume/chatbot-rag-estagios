"""Gravação no ChromaDB (MotorEmbedding) e busca semântica (RAGPipeline)."""

from rag.embeddings import MotorEmbedding
from rag.pipeline import K_COMPLEMENTAR, MENSAGEM_SEM_TRECHOS, RAGPipeline
from tests.conftest import TITULOS

TRECHOS_125 = [
    "Inscrições de 24 de setembro a 8 de outubro de 2026 para Aracruz e Viana.",
    "Seleção por coeficiente de rendimento e títulos, sem prova.",
]
TRECHOS_100 = [f"Regras gerais do processo de graduação, item {i}: inscrições, provas e recursos." for i in range(10)]


def _gravar(id_documento, trechos):
    motor = MotorEmbedding()
    return motor.salvar_no_chromadb(trechos, motor.gerar_embeddings(trechos), id_documento)


def test_grava_e_identifica_cada_trecho_pelo_edital(colecao_vazia):
    assert _gravar(5, TRECHOS_125) == 2
    contexto = RAGPipeline(distancia_maxima=4).recuperar_contexto_semantico(
        "Qual o prazo de inscrição em Aracruz?", ids_documentos=[5], titulos=TITULOS
    )
    assert f"[Trecho 1 | {TITULOS[5]} (documento #5)]" in contexto
    assert "24 de setembro" in contexto


def test_filtra_pelos_documentos_ativos(colecao_vazia):
    _gravar(5, TRECHOS_125)
    _gravar(3, TRECHOS_100)
    rag = RAGPipeline()
    trechos = rag.recuperar_trechos("inscrições", ids_documentos=[3])
    assert trechos and all(doc.metadata["id_documento"] == 3 for doc, _ in trechos)
    assert rag.recuperar_trechos("inscrições", ids_documentos=[]) == []


def test_complemento_nao_toma_o_lugar_do_edital_citado(colecao_vazia):
    # O edital de regras gerais tem muito mais trechos: buscado junto, ocuparia todas as posições.
    _gravar(5, TRECHOS_125)
    _gravar(3, TRECHOS_100)
    contexto = RAGPipeline(distancia_maxima=4).recuperar_contexto_semantico(
        "inscrições", ids_documentos=[5], titulos=TITULOS, ids_complementares=[3]
    )
    assert contexto.count("(documento #5)") == len(TRECHOS_125)
    assert contexto.count("(documento #3)") == K_COMPLEMENTAR


def test_k_por_chamada(colecao_vazia):
    _gravar(3, TRECHOS_100)
    rag = RAGPipeline()
    assert len(rag.recuperar_trechos("regras", ids_documentos=[3])) == 6
    assert len(rag.recuperar_trechos("regras", ids_documentos=[3], k=9)) == 9


def test_descarta_trechos_distantes(colecao_vazia):
    _gravar(5, TRECHOS_125)
    rag = RAGPipeline(distancia_maxima=0.01)
    assert rag.recuperar_contexto_semantico("bolsa", ids_documentos=[5]) == MENSAGEM_SEM_TRECHOS


def test_revetorizar_substitui_os_trechos_antigos(colecao_vazia):
    motor = MotorEmbedding()
    _gravar(5, TRECHOS_125 + ["trecho que vai sumir"])
    motor.remover_documento(5)
    _gravar(5, TRECHOS_125)
    trechos = RAGPipeline().recuperar_trechos("trecho que vai sumir", ids_documentos=[5], k=10)
    assert len(trechos) == len(TRECHOS_125)
