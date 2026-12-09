"""
Endpoint POST /vetorizar (Fluxo A da Especificação Técnica) e POST /remover-vetores.

Parte da classe APIEndpointRouter do Diagrama de Classes (Figura 3): recebe
{id_documento, caminho_arquivo} do módulo PHP, aciona o ProcessadorDocumento
(extração + chunking) e o MotorEmbedding (embeddings + ChromaDB) e devolve
{sucesso, mensagem}, que o PHP usa para atualizar o status no MySQL.

O /remover-vetores apaga do ChromaDB os trechos de um documento excluído no painel.
"""

import asyncio
import logging
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pypdf.errors import PdfReadError

from database.orm import ConsultaDadosEstruturados
from rag.embeddings import MotorEmbedding
from routers.erros_openai import ERROS_OPENAI, mensagem_erro_openai
from routers.schemas import (
    RemoverVetoresRequest,
    RemoverVetoresResponse,
    VetorizarRequest,
    VetorizarResponse,
)
from utils.caminhos import resolver_caminho_pdf
from utils.pdf_processor import ProcessadorDocumento

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Vetorização"])


class TextoNaoExtraidoError(Exception):
    """O PDF é válido, mas não contém texto extraível (ex.: PDF escaneado)."""


@lru_cache
def _get_processador() -> ProcessadorDocumento:
    return ProcessadorDocumento()


@lru_cache
def _get_motor() -> MotorEmbedding:
    # Criado sob demanda (e uma única vez): evita reconectar ao ChromaDB a cada
    # requisição e não derruba a API na inicialização se a chave da OpenAI faltar.
    return MotorEmbedding()


def _titulo_do_documento(id_documento: int) -> str:
    """Título cadastrado no painel; vazio se não existir ou se o banco falhar."""
    try:
        return ConsultaDadosEstruturados().titulo_documento(id_documento) or ""
    except Exception:
        logger.warning("Título do documento %s indisponível; vetorizando sem ele.", id_documento, exc_info=True)
        return ""


def _com_cabecalho(titulo: str, chunk: str) -> str:
    """
    Texto usado no embedding: o trecho precedido do título do documento.

    Muitos trechos não dizem de qual edital são (o número do edital 125, por
    exemplo, nem aparece no texto extraído do PDF, só no título cadastrado). Com o
    título junto, a busca semântica encontra os trechos certos em perguntas como
    "qual o prazo do edital 125?". O ChromaDB guarda o trecho original, sem o título,
    porque o RAGPipeline já identifica a origem de cada trecho no prompt.
    """
    return f"{titulo}\n\n{chunk}" if titulo else chunk


def _vetorizar_documento(id_documento: int, caminho: Path) -> int:
    """Executa o Fluxo A completo (bloqueante). Retorna a qtd. de chunks salvos."""
    processador = _get_processador()
    motor = _get_motor()

    texto = processador.extrair_texto_de_pdf(str(caminho))
    if not texto.strip():
        raise TextoNaoExtraidoError()

    chunks = processador.segmentar_em_chunks(texto)
    titulo = _titulo_do_documento(id_documento)
    vetores = motor.gerar_embeddings([_com_cabecalho(titulo, c) for c in chunks])

    # Só depois de gerar os vetores com sucesso removemos a versão anterior do
    # documento (re-vetorização): se a OpenAI falhar, os dados antigos ficam intactos.
    motor.remover_documento(id_documento)
    return motor.salvar_no_chromadb(chunks, vetores, id_documento)


@router.post("/vetorizar", response_model=VetorizarResponse)
async def post_vetorizar(request: VetorizarRequest) -> VetorizarResponse:
    """Extrai, segmenta, vetoriza e armazena um PDF institucional no ChromaDB."""
    caminho = resolver_caminho_pdf(request.caminho_arquivo)

    try:
        # A leitura do PDF e a OpenAI usam chamadas bloqueantes; to_thread as executa fora
        # do event loop para a API continuar atendendo outras requisições (RNF02).
        quantidade = await asyncio.to_thread(_vetorizar_documento, request.id_documento, caminho)
    except TextoNaoExtraidoError:
        raise HTTPException(
            status_code=422,
            detail="Não foi possível extrair texto do PDF (pode ser um documento escaneado).",
        )
    except PdfReadError:
        raise HTTPException(
            status_code=422, detail="PDF inválido, corrompido ou protegido por senha."
        )
    except ERROS_OPENAI as erro:
        # Os vetores antigos do documento continuam no ChromaDB (ver _vetorizar_documento).
        logger.exception("Falha na OpenAI ao vetorizar o documento %s", request.id_documento)
        raise HTTPException(status_code=503, detail=mensagem_erro_openai(erro))
    except Exception:
        logger.exception("Falha ao vetorizar o documento %s", request.id_documento)
        raise HTTPException(
            status_code=500, detail="Erro interno ao vetorizar o documento."
        )

    logger.info("Documento %s vetorizado: %d trecho(s) no ChromaDB.", request.id_documento, quantidade)
    return VetorizarResponse(
        sucesso=True,
        mensagem="Documento vetorizado e armazenado no ChromaDB com sucesso.",
    )


@router.post("/remover-vetores", response_model=RemoverVetoresResponse)
async def post_remover_vetores(request: RemoverVetoresRequest) -> RemoverVetoresResponse:
    """Remove do ChromaDB os trechos de um documento excluído no painel."""
    try:
        removidos = await asyncio.to_thread(_get_motor().remover_documento, request.id_documento)
    except Exception:
        logger.exception("Falha ao remover os vetores do documento %s", request.id_documento)
        raise HTTPException(
            status_code=500, detail="Erro interno ao remover os vetores do documento."
        )

    logger.info("Documento %s excluído: %d trecho(s) removido(s) do ChromaDB.", request.id_documento, removidos)
    return RemoverVetoresResponse(
        sucesso=True,
        mensagem=f"{removidos} trecho(s) removido(s) do ChromaDB.",
        trechos_removidos=removidos,
    )
