"""
Endpoint POST /extrair-vagas.

Chamado pelo módulo PHP quando o administrador envia um edital: a LLM lê o
PDF (e o edital de regras gerais que o rege, se houver) e devolve as vagas
que ele oferece. O PHP as cria como "pausada", vinculadas ao edital, para
revisão do administrador antes de ficarem visíveis aos estudantes.

Códigos de erro (corpo sempre {sucesso: false, mensagem}):
  400  arquivo não é PDF ou está fora de UPLOADS_BASE_DIR
  404  arquivo não encontrado
  422  payload inválido · PDF corrompido, protegido ou sem texto
  502  a IA devolveu uma resposta fora do formato esperado
  503  OpenAI ou banco de dados indisponível, chave da OpenAI recusada ou conta sem créditos
  500  erro interno inesperado
"""

import asyncio
import logging
from functools import lru_cache
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from langchain_core.exceptions import OutputParserException
from openai import ContentFilterFinishReasonError, LengthFinishReasonError
from pydantic import ValidationError
from pypdf.errors import PdfReadError
from sqlalchemy.exc import InterfaceError, OperationalError

from database.orm import ConsultaDadosEstruturados
from routers.erros_openai import ERROS_OPENAI, mensagem_erro_openai
from routers.schemas import ExtrairVagasRequest, ExtrairVagasResponse, VagaExtraida
from services.extrator_vagas import ExtratorVagas
from utils.caminhos import resolver_caminho_pdf
from utils.pdf_processor import ProcessadorDocumento

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Editais"])


class TextoNaoExtraidoError(Exception):
    """O PDF é válido, mas não contém texto extraível (ex.: PDF escaneado)."""


@lru_cache
def _get_extrator() -> ExtratorVagas:
    return ExtratorVagas()


def _texto_do_pdf(caminho: Path) -> str:
    texto = ProcessadorDocumento().extrair_texto_de_pdf(str(caminho))
    if not texto.strip():
        raise TextoNaoExtraidoError()
    return texto


def _extrair(id_documento: int, caminho: Path, caminho_base: Optional[Path]) -> list:
    texto_edital = _texto_do_pdf(caminho)
    texto_base = _texto_do_pdf(caminho_base) if caminho_base else None
    titulo = ConsultaDadosEstruturados().titulo_documento(id_documento) or ""
    return _get_extrator().extrair(titulo, texto_edital, texto_base)


@router.post("/extrair-vagas", response_model=ExtrairVagasResponse)
async def post_extrair_vagas(request: ExtrairVagasRequest) -> ExtrairVagasResponse:
    """Lê um edital com a LLM e devolve as vagas que ele oferece."""
    caminho = resolver_caminho_pdf(request.caminho_arquivo)
    caminho_base = (
        resolver_caminho_pdf(request.caminho_arquivo_base)
        if request.caminho_arquivo_base
        else None
    )

    try:
        # Leitura do PDF, banco e OpenAI são bloqueantes: rodam fora do event loop (RNF02).
        vagas = await asyncio.to_thread(_extrair, request.id_documento, caminho, caminho_base)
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
        logger.exception("Falha na OpenAI (edital %s)", request.id_documento)
        raise HTTPException(status_code=503, detail=mensagem_erro_openai(erro))
    except (OperationalError, InterfaceError):
        logger.exception("Banco indisponível (edital %s)", request.id_documento)
        raise HTTPException(
            status_code=503,
            detail="O banco de dados está temporariamente indisponível. Tente novamente em instantes.",
        )
    except (
        OutputParserException,
        ValidationError,
        LengthFinishReasonError,
        ContentFilterFinishReasonError,
    ):
        logger.exception("Resposta da IA fora do formato (edital %s)", request.id_documento)
        raise HTTPException(
            status_code=502,
            detail="A IA devolveu uma resposta fora do formato esperado. Tente novamente.",
        )
    except Exception:
        logger.exception("Falha ao extrair vagas (edital %s)", request.id_documento)
        raise HTTPException(status_code=500, detail="Erro interno ao extrair as vagas.")

    return ExtrairVagasResponse(vagas=[VagaExtraida(**v) for v in vagas])
