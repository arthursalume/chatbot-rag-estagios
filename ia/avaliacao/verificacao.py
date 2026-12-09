"""
Verificação automática das respostas da avaliação.

É só um apoio à correção manual: confere se a resposta contém os termos-chave da
resposta esperada (ex.: "865,21") ou, nas perguntas sem resposta na base, se o
sistema admitiu não ter a informação. A nota que vale para o TCC é a da planilha,
dada por uma pessoa.
"""

import re
import unicodedata
from typing import Dict, List, Sequence

# Formas de admitir que a informação não está disponível (já normalizadas).
PADROES_SEM_INFORMACAO = [
    r"nao (tenho|possuo|disponho de|encontrei|localizei|ha|existe|existem|consta|constam|sei)\b",
    r"nao (esta|estao) (disponivel|disponiveis|nos documentos|presente)",
    r"nao (e|foi) possivel (encontrar|informar|responder)",
    r"nao (menciona|mencionam|informa|informam|traz|trazem|especifica|especificam)\b",
    r"sem informac",
    r"nenhum resultado",
]


def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos e com espaços simples ("1º" vira "1o")."""
    texto = texto.replace("º", "o").replace("°", "o").replace("ª", "a")
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto.lower()).strip()


def _contem(texto_normalizado: str, termo: str) -> bool:
    termo = normalizar(termo)
    # Fronteira só no início do termo: "3o" não casa com "43o", mas "encerr"
    # continua casando com "encerradas".
    inicio = r"\b" if termo[:1].isalnum() else ""
    return re.search(inicio + re.escape(termo), texto_normalizado) is not None


def admitiu_nao_saber(resposta: str) -> bool:
    texto = normalizar(resposta)
    return any(re.search(padrao, texto) for padrao in PADROES_SEM_INFORMACAO)


def verificar_resposta(pergunta: Dict, resposta: str) -> str:
    """
    "OK" quando a resposta passa na verificação automática; senão, explica o que
    faltou. Perguntas com "sem_resposta" passam quando o sistema admite não saber.
    """
    if pergunta.get("sem_resposta"):
        return "OK" if admitiu_nao_saber(resposta) else "não admitiu falta de informação"

    texto = normalizar(resposta)
    grupos: Sequence[List[str]] = pergunta.get("termos", [])
    faltando = [grupo[0] for grupo in grupos if not any(_contem(texto, t) for t in grupo)]
    if not faltando:
        return "OK"
    return "faltou: " + "; ".join(faltando)
