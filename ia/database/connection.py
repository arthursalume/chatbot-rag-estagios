"""
Conexão com o banco de dados relacional (MySQL/MariaDB).

Base da classe ConsultaDadosEstruturados do Diagrama de Classes (Figura 3):
o engine e a sessão criados aqui são usados para consultar vagas,
estudantes, candidaturas e o histórico de mensagens.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Carrega o .env sempre a partir da raiz do microsserviço (pasta ia/),
# independente de qual pasta o terminal estiver quando o comando é executado.
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError(
        "DATABASE_URL não encontrada. Confirme que o arquivo .env existe na "
        "pasta do microsserviço (ia/.env) e que a variável está preenchida."
    )

engine = create_engine(DATABASE_URL, pool_pre_ping=True, echo=False)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

