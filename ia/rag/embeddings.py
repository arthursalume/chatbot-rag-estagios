"""
MotorEmbedding: geração de embeddings via OpenAI e persistência no ChromaDB.

Corresponde à classe MotorEmbedding do Diagrama de Classes (Figura 3), que
define dois métodos separados: gerarEmbeddings() e salvarNoChromaDB().
Mantemos essa separação aqui (em vez de deixar o LangChain gerar o embedding
"escondido" dentro de um único add_texts) para casar exatamente com o
diagrama já aprovado na Metodologia do TCC.
"""

import os
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_openai import OpenAIEmbeddings

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Pasta dos vetores. Um valor relativo é resolvido a partir da pasta ia/ (e não
# de onde o comando foi executado), para os dados ficarem sempre no mesmo lugar.
_chroma_dir = Path(os.getenv("CHROMA_PERSIST_DIR") or "chroma_data")
CHROMA_PERSIST_DIR = str(_chroma_dir if _chroma_dir.is_absolute() else BASE_DIR / _chroma_dir)

# Nome da coleção do ChromaDB. Compartilhado com o RAGPipeline (rag/pipeline.py),
# que lê da MESMA coleção onde o MotorEmbedding grava: se divergirem, a busca
# semântica não encontraria nada.
NOME_COLECAO = "documentos_institucionais"


class MotorEmbedding:
    """Gera embeddings com text-embedding-3-small e persiste no ChromaDB."""

    def __init__(self):
        self._modelo = "text-embedding-3-small"
        # Limite por requisição à OpenAI (o padrão do cliente é de 10 minutos). Os
        # trechos de um edital vão em poucas requisições, de alguns segundos cada.
        self._embeddings = OpenAIEmbeddings(model=self._modelo, timeout=60, max_retries=2)
        self._vectorstore = Chroma(
            collection_name=NOME_COLECAO,
            embedding_function=self._embeddings,
            persist_directory=CHROMA_PERSIST_DIR,
        )

    def gerar_embeddings(self, chunks: List[str]) -> List[List[float]]:
        """Gera os vetores numéricos para uma lista de chunks de texto."""
        if not chunks:
            return []
        return self._embeddings.embed_documents(chunks)

    def remover_documento(self, id_documento: int) -> int:
        """
        Remove do ChromaDB todos os chunks de um documento e retorna quantos eram.

        Usado ao re-vetorizar um documento atualizado (sem isso, os IDs antigos
        doc{id}_chunk{i} seriam ignorados pelo Chroma e sobrariam chunks
        desatualizados caso a nova versão tenha menos trechos que a anterior) e
        quando o documento é excluído no painel (POST /remover-vetores).
        """
        colecao = self._vectorstore._collection
        quantidade = len(colecao.get(where={"id_documento": id_documento}, include=[])["ids"])
        colecao.delete(where={"id_documento": id_documento})
        return quantidade

    def salvar_no_chromadb(
        self, chunks: List[str], vetores: List[List[float]], id_documento: int
    ) -> int:
        """
        Persiste os chunks e seus vetores (já calculados por gerar_embeddings)
        no ChromaDB, associando cada um ao id_documento de origem via metadata.

        Usa o cliente interno do Chroma para gravar os embeddings já prontos,
        evitando recalculá-los (o que geraria uma segunda chamada à OpenAI
        desnecessária e cobrança em dobro).

        Retorna a quantidade de chunks persistidos.
        """
        if not chunks:
            return 0

        metadatas = [{"id_documento": id_documento} for _ in chunks]
        ids = [f"doc{id_documento}_chunk{i}" for i in range(len(chunks))]

        self._vectorstore._collection.add(
            documents=chunks,
            embeddings=vetores,
            metadatas=metadatas,
            ids=ids,
        )
        return len(chunks)
