"""
Executa a avaliação do chatbot (seção 3.3 do TCC) e gera a planilha para correção.

Para cada pergunta de avaliacao/perguntas.json, obtém a resposta de:
  1. RAG (sistema proposto): o ChatbotService real (ChromaDB + MySQL + GPT-4o-mini);
  2. Busca por palavras-chave: BM25 sobre os mesmos trechos do ChromaDB;
  3. LLM sem RAG: o GPT-4o-mini sozinho, sem documentos (pode ser desligado).

Grava em avaliacao/resultados/ uma planilha .xlsx (para dar as notas) e um .json
com as respostas brutas. Não grava nada no banco: cada pergunta usa uma sessão nova
e o histórico só é lido.

Uso, na pasta ia/ com o venv ativo (e os documentos já vetorizados pelo painel):
    python avaliacao/executar.py
    python avaliacao/executar.py --apenas P01,P26     # teste rápido
    python avaliacao/executar.py --sem-llm-pura       # só RAG x palavras-chave
    python avaliacao/executar.py --perguntas avaliacao/perguntas_validacao.json
"""

import argparse
import json
import logging
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

PASTA_IA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA_IA))

import openai  # noqa: E402
from langchain_core.output_parsers import StrOutputParser  # noqa: E402
from langchain_core.prompts import ChatPromptTemplate  # noqa: E402
from langchain_openai import ChatOpenAI  # noqa: E402

from avaliacao.busca_palavras_chave import (  # noqa: E402
    BuscaPalavrasChave,
    carregar_trechos,
    formatar_resultado,
)
from avaliacao.planilha import gerar_planilha  # noqa: E402
from avaliacao.verificacao import verificar_resposta  # noqa: E402
from database.orm import ConsultaDadosEstruturados  # noqa: E402
from rag.pipeline import RAGPipeline  # noqa: E402
from sqlalchemy.exc import InterfaceError, OperationalError  # noqa: E402
from services.chatbot_service import MODELO_PADRAO, ChatbotService  # noqa: E402

SISTEMA_RAG = "RAG (sistema proposto)"
SISTEMA_BUSCA = "Busca por palavras-chave"
SISTEMA_LLM = "LLM sem RAG"

# Mesmo papel e mesmas orientações gerais do chatbot, mas sem nenhum documento:
# a diferença entre os dois sistemas é só o contexto recuperado.
PROMPT_LLM_PURA = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "Você é o assistente virtual de atendimento de uma agência de estágios do Espírito "
            "Santo e conversa com estudantes. Responda em português do Brasil, de forma clara e "
            "objetiva, em texto simples. Data de hoje: {data_hoje}. Se não souber a resposta, "
            "diga que não tem essa informação.",
        ),
        ("human", "{pergunta}"),
    ]
)


class RAGComRegistro(RAGPipeline):
    """RAGPipeline que guarda os trechos da última busca, para a planilha."""

    def __init__(self):
        super().__init__()
        self.ultima_busca: List[Tuple[int, float]] = []

    def recuperar_trechos(self, pergunta, ids_documentos=None, k=None):
        resultados = super().recuperar_trechos(pergunta, ids_documentos, k=k)
        # Pode haver mais de uma busca por pergunta (edital citado + complemento).
        self.ultima_busca += [(int(doc.metadata.get("id_documento", 0)), float(dist)) for doc, dist in resultados]
        return resultados


def _titulo_curto(titulo: str) -> str:
    """'MPES — Edital SPGA nº 124/2026 — Estágio...' vira 'MPES — Edital SPGA nº 124/2026'."""
    partes = [p.strip() for p in titulo.split("—")]
    return " — ".join(partes[:2]) if len(partes) > 1 else titulo


class AvaliacaoInterrompida(Exception):
    """Falha que derrubaria todas as perguntas seguintes (banco ou OpenAI fora do ar)."""


def _motivo_para_interromper(erro: Exception) -> Optional[str]:
    if isinstance(erro, (OperationalError, InterfaceError)):
        return "o banco de dados parou de responder. Confira se o MariaDB está ligado."
    if isinstance(erro, (openai.AuthenticationError, openai.PermissionDeniedError)):
        return "a OpenAI recusou a chave. Confira a OPENAI_API_KEY no arquivo .env."
    if isinstance(erro, openai.APIConnectionError) and not isinstance(erro, openai.APITimeoutError):
        return "sem conexão com a OpenAI. Confira a internet."
    return None


