"""
Script standalone para validar as consultas ao MySQL.

Rode a partir da pasta ia/, com o venv ativado e o banco (MariaDB ou MySQL) ligado:
    python test_consultas.py

Usa o primeiro estudante e a primeira vaga cadastrados no banco (crie-os com
o database/dados_exemplo.sql).
"""

from sqlalchemy import func, select

from database.connection import SessionLocal
from database.models import Estudante, Vaga
from database.orm import ConsultaDadosEstruturados


def secao(titulo: str) -> None:
    print(f"\n{'=' * 60}\n{titulo}\n{'=' * 60}")


if __name__ == "__main__":
    consulta = ConsultaDadosEstruturados()

    with SessionLocal() as db:
        id_estudante = db.scalar(select(func.min(Estudante.id_estudante)))
        id_vaga = db.scalar(select(func.min(Vaga.id_vaga)))

    if id_vaga is None:
        print("Nenhuma vaga cadastrada: rode o database/dados_exemplo.sql.")
    else:
        secao(f"consultar_status_vaga({id_vaga})")
        print(consulta.consultar_status_vaga(id_vaga))

    if id_estudante is None:
        print("Nenhum estudante cadastrado: rode o database/dados_exemplo.sql.")
    else:
        secao(f"consultar_perfil_estudante({id_estudante})")
        print(consulta.consultar_perfil_estudante(id_estudante))

    secao("listar_vagas()  -> todas")
    print(consulta.listar_vagas())

    secao("listar_vagas(status='aberta')")
    print(consulta.listar_vagas(status="aberta"))

    secao("documentos_ativos()  -> documentos vetorizados, usados pelo chatbot")
    ativos = consulta.documentos_ativos()
    if not ativos:
        print("nenhum (envie um PDF pelo painel administrativo)")
    for id_documento, titulo in ativos.items():
        print(f"#{id_documento} — {titulo}")

    secao("Registros que não existem")
    print(consulta.consultar_status_vaga(999999))
    print(consulta.consultar_perfil_estudante(999999))
