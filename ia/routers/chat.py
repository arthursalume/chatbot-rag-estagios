"""
Endpoint POST /chat (Fluxo B da Especificação Técnica).

Parte da classe APIEndpointRouter do Diagrama de Classes (Figura 3): recebe
{id_estudante, id_sessao, mensagem} do módulo PHP, entrega ao ChatbotService
(histórico + RAG + dados do MySQL + GPT-4o-mini) e devolve {resposta}.

Códigos de erro (corpo sempre {sucesso: false, mensagem}):
  404  estudante não existe
  422  payload inválido (campo faltando, mensagem vazia ou longa demais...)
  502  a IA não conseguiu gerar uma resposta
  503  OpenAI ou banco de dados indisponível, chave da OpenAI recusada ou conta sem créditos
  500  erro interno inesperado
"""

import asyncio
import logging
from functools import lru_cache

from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import InterfaceError, OperationalError

from routers.erros_openai import ERROS_OPENAI, mensagem_erro_openai
from routers.schemas import ChatRequest, ChatResponse
from services.chatbot_service import (
    ChatbotService,
    EstudanteNaoEncontradoError,
    RespostaVaziaError,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Chat"])


@lru_cache
def _get_servico() -> ChatbotService:
    # Criado sob demanda e uma única vez, para não reconectar ao ChromaDB e à
    # OpenAI a cada mensagem. Se a criação falhar (ex.: OPENAI_API_KEY ausente),
    # o erro NÃO fica em cache: a próxima requisição tenta de novo.
    return ChatbotService()


def _processar(request: ChatRequest) -> str:
    return _get_servico().processar_mensagem(
        request.mensagem, request.id_sessao, request.id_estudante
    )


@router.post("/chat", response_model=ChatResponse)
async def post_chat(request: ChatRequest) -> ChatResponse:
    """Responde à mensagem do estudante com base nos documentos e dados da agência."""
    try:
        # O fluxo usa chamadas bloqueantes (MySQL, ChromaDB, OpenAI). to_thread as
        # executa fora do event loop, para a API atender várias conversas ao
        # mesmo tempo sem travar (RNF02).
        resposta = await asyncio.to_thread(_processar, request)
    except EstudanteNaoEncontradoError:
        raise HTTPException(status_code=404, detail="Estudante não encontrado.")
    except ERROS_OPENAI as erro:
        logger.exception("Falha na OpenAI (chat do estudante %s)", request.id_estudante)
        raise HTTPException(status_code=503, detail=mensagem_erro_openai(erro))
    except (OperationalError, InterfaceError):
        logger.exception("Banco indisponível (chat do estudante %s)", request.id_estudante)
        raise HTTPException(
            status_code=503,
            detail="O banco de dados está temporariamente indisponível. Tente novamente em instantes.",
        )
    except RespostaVaziaError:
        raise HTTPException(
            status_code=502,
            detail="A IA não conseguiu gerar uma resposta. Tente reformular a pergunta.",
        )
    except Exception:
        # Detalhes só no log do servidor: nunca vazam para quem chamou a API.
        logger.exception("Falha ao processar mensagem (estudante %s)", request.id_estudante)
        raise HTTPException(status_code=500, detail="Erro interno ao processar a mensagem.")

    return ChatResponse(resposta=resposta)