def _cronometrar(funcao: Callable[[], str]) -> Tuple[str, Optional[float]]:
    inicio = time.perf_counter()
    try:
        resposta = funcao()
    except Exception as erro:
        motivo = _motivo_para_interromper(erro)
        if motivo:
            raise AvaliacaoInterrompida(motivo) from erro
        # Erro só desta pergunta: registra na planilha e segue para a próxima.
        logging.getLogger(__name__).exception("Falha ao responder")
        return f"ERRO: {type(erro).__name__}: {erro}", None
    return resposta, round(time.perf_counter() - inicio, 2)


def carregar_perguntas(caminho: Path, apenas: Optional[Sequence[str]]) -> Tuple[List[Dict], Dict[str, str]]:
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    perguntas = dados["perguntas"]
    categorias = dados["categorias"]

    ids = [p["id"] for p in perguntas]
    if len(ids) != len(set(ids)):
        raise SystemExit("perguntas.json tem IDs repetidos.")
    for p in perguntas:
        if p["categoria"] not in categorias:
            raise SystemExit(f"{p['id']}: categoria desconhecida '{p['categoria']}'.")
        if not p.get("sem_resposta") and not p.get("termos"):
            raise SystemExit(f"{p['id']}: informe 'termos' ou 'sem_resposta'.")

    if apenas:
        desconhecidos = set(apenas) - set(ids)
        if desconhecidos:
            raise SystemExit(f"IDs não encontrados em perguntas.json: {', '.join(sorted(desconhecidos))}")
        perguntas = [p for p in perguntas if p["id"] in apenas]
    return perguntas, categorias


