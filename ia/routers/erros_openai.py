"""
Respostas de erro para as falhas da OpenAI, comuns aos três endpoints.

O PHP mostra ao administrador a mensagem devolvida pelo /vetorizar e pelo
/extrair-vagas; no chat, o estudante sempre recebe um aviso genérico.
"""

from openai import (
    APIConnectionError,
    AuthenticationError,
    PermissionDeniedError,
    RateLimitError,
)

# Falhas da OpenAI que os endpoints devolvem como 503. APIConnectionError inclui o
# timeout (APITimeoutError).
ERROS_OPENAI = (APIConnectionError, RateLimitError, AuthenticationError, PermissionDeniedError)


def mensagem_erro_openai(erro: Exception) -> str:
    """Separa chave recusada e conta sem créditos de uma queda passageira da OpenAI,
    porque só a queda passageira se resolve tentando de novo."""
    if isinstance(erro, (AuthenticationError, PermissionDeniedError)):
        return "A OpenAI recusou a chave da API. Confira a OPENAI_API_KEY no ia/.env."
    if isinstance(erro, RateLimitError) and getattr(erro, "code", None) == "insufficient_quota":
        return "A conta da OpenAI está sem créditos."
    return "O serviço de IA está temporariamente indisponível. Tente novamente em instantes."
