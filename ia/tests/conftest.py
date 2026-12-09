"""
Configuração dos testes automatizados do microsserviço.

Os testes não precisam de chave da OpenAI, de MySQL nem dos vetores reais:
  - o banco é um SQLite temporário com as mesmas tabelas (modelos de database/models.py);
  - o ChromaDB fica numa pasta temporária;
  - os embeddings da OpenAI são substituídos por um vetor simples de palavras
    (textos com palavras em comum ficam próximos), calculado localmente;
  - a LLM é sempre substituída por uma função de teste, injetada nos serviços.

As variáveis abaixo são definidas ANTES de importar o código do microsserviço: o
load_dotenv dos módulos não sobrescreve variáveis que já existem, então o ia/.env
da máquina não interfere nos testes.
"""

import atexit
import hashlib
import math
import os
import re
import shutil
import sys
import tempfile
import unicodedata
from pathlib import Path

import pytest

PASTA_IA = Path(__file__).resolve().parent.parent
PASTA_EDITAIS = PASTA_IA.parent / "dados" / "editais" / "es"
sys.path.insert(0, str(PASTA_IA))

_PASTA_TEMPORARIA = Path(tempfile.mkdtemp(prefix="testes_ia_"))
atexit.register(shutil.rmtree, _PASTA_TEMPORARIA, ignore_errors=True)
PASTA_UPLOADS = _PASTA_TEMPORARIA / "uploads"
PASTA_UPLOADS.mkdir()

os.environ.update(
    {
        "OPENAI_API_KEY": "sk-teste-sem-uso",
        "DATABASE_URL": f"sqlite:///{(_PASTA_TEMPORARIA / 'banco.db').as_posix()}",
        "CHROMA_PERSIST_DIR": str(_PASTA_TEMPORARIA / "chroma"),
        "UPLOADS_BASE_DIR": str(PASTA_UPLOADS),
        "RAG_K": "6",
        "RAG_DISTANCIA_MAXIMA": "1.5",
        "OPENAI_CHAT_MODEL": "gpt-4o-mini",
        "ANONYMIZED_TELEMETRY": "False",
    }
)


# ---------------------------------------------------------------- embeddings locais
_PALAVRAS_IGNORADAS = {
    "a", "o", "as", "os", "e", "de", "do", "da", "dos", "das", "em", "no", "na", "para",
    "por", "com", "um", "uma", "que", "qual", "quais", "se", "ao",
}


def vetor_de_palavras(texto: str, dimensao: int = 256):
    """Vetor normalizado com a contagem das palavras (espalhadas por hash)."""
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    vetor = [0.0] * dimensao
    for palavra in re.findall(r"\w+", texto):
        if palavra not in _PALAVRAS_IGNORADAS:
            vetor[int(hashlib.md5(palavra.encode()).hexdigest(), 16) % dimensao] += 1.0
    norma = math.sqrt(sum(x * x for x in vetor)) or 1.0
    return [x / norma for x in vetor]


TEXTOS_EMBEDDADOS = []  # textos enviados para "a OpenAI", para os testes conferirem


@pytest.fixture(autouse=True)
def embeddings_locais(monkeypatch):
    from langchain_openai import OpenAIEmbeddings

    def documentos(self, textos, *args, **kwargs):
        TEXTOS_EMBEDDADOS.extend(textos)
        return [vetor_de_palavras(t) for t in textos]

    monkeypatch.setattr(OpenAIEmbeddings, "embed_documents", documentos)
    monkeypatch.setattr(OpenAIEmbeddings, "embed_query", lambda self, texto, *a, **k: vetor_de_palavras(texto))
    TEXTOS_EMBEDDADOS.clear()
    yield


# ---------------------------------------------------------------- banco de dados
TITULOS = {
    1: "MPES — Edital SPGA nº 123/2026 — 30º Processo de Seleção de Estagiários de Pós-Graduação",
    2: "MPES — Edital SPGA nº 124/2026 — Estágio de graduação em Direito — Venda Nova do Imigrante",
    3: "MPES — Edital SPGA nº 100/2026 — 43º Processo de Seleção de Estagiários de Graduação (regras gerais)",
    4: "Governo do ES — Edital de Inscrições Seger nº 021/2026 — Programa Jovens Valores 2026 (versão 2, 15/07/2026)",
    5: "MPES — Edital SPGA nº 125/2026 — Estágio de graduação em Direito — Aracruz, Conceição do Castelo e Viana",
}


