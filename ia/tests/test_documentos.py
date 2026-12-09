"""Leitura de PDFs, segmentação em trechos e validação de caminhos."""

import pytest
from fastapi import HTTPException

from tests.conftest import PASTA_EDITAIS, PASTA_IA, PASTA_UPLOADS
from utils.caminhos import resolver_caminho_pdf
from utils.pdf_processor import ProcessadorDocumento

PDF_EXEMPLO = PASTA_IA / "regulamento_exemplo.pdf"
EDITAL_124 = PASTA_EDITAIS / "2026-mpes-spga-124-graduacao-direito-venda-nova-do-imigrante.pdf"


def test_extrai_e_segmenta_pdf_de_exemplo():
    processador = ProcessadorDocumento()
    texto = processador.extrair_texto_de_pdf(str(PDF_EXEMPLO))
    trechos = processador.segmentar_em_chunks(texto)
    assert texto.strip()
    assert trechos
    assert all(len(t) <= 1000 for t in trechos)


def test_trechos_se_sobrepoem():
    # O overlap de 150 caracteres evita cortar uma informação ao meio entre dois trechos.
    processador = ProcessadorDocumento(chunk_size=200, chunk_overlap=50)
    texto = " ".join(f"palavra{i}" for i in range(300))
    trechos = processador.segmentar_em_chunks(texto)
    assert len(trechos) > 1
    assert trechos[0].split()[-1] in trechos[1]


def test_arquivo_inexistente():
    with pytest.raises(FileNotFoundError):
        ProcessadorDocumento().extrair_texto_de_pdf(str(PASTA_IA / "nao_existe.pdf"))


@pytest.mark.skipif(not EDITAL_124.exists(), reason="editais da base não encontrados")
def test_pypdf_nao_quebra_palavras_do_diario_oficial():
    # Com o PyPDF2, este edital saía como "ESPÍRIT O SANTO" e "Subprocur adora-Ger al".
    texto = ProcessadorDocumento().extrair_texto_de_pdf(str(EDITAL_124))
    assert "ESPÍRITO SANTO" in texto
    assert "ESPÍRIT O" not in texto
    assert "Subprocur adora" not in texto


# ---------------------------------------------------------------- caminhos (UPLOADS_BASE_DIR)
def test_caminho_dentro_da_pasta_de_uploads(pdf_no_upload):
    destino = pdf_no_upload(PDF_EXEMPLO, "dentro.pdf")
    assert resolver_caminho_pdf(str(destino)) == destino.resolve()


def test_caminho_relativo_e_resolvido_na_pasta_de_uploads(pdf_no_upload):
    pdf_no_upload(PDF_EXEMPLO, "relativo.pdf")
    assert resolver_caminho_pdf("relativo.pdf") == (PASTA_UPLOADS / "relativo.pdf").resolve()


@pytest.mark.parametrize("caminho", [str(PDF_EXEMPLO), "../../segredo.pdf"])
def test_bloqueia_arquivo_fora_da_pasta_de_uploads(caminho):
    with pytest.raises(HTTPException) as erro:
        resolver_caminho_pdf(caminho)
    assert erro.value.status_code == 400


def test_bloqueia_arquivo_que_nao_e_pdf():
    (PASTA_UPLOADS / "planilha.xlsx").write_bytes(b"x")
    with pytest.raises(HTTPException) as erro:
        resolver_caminho_pdf(str(PASTA_UPLOADS / "planilha.xlsx"))
    assert erro.value.status_code == 400


def test_pdf_inexistente_na_pasta_de_uploads():
    with pytest.raises(HTTPException) as erro:
        resolver_caminho_pdf(str(PASTA_UPLOADS / "sumiu.pdf"))
    assert erro.value.status_code == 404
