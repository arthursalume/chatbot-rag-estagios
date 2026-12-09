"""
Script standalone para validar a conexão com o MySQL.

Rode a partir da pasta ia/, com o venv ativado:
    python -m database.test_connection
"""

from sqlalchemy import text

from database.connection import engine

if __name__ == "__main__":
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        print("Conexão com o MySQL bem-sucedida!")
    except Exception as erro:
        print("Falha na conexão com o MySQL:")
        print(erro)
