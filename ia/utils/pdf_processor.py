"""
ProcessadorDocumento: extração de texto de PDFs institucionais e segmentação em chunks.

Corresponde à classe ProcessadorDocumento do Diagrama de Classes (Figura 3).
Usada no Fluxo A (endpoint /vetorizar) para preparar o texto bruto
antes de ele ser transformado em embeddings pelo MotorEmbedding.
"""

from pathlib import Path
from typing import List

from pypdf import PdfReader
from langchain_text_splitters import RecursiveCharacterTextSplitter


class ProcessadorDocumento:
    """Extrai texto bruto de arquivos PDF e o segmenta em chunks padronizados."""

    def __init__(self, chunk_size: int = 1000, chunk_overlap: int = 150):
        # chunk_size/chunk_overlap em número de caracteres. 1000/150 é um ponto
        # de partida equilibrado para editais e regulamentos: grande o
        # suficiente para manter contexto, pequeno o suficiente para busca
        # semântica precisa. Pode ser recalibrado na etapa de avaliação.
        self._splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

    def extrair_texto_de_pdf(self, caminho: str) -> str:
        """Lê um arquivo PDF e retorna todo o texto extraído, concatenado."""
        caminho_pdf = Path(caminho)
        if not caminho_pdf.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {caminho}")

        # pypdf (sucessor do PyPDF2) monta as palavras corretamente nos Diários
        # Oficiais do MPES; o PyPDF2 separava letras ("ESPÍRIT O SANTO").
        leitor = PdfReader(str(caminho_pdf))
        paginas_texto = [pagina.extract_text() or "" for pagina in leitor.pages]

        return "\n".join(paginas_texto)

    def segmentar_em_chunks(self, texto_bruto: str) -> List[str]:
        """Divide o texto extraído em chunks de tamanho padronizado, com overlap."""
        return self._splitter.split_text(texto_bruto)
