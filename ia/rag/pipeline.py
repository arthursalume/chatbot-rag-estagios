"""
RAGPipeline: busca semântica nos documentos institucionais (ChromaDB + LangChain).

Corresponde à classe RAGPipeline do Diagrama de Classes (Figura 3). É a etapa
"R" (Retrieval) do RAG: dada a pergunta do estudante, recupera os trechos de
documentos (editais, regulamentos...) mais parecidos em significado com ela.
Esses trechos entram no prompt da LLM, que é o que ancora a resposta em
informação real e reduz alucinações (RF03).
"""

import os
import re
import unicodedata
from pathlib import Path
from typing import List, Mapping, Optional, Sequence, Set, Tuple

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings

from rag.embeddings import CHROMA_PERSIST_DIR, NOME_COLECAO

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Quantos trechos, no máximo, são recuperados por pergunta. Com vários editais
# extensos na base, 6 trechos (~6 mil caracteres) cobrem melhor as perguntas sem
# pesar no prompt. Ajustável com RAG_K no .env.
K_PADRAO = 6

# Distância máxima aceita entre a pergunta e um trecho. O ChromaDB usa distância
# L2 ao quadrado; como os embeddings da OpenAI têm tamanho 1, a distância vai de
# 0 (idêntico) a 4 (oposto), e textos sem relação ficam perto de 2. Trechos além
# do limite são descartados, para a LLM não receber "contexto" que não tem a ver
# com a pergunta. 1.5 só descarta o que é claramente fora do assunto. Na avaliação,
# nenhum trecho recuperado passou de 0.97, e as perguntas sem resposta na base ficaram
# na mesma faixa de distância das respondíveis: nenhum limite separaria as duas, e
# quem trata essas perguntas é a regra do prompt de admitir quando não souber (ver
# "Decisões de projeto" no README). Ajustável sem mexer no código, com
# RAG_DISTANCIA_MAXIMA no .env.
DISTANCIA_MAXIMA_PADRAO = 1.5

MENSAGEM_SEM_TRECHOS = "Nenhum trecho relevante encontrado nos documentos institucionais."

# Trechos extras dos documentos complementares (ex.: o edital de regras gerais que
# rege o edital citado na pergunta), somados aos k trechos principais.
K_COMPLEMENTAR = 2


# Formas de citar um edital pelo número, aplicadas ao texto já normalizado
# (minúsculas, sem acentos, "nº" vira "no"). Cada referência é (tipo, número):
#   ("edital", 125) <- "edital 125", "edital spga no 125", "125/2026", "no 021/2026",
#                      "editais 124 e 125"
#   ("processo", 43) <- "43o processo"
_PADROES_REFERENCIA = [
    ("edital", r"(?<![\d/])(\d{1,4})\s*/\s*(?:19|20)\d{2}\b"),
    ("edital", r"\bedita(?:l|is)\s+(\d{1,4})\b"),
    ("edital", r"\bedita(?:l|is)\b[^.?!]{0,40}?\b(?:e|ou)\s+(?:o\s+|do\s+)?(?:no\.?\s*)?(\d{2,4})\b"),
    ("edital", r"\bedital(?:\s+[a-z/]+){0,3}?\s+no\.?\s*(\d{1,4})\b"),
    ("processo", r"\b(\d{1,3})o\s+processo\b"),
]


def _normalizar(texto: str) -> str:
    texto = texto.replace("º", "o").replace("°", "o")
    texto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in texto if not unicodedata.combining(c)).lower()


def _referencias(texto: str) -> Set[Tuple[str, int]]:
    texto = _normalizar(texto)
    return {
        (tipo, int(numero))
        for tipo, padrao in _PADROES_REFERENCIA
        for numero in re.findall(padrao, texto)
    }


def documentos_citados(pergunta: str, titulos: Mapping[int, str]) -> List[int]:
    """
    Documentos que a pergunta cita pelo número ("edital 125", "nº 123/2026",
    "43º processo"), comparando com os números presentes nos títulos.

    A busca semântica confunde números parecidos (123, 124 e 125 têm embeddings
    quase iguais); quando o estudante cita o edital, a busca deve ficar nele.
    Retorna lista vazia se a pergunta não citar nenhum documento da base.
    """
    citadas = _referencias(pergunta)
    if not citadas:
        return []
    return sorted(i for i, titulo in titulos.items() if citadas & _referencias(titulo))


def _k_do_ambiente() -> int:
    try:
        valor = int(os.getenv("RAG_K") or K_PADRAO)
    except ValueError:
        return K_PADRAO
    return valor if valor > 0 else K_PADRAO


