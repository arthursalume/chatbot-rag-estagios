"""
Conversa de teste com o chatbot no terminal: executa o Fluxo B completo
(histórico + RAG + dados do MySQL + GPT-4o-mini) sem precisar do portal PHP.

Usa serviços REAIS: faz chamadas à OpenAI (centavos), lê o MySQL e o ChromaDB.
Para reproduzir o portal, o script grava no histórico a mensagem do estudante
antes de chamar o chatbot e a resposta depois, como faz o ChatbotController.

Rode a partir da pasta ia/, com o venv ativado e o banco (MariaDB ou MySQL) ligado:
    python test_chat.py              -> conversa como o primeiro estudante cadastrado
    python test_chat.py 3            -> conversa como o estudante de id 3
    python test_chat.py 3 --debug    -> mostra também o contexto enviado à LLM

Digite "sair" para encerrar. Cada execução cria uma sessão nova, então o
chatbot só "lembra" do que foi dito durante a mesma execução.
"""

import logging
import sys
import uuid

from sqlalchemy import func, select

from database.connection import SessionLocal
from database.historico import REMETENTE_ESTUDANTE, REMETENTE_IA, HistoricoConversa
from database.models import Estudante
from database.orm import ConsultaDadosEstruturados
from services.chatbot_service import ChatbotService, EstudanteNaoEncontradoError

SUGESTOES = [
    "Quais vagas de estágio estão abertas?",
    "Qual o valor da bolsa do Programa Jovens Valores para ensino superior?",
    "E a carga horária?  (pergunta de continuação)",
    "As inscrições do edital 125 do MPES ainda estão abertas?",
    "Quais os requisitos para o estágio de Direito em Aracruz?",
    "Qual o valor da bolsa do estágio de Medicina no MPES?  (não existe: não deve inventar)",
]


def _primeiro_estudante() -> int | None:
    with SessionLocal() as db:
        return db.scalar(select(func.min(Estudante.id_estudante)))


def main() -> None:
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    id_estudante = int(argumentos[0]) if argumentos else _primeiro_estudante()
    modo_debug = "--debug" in sys.argv

    if id_estudante is None:
        print("Nenhum estudante cadastrado: rode o database/dados_exemplo.sql.")
        return
    if not ConsultaDadosEstruturados().estudante_existe(id_estudante):
        print(f"Estudante #{id_estudante} não existe no banco.")
        return

    logging.basicConfig(level=logging.WARNING, format="[%(levelname)s] %(message)s")
    if modo_debug:
        logging.getLogger("services.chatbot_service").setLevel(logging.DEBUG)

    try:
        servico = ChatbotService()
    except Exception as erro:
        print("Não foi possível iniciar o chatbot. Confira a OPENAI_API_KEY no .env.")
        print(f"Detalhe: {erro}")
        return

    historico = HistoricoConversa()
    id_sessao = f"teste_{uuid.uuid4().hex[:8]}"
    print(f"Conversando como estudante #{id_estudante} | sessão {id_sessao}")
    print('Digite "sair" para encerrar. Sugestões de perguntas:')
    for sugestao in SUGESTOES:
        print(f"  - {sugestao}")

    while True:
        try:
            texto = input("\nVocê: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if texto.lower() in ("sair", "exit", "quit"):
            break
        if not texto:
            continue

        try:
            historico.registrar(id_estudante, id_sessao, REMETENTE_ESTUDANTE, texto)
            resposta = servico.processar_mensagem(texto, id_sessao, id_estudante)
            historico.registrar(id_estudante, id_sessao, REMETENTE_IA, resposta)
            print(f"\nAssistente: {resposta}")
        except EstudanteNaoEncontradoError:
            print(f"Estudante #{id_estudante} não existe no banco.")
            break
        except Exception as erro:
            print(f"Erro ao processar a mensagem: {erro}")
            if modo_debug:
                raise


if __name__ == "__main__":
    main()
