"""
Validação dos caminhos de PDF recebidos do módulo PHP.

Usada pelos endpoints que leem arquivos do disco (/vetorizar e /extrair-vagas).
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import HTTPException

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def resolver_caminho_pdf(caminho_arquivo: str) -> Path:
    """
    Converte o caminho recebido do PHP em um Path validado.

    O módulo PHP envia o caminho absoluto do PDF salvo em web/storage/uploads.

    Se UPLOADS_BASE_DIR estiver definida no .env, o arquivo precisa estar dentro
    dessa pasta (um caminho relativo, como "editais/x.pdf", é procurado dentro
    dela), o que impede a API de ler arquivos arbitrários do disco. A própria
    UPLOADS_BASE_DIR, se for relativa (ex.: ../web/storage/uploads), é resolvida a
    partir da pasta ia/.
    Sem a variável, o caminho é usado como veio (modo de desenvolvimento).
    """
    caminho = Path(caminho_arquivo)
    base = os.getenv("UPLOADS_BASE_DIR")

    if base:
        base_dir = Path(base)
        if not base_dir.is_absolute():
            base_dir = BASE_DIR / base_dir
        base_dir = base_dir.resolve()
        if not caminho.is_absolute():
            caminho = base_dir / caminho_arquivo.lstrip("/\\")
        caminho = caminho.resolve()
        if not caminho.is_relative_to(base_dir):
            raise HTTPException(
                status_code=400,
                detail="Caminho fora do diretório de uploads permitido (confira a UPLOADS_BASE_DIR no ia/.env).",
            )
    else:
        caminho = caminho.resolve()

    if caminho.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="O arquivo precisa ser um PDF.")
    if not caminho.is_file():
        raise HTTPException(
            status_code=404, detail=f"Arquivo não encontrado: {caminho_arquivo}"
        )
    return caminho