def _distancia_maxima_do_ambiente() -> float:
    valor = os.getenv("RAG_DISTANCIA_MAXIMA")
    if not valor:
        return DISTANCIA_MAXIMA_PADRAO
    try:
        return float(valor)
    except ValueError:
        return DISTANCIA_MAXIMA_PADRAO


class RAGPipeline:
    """Recupera, por similaridade semântica, trechos relevantes dos documentos."""

    def __init__(
        self, k: Optional[int] = None, distancia_maxima: Optional[float] = None
    ):
        self._k = k if k is not None else _k_do_ambiente()
        self._distancia_maxima = (
            distancia_maxima
            if distancia_maxima is not None
            else _distancia_maxima_do_ambiente()
        )
        # O embedding da pergunta costuma levar menos de 1 s. Sem timeout, o cliente da
        # OpenAI esperaria até 10 minutos se a API travasse, e a requisição continuaria
        # presa muito depois de o PHP desistir (IA_TIMEOUT, 60 s).
        self._embeddings = OpenAIEmbeddings(
            model="text-embedding-3-small", timeout=15, max_retries=2
        )
        self._vectorstore = Chroma(
            collection_name=NOME_COLECAO,
            embedding_function=self._embeddings,
            persist_directory=CHROMA_PERSIST_DIR,
        )

    @property
    def k(self) -> int:
        return self._k

    @property
    def distancia_maxima(self) -> float:
        return self._distancia_maxima

    def recuperar_trechos(
        self,
        pergunta: str,
        ids_documentos: Optional[Sequence[int]] = None,
        k: Optional[int] = None,
    ) -> List[Tuple[Document, float]]:
        """
        Busca os k trechos mais próximos da pergunta, SEM aplicar o limite de
        distância. Retorna pares (trecho, distância), do mais para o menos
        parecido. Usado para depuração e calibração (test_rag.py).

        Se ids_documentos for informado, busca apenas nos trechos desses
        documentos (lista vazia = nenhum documento disponível). Sem k, usa o
        k configurado (RAG_K).
        """
        k = k or self._k
        if not pergunta or not pergunta.strip():
            return []
        if ids_documentos is None:
            return self._vectorstore.similarity_search_with_score(pergunta, k=k)
        if not ids_documentos:
            return []
        return self._vectorstore.similarity_search_with_score(
            pergunta,
            k=k,
            filter={"id_documento": {"$in": [int(i) for i in ids_documentos]}},
        )

    def recuperar_contexto_semantico(
        self,
        pergunta: str,
        ids_documentos: Optional[Sequence[int]] = None,
        titulos: Optional[Mapping[int, str]] = None,
        ids_complementares: Optional[Sequence[int]] = None,
        k: Optional[int] = None,
    ) -> str:
        """
        Retorna os trechos relevantes já formatados em texto, prontos para o
        prompt da LLM (String, como no diagrama). Trechos acima do limite de
        distância são descartados; se sobrar nenhum, retorna uma mensagem
        explícita, para a LLM saber que não há base documental para responder.

        Com titulos ({id_documento: titulo}), cada trecho é identificado pelo
        título do documento: editais parecidos (mesmo órgão, textos quase
        iguais) não se confundem, e a LLM sabe de qual edital é cada valor.

        Com ids_complementares, além dos k trechos de ids_documentos entram até
        K_COMPLEMENTAR trechos desses outros documentos. Buscar tudo junto não
        serve: um edital extenso (ex.: o de regras gerais, com 68 trechos) ocupa
        todas as posições e o edital perguntado (10 trechos) fica de fora.
        """
        trechos = list(self.recuperar_trechos(pergunta, ids_documentos, k=k))
        if ids_complementares:
            trechos += self.recuperar_trechos(pergunta, ids_complementares, k=K_COMPLEMENTAR)
        relevantes = [
            (doc, dist)
            for doc, dist in trechos
            if dist <= self._distancia_maxima
        ]
        if not relevantes:
            return MENSAGEM_SEM_TRECHOS

        blocos = []
        for posicao, (doc, _distancia) in enumerate(relevantes, start=1):
            id_documento = doc.metadata.get("id_documento", "?")
            titulo = (titulos or {}).get(id_documento)
            origem = f"{titulo} (documento #{id_documento})" if titulo else f"documento #{id_documento}"
            blocos.append(f"[Trecho {posicao} | {origem}]\n{doc.page_content.strip()}")
        return "\n\n".join(blocos)