@pytest.fixture
def banco():
    """Banco limpo, com os 5 editais (o 125 regido pelo 100), um documento não vetorizado,
    duas estudantes e vagas abertas, fechadas e sugeridas pela IA."""
    from datetime import datetime

    from database.connection import Base, SessionLocal, engine
    from database.models import (
        Administrador,
        Candidatura,
        DocumentoInstitucional,
        Estudante,
        MensagemHistorico,
        Vaga,
    )

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        db.add(Administrador(id_admin=1, nome="Admin", email="admin@agencia.com"))
        db.flush()
        for id_documento, titulo in TITULOS.items():
            db.add(DocumentoInstitucional(
                id_documento=id_documento, id_admin=1, titulo=titulo, tipo="edital",
                caminho_arquivo=f"edital{id_documento}.pdf", status_vetorizacao=True,
                id_documento_base=3 if id_documento == 5 else None,
            ))
        db.add(DocumentoInstitucional(
            id_documento=6, id_admin=1, titulo="Regulamento ainda não vetorizado", tipo="regulamento",
            caminho_arquivo="regulamento.pdf", status_vetorizacao=False,
        ))
        db.add_all([
            Estudante(id_estudante=1, nome="Ana Souza", email="ana@exemplo.com", curso="Direito",
                      perfil_habilidades="Pesquisa jurídica"),
            Estudante(id_estudante=2, nome="Bruno Lima", email="bruno@exemplo.com", curso="Administração"),
        ])
        db.flush()
        db.add_all([
            Vaga(id_vaga=1, id_admin=1, id_documento=5, titulo="Estágio em Direito — Aracruz (MPES)",
                 descricao="Bolsa-auxílio: R$ 1.100,00.", requisitos="3º período.", status="aberta",
                 gerada_por_ia=False, data_criacao=datetime(2026, 9, 24)),
            Vaga(id_vaga=2, id_admin=1, id_documento=1, titulo="Estágio de pós-graduação em Direito (MPES)",
                 descricao="Bolsa-auxílio: R$ 1.900,00.", status="fechada", gerada_por_ia=False,
                 data_criacao=datetime(2026, 9, 21)),
            Vaga(id_vaga=3, id_admin=1, id_documento=5, titulo="Vaga sugerida pela IA ainda não revisada",
                 descricao="Rascunho.", status="pausada", gerada_por_ia=True,
                 data_criacao=datetime(2026, 9, 25)),
            Vaga(id_vaga=4, id_admin=1, titulo="Estágio em empresa parceira", descricao="Sem edital.",
                 status="aberta", gerada_por_ia=False, data_criacao=datetime(2026, 9, 1)),
        ])
        db.flush()
        db.add(Candidatura(id_estudante=1, id_vaga=1, status="em_analise", data_inscricao=datetime(2026, 9, 30)))
        db.add(MensagemHistorico(id_estudante=2, id_sessao="sessao-bruno", remetente="estudante",
                                 conteudo="Mensagem de outra pessoa"))
        db.commit()
    yield


# ---------------------------------------------------------------- ChromaDB
@pytest.fixture
def colecao_vazia():
    """Coleção do ChromaDB sem nenhum trecho (os testes que gravam começam do zero).
    Devolve a coleção, para os testes conferirem o que foi gravado."""
    from langchain_chroma import Chroma

    from rag.embeddings import CHROMA_PERSIST_DIR, NOME_COLECAO

    colecao = Chroma(collection_name=NOME_COLECAO, persist_directory=CHROMA_PERSIST_DIR)._collection
    ids = colecao.get()["ids"]
    if ids:
        colecao.delete(ids=ids)
    yield colecao


@pytest.fixture
def pdf_no_upload():
    """Copia um PDF para a pasta de uploads permitida e devolve o caminho."""

    def copiar(origem: Path, nome: str = None) -> Path:
        destino = PASTA_UPLOADS / (nome or origem.name)
        shutil.copy(origem, destino)
        return destino

    return copiar
