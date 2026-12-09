"""
Busca tradicional por palavras-chave (BM25), usada como base de comparação.

A seção 3.3 do TCC compara o chatbot com uma busca por palavras-chave. Para a
comparação ser justa, a busca usa os MESMOS trechos (chunks) que o RAG, lidos do
ChromaDB, e devolve o trecho com mais palavras em comum com a pergunta, como faria
um campo de busca num portal. O ranqueamento é o BM25, o mesmo usado por padrão em
motores de busca como Elasticsearch e Lucene: valoriza palavras raras na base
(ex.: "Aracruz") e dá pouco peso às muito comuns (ex.: "estágio").
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Mapping, Sequence, Tuple

from langchain_chroma import Chroma

from avaliacao.verificacao import normalizar
from rag.embeddings import CHROMA_PERSIST_DIR, NOME_COLECAO

# Palavras muito frequentes do português, que não ajudam a achar o trecho certo.
STOPWORDS = set(
    """
    a ao aos as ate com como da das de dei do dos e ela elas ele eles em entre era
    essa esse esta estao este eu foi ha isso isto ja la lhe mais mas me mesmo meu
    minha na nas nem no nos nossa nosso num numa o os ou para pela pelas pelo pelos
    por qual quais quando que quem se sem ser seu sua suas seus so sobre tambem tem
    tenho ter um uma umas uns voce vou vai sao posso pode podem preciso quanto
    quantos quantas onde ainda depois
    """.split()
)


@dataclass
class Trecho:
    id_documento: int
    texto: str
    titulo: str = ""


def tokenizar(texto: str) -> List[str]:
    return [t for t in re.findall(r"[a-z0-9]+", normalizar(texto)) if t not in STOPWORDS]


def carregar_trechos(titulos: Mapping[int, str]) -> List[Trecho]:
    """Lê do ChromaDB os trechos dos documentos indicados ({id: título}), sem chamar a OpenAI."""
    ids_documentos = list(titulos)
    if not ids_documentos:
        return []
    # Mesma forma de abrir a coleção usada pelo RAGPipeline; get() não gera embeddings.
    colecao = Chroma(collection_name=NOME_COLECAO, persist_directory=CHROMA_PERSIST_DIR)
    dados = colecao.get(
        where={"id_documento": {"$in": [int(i) for i in ids_documentos]}},
        include=["documents", "metadatas"],
    )
    return [
        Trecho(id_documento=int(meta["id_documento"]), texto=texto,
               titulo=titulos.get(int(meta["id_documento"]), ""))
        for texto, meta in zip(dados["documents"], dados["metadatas"])
    ]


class BuscaPalavrasChave:
    """Índice BM25 em memória sobre os trechos dos documentos."""

    def __init__(self, trechos: Sequence[Trecho], k1: float = 1.5, b: float = 0.75):
        self._trechos = list(trechos)
        self._k1 = k1
        self._b = b
        # O título entra no índice, assim como entra no embedding do RAG (ver
        # routers/vetorizar.py): as duas buscas têm a mesma informação disponível.
        self._frequencias = [Counter(tokenizar(f"{t.titulo} {t.texto}")) for t in self._trechos]
        self._tamanhos = [sum(f.values()) for f in self._frequencias]
        self._tamanho_medio = (sum(self._tamanhos) / len(self._tamanhos)) if self._tamanhos else 0.0

        # Em quantos trechos cada palavra aparece (para o peso IDF).
        documentos_por_termo: Counter = Counter()
        for frequencia in self._frequencias:
            documentos_por_termo.update(frequencia.keys())
        total = len(self._trechos)
        self._idf: Dict[str, float] = {
            termo: math.log(1 + (total - n + 0.5) / (n + 0.5))
            for termo, n in documentos_por_termo.items()
        }

    def __len__(self) -> int:
        return len(self._trechos)

    def buscar(self, pergunta: str, k: int = 3) -> List[Tuple[Trecho, float]]:
        """Os k trechos com maior pontuação BM25 (só os que têm alguma palavra em comum)."""
        termos = tokenizar(pergunta)
        pontuacoes = []
        for indice, frequencia in enumerate(self._frequencias):
            pontuacao = 0.0
            for termo in termos:
                f = frequencia.get(termo, 0)
                if not f:
                    continue
                normalizacao = 1 - self._b + self._b * self._tamanhos[indice] / self._tamanho_medio
                pontuacao += self._idf[termo] * f * (self._k1 + 1) / (f + self._k1 * normalizacao)
            if pontuacao > 0:
                pontuacoes.append((pontuacao, indice))
        pontuacoes.sort(key=lambda par: par[0], reverse=True)
        return [(self._trechos[i], p) for p, i in pontuacoes[:k]]


def formatar_resultado(
    resultados: Sequence[Tuple[Trecho, float]], titulos: Mapping[int, str]
) -> str:
    """O primeiro resultado, como o estudante o veria no topo da busca."""
    if not resultados:
        return "Nenhum resultado encontrado."
    trecho, _pontuacao = resultados[0]
    titulo = titulos.get(trecho.id_documento, f"documento #{trecho.id_documento}")
    # As quebras de linha do PDF (uma por célula de tabela) viram espaços, para o
    # trecho ficar legível na planilha.
    return f"[{titulo}] " + " ".join(trecho.texto.split())
