"""
Schemas Pydantic dos contratos de API (Seção 3 da Especificação Técnica).

ChatRequest e VetorizarRequest correspondem aos tipos usados por
APIEndpointRouter.postChat() e postVetorizar() no Diagrama de Classes (Figura 3).
ExtrairVagasRequest atende ao POST /extrair-vagas, chamado pelo módulo PHP quando
o administrador envia um edital, e RemoverVetoresRequest ao POST /remover-vetores,
chamado quando ele exclui um documento.
"""

from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


class VetorizarRequest(BaseModel):
    """Payload de entrada do POST /vetorizar, enviado pelo módulo PHP."""

    id_documento: int = Field(..., gt=0, examples=[5])
    caminho_arquivo: str = Field(
        ..., min_length=1, examples=["/uploads/editais/regulamento_2026.pdf"]
    )


class VetorizarResponse(BaseModel):
    """Resposta do POST /vetorizar. O PHP usa 'sucesso' para atualizar o
    status_vetorizacao do documento no MySQL."""

    sucesso: bool
    mensagem: str


class RemoverVetoresRequest(BaseModel):
    """Payload do POST /remover-vetores, enviado pelo PHP ao excluir um documento."""

    id_documento: int = Field(..., gt=0, examples=[5])


class RemoverVetoresResponse(BaseModel):
    """Resposta do POST /remover-vetores. Remover um documento sem vetores não é erro."""

    sucesso: bool
    mensagem: str
    trechos_removidos: int


class ChatRequest(BaseModel):
    """Payload de entrada do POST /chat, enviado pelo módulo PHP."""

    id_estudante: int = Field(..., gt=0, examples=[1])
    # 255 = tamanho da coluna id_sessao em Mensagem_Historico.
    id_sessao: str = Field(..., min_length=1, max_length=255, examples=["sessao_abc123"])
    # O limite de tamanho evita mensagens gigantes (custo de tokens e abuso).
    mensagem: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        examples=["Quais são os requisitos para a vaga de desenvolvedor PHP?"],
    )

    @field_validator("id_sessao", "mensagem")
    @classmethod
    def nao_pode_ser_so_espacos(cls, valor: str) -> str:
        if not valor.strip():
            raise ValueError("não pode ser vazio")
        return valor


class ChatResponse(BaseModel):
    """Resposta do POST /chat (contrato da especificação: apenas 'resposta')."""

    resposta: str


class ExtrairVagasRequest(BaseModel):
    """Payload de entrada do POST /extrair-vagas, enviado pelo módulo PHP."""

    id_documento: int = Field(..., gt=0, examples=[7])
    caminho_arquivo: str = Field(
        ..., min_length=1, examples=["C:/.../web/storage/uploads/20260929_ab12cd.pdf"]
    )
    # Edital de regras gerais que rege este (contexto extra), ou null.
    caminho_arquivo_base: Optional[str] = Field(
        None, examples=["C:/.../web/storage/uploads/20260807_ef34gh.pdf"]
    )

    @field_validator("caminho_arquivo_base")
    @classmethod
    def vazio_vira_nulo(cls, valor: Optional[str]) -> Optional[str]:
        return valor if valor and valor.strip() else None


class VagaExtraida(BaseModel):
    """Uma vaga identificada no edital (o PHP a cria como "pausada" para revisão)."""

    titulo: str
    descricao: str
    requisitos: str = ""


class ExtrairVagasResponse(BaseModel):
    """Resposta do POST /extrair-vagas. Lista vazia = nenhuma vaga encontrada."""

    vagas: List[VagaExtraida]