def main() -> None:
    parser = argparse.ArgumentParser(description="Avaliação do chatbot RAG (seção 3.3 do TCC).")
    parser.add_argument("--id-estudante", type=int, default=1,
                        help="estudante cadastrado usado nas perguntas ao chatbot (padrão: 1)")
    parser.add_argument("--perguntas", default=str(PASTA_IA / "avaliacao" / "perguntas.json"))
    parser.add_argument("--apenas", default="", help="IDs separados por vírgula (ex.: P01,P26)")
    parser.add_argument("--sem-llm-pura", action="store_true", help="não executa o sistema 'LLM sem RAG'")
    parser.add_argument("--saida", default=str(PASTA_IA / "avaliacao" / "resultados"))
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY não definida: confira o arquivo .env da pasta ia/.")

    apenas = [i.strip().upper() for i in args.apenas.split(",") if i.strip()]
    perguntas, categorias = carregar_perguntas(Path(args.perguntas), apenas)

    consulta = ConsultaDadosEstruturados()
    if not consulta.estudante_existe(args.id_estudante):
        raise SystemExit(f"Estudante {args.id_estudante} não existe no banco. Use --id-estudante.")
    documentos = consulta.documentos_ativos()
    if not documentos:
        raise SystemExit("Nenhum documento vetorizado. Vetorize os editais pelo painel antes de avaliar.")

    trechos = carregar_trechos(documentos)
    if not trechos:
        raise SystemExit("O ChromaDB não tem trechos dos documentos ativos. Revetorize os editais pelo painel.")
    busca = BuscaPalavrasChave(trechos)

    rag = RAGComRegistro()
    chatbot = ChatbotService(rag=rag, consulta=consulta)
    modelo = os.getenv("OPENAI_CHAT_MODEL", MODELO_PADRAO)
    llm_pura = None
    if not args.sem_llm_pura:
        llm_pura = PROMPT_LLM_PURA | ChatOpenAI(model=modelo, temperature=0, timeout=30, max_retries=2) | StrOutputParser()

    sistemas = [SISTEMA_RAG, SISTEMA_BUSCA] + ([] if args.sem_llm_pura else [SISTEMA_LLM])
    inicio_execucao = datetime.now()
    print(f"Documentos ativos: {len(documentos)} | trechos no ChromaDB: {len(trechos)} | "
          f"perguntas: {len(perguntas)} | sistemas: {len(sistemas)}\n")

    linhas: List[Dict] = []
    try:
        for numero, p in enumerate(perguntas, start=1):
            print(f"[{numero:02d}/{len(perguntas)}] {p['id']} {p['pergunta']}")
            base = {
                "id": p["id"],
                "categoria": categorias[p["categoria"]],
                "pergunta": p["pergunta"],
                "resposta_esperada": p["resposta_esperada"],
                "fonte": p["fonte"],
            }

            # 1. RAG: sessão própria por pergunta, para nenhuma resposta influenciar a outra.
            rag.ultima_busca = []
            sessao = f"avaliacao-{inicio_execucao:%Y%m%d%H%M%S}-{p['id']}"
            resposta, tempo = _cronometrar(lambda: chatbot.processar_mensagem(p["pergunta"], sessao, args.id_estudante))
            usados = [
                f"{_titulo_curto(documentos.get(i, f'documento #{i}'))} (distância {d:.2f})"
                + ("" if d <= rag.distancia_maxima else " — descartado")
                for i, d in rag.ultima_busca
            ]
            linhas.append({**base, "sistema": SISTEMA_RAG, "resposta": resposta, "tempo": tempo,
                           "documentos": "\n".join(usados),
                           "verificacao": "erro" if tempo is None else verificar_resposta(p, resposta)})

            # 2. Busca por palavras-chave (o primeiro resultado é a resposta).
            inicio = time.perf_counter()
            resultados = busca.buscar(p["pergunta"], k=3)
            tempo_busca = round(time.perf_counter() - inicio, 3)
            resposta_busca = formatar_resultado(resultados, documentos)
            if p.get("sem_resposta"):
                # Na busca, só "nenhum resultado" conta como admitir que não há a informação.
                verificacao = "OK" if not resultados else "mostrou um trecho"
            else:
                verificacao = verificar_resposta(p, resposta_busca)
            linhas.append({**base, "sistema": SISTEMA_BUSCA, "resposta": resposta_busca, "tempo": tempo_busca,
                           "documentos": "\n".join(
                               f"{_titulo_curto(documentos.get(t.id_documento, ''))} (BM25 {pont:.1f})"
                               for t, pont in resultados),
                           "verificacao": verificacao})

            # 3. LLM sem RAG.
            if llm_pura is not None:
                resposta, tempo = _cronometrar(lambda: llm_pura.invoke(
                    {"pergunta": p["pergunta"], "data_hoje": date.today().strftime("%d/%m/%Y")}).strip())
                linhas.append({**base, "sistema": SISTEMA_LLM, "resposta": resposta, "tempo": tempo,
                               "documentos": "(nenhum)",
                               "verificacao": "erro" if tempo is None else verificar_resposta(p, resposta)})

            for linha in linhas[-len(sistemas):]:
                print(f"     {linha['sistema']:<26} {linha['verificacao']}")
    except AvaliacaoInterrompida as erro:
        # Sem isso, uma queda do banco gerava um erro por pergunta, todos iguais.
        raise SystemExit(f"\nAvaliação interrompida na pergunta {p['id']}: {erro}\n"
                         "Nenhuma planilha foi gravada; resolva o problema e rode de novo.")

    pasta = Path(args.saida)
    pasta.mkdir(parents=True, exist_ok=True)
    # Conjuntos além do principal ganham o nome no arquivo (ex.: avaliacao_validacao_...).
    conjunto = Path(args.perguntas).stem.replace("perguntas", "").strip("_")
    nome = f"avaliacao_{conjunto + '_' if conjunto else ''}{inicio_execucao:%Y-%m-%d_%H%M}"
    metadados = {
        "Data da execução": inicio_execucao.strftime("%d/%m/%Y %H:%M"),
        "Modelo de linguagem": modelo,
        "Modelo de embeddings": "text-embedding-3-small",
        "Trechos por busca (RAG_K)": str(rag.k),
        "Distância máxima (RAG_DISTANCIA_MAXIMA)": str(rag.distancia_maxima),
        "Documentos ativos": "; ".join(_titulo_curto(t) for t in documentos.values()),
        "Trechos no ChromaDB": str(len(trechos)),
        "Estudante usado no chatbot": f"id {args.id_estudante}",
        "Perguntas": f"{len(perguntas)} ({Path(args.perguntas).name})",
    }
    gerar_planilha(str(pasta / f"{nome}.xlsx"), perguntas, categorias, sistemas, linhas, metadados)
    (pasta / f"{nome}.json").write_text(
        json.dumps({"metadados": metadados, "respostas": linhas}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\nVerificação automática (apoio; a nota final é a da planilha):")
    for sistema in sistemas:
        do_sistema = [l for l in linhas if l["sistema"] == sistema]
        ok = sum(1 for l in do_sistema if l["verificacao"] == "OK")
        tempos = [l["tempo"] for l in do_sistema if l["tempo"] is not None]
        media = sum(tempos) / len(tempos) if tempos else 0
        print(f"  {sistema:<26} {ok}/{len(do_sistema)} OK | tempo médio {media:.2f} s")
    erros = sum(1 for l in linhas if l["verificacao"] == "erro")
    if erros:
        print(f"\nAtenção: {erros} resposta(s) com erro. Veja a coluna 'Resposta obtida' e rode de novo se precisar.")
    print(f"\nPlanilha: {pasta / (nome + '.xlsx')}")


if __name__ == "__main__":
    main()
