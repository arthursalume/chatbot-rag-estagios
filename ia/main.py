"""
Ponto de entrada do microsserviço de IA.

Corresponde à classe APIEndpointRouter do Diagrama de Classes (Figura 3):
responsável pelo roteamento das chamadas REST no FastAPI.

Endpoints registrados: POST /vetorizar (Fluxo A), POST /chat (Fluxo B),
POST /extrair-vagas (sugestão das vagas de um edital pela LLM) e
POST /remover-vetores (trechos de um documento excluído no painel).
"""

import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from routers import chat, extrair_vagas, vetorizar

# Mensagens do próprio serviço no terminal do uvicorn, com data e hora: documentos
# vetorizados, vagas extraídas e falhas com o traceback. O uvicorn só configura os
# loggers dele; sem isso, os avisos saíam sem data e as mensagens informativas sumiam.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    datefmt="%d/%m/%Y %H:%M:%S",
)
# Uma linha por requisição feita à OpenAI: ruído no terminal.
logging.getLogger("httpx").setLevel(logging.WARNING)

app = FastAPI(
    title="Microsserviço de IA - Agência de Estágios",
    description=(
        "API responsável pela pipeline RAG (Retrieval-Augmented Generation) "
        "do chatbot de atendimento automatizado da agência de estágios."
    ),
    version="1.2.0",
)

app.include_router(vetorizar.router)
app.include_router(chat.router)
app.include_router(extrair_vagas.router)


@app.exception_handler(StarletteHTTPException)
async def tratar_http_exception(request: Request, exc: StarletteHTTPException):
    """Erros HTTP (404, 400, 500...) sempre no formato {sucesso, mensagem},
    para o módulo PHP tratar todas as falhas do mesmo jeito."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"sucesso": False, "mensagem": exc.detail},
    )


@app.exception_handler(RequestValidationError)
async def tratar_erro_de_validacao(request: Request, exc: RequestValidationError):
    """Payload inválido (campo faltando, id_documento <= 0, tipo errado...)."""
    return JSONResponse(
        status_code=422,
        content={
            "sucesso": False,
            "mensagem": "Requisição inválida: confira os campos enviados.",
            "detalhes": jsonable_encoder(exc.errors()),
        },
    )


@app.get("/")
def health_check():
    """
    Endpoint simples de verificação de saúde.

    Não faz parte dos contratos formais da especificação (/chat e /vetorizar),
    serve apenas para confirmar rapidamente que o servidor está no ar
    durante o desenvolvimento.
    """
    return {"status": "ok", "servico": "microsservico-ia"}
