"""
HistoricoConversa: memória da conversa, lida da tabela mensagem_historico.

É o que permite ao chatbot manter o contexto: uma pergunta como "e o prazo?"
só faz sentido sabendo o que foi dito antes na mesma sessão. O id_sessao é o
campo marcado como «Contexto IA» no Diagrama ER (Figura 4).

Divisão de responsabilidades com o módulo PHP (ChatbotController):
  1. o PHP grava a mensagem do estudante;
  2. chama o POST /chat deste microsserviço;
  3. grava a resposta da IA.
Por isso o microsserviço apenas LÊ o histórico. Como a mensagem atual já foi
gravada no passo 1, ela é retirada do histórico lido (senão a pergunta
apareceria duas vezes para a LLM).

Regra de segurança: toda leitura filtra por id_estudante E id_sessao juntos.
Assim, mesmo que alguém descubra o id_sessao de outra pessoa, não consegue
ler a conversa dela.
"""

from typing import List, Optional, Tuple

from sqlalchemy import select

from database.connection import SessionLocal
from database.models import MensagemHistorico

# Quantas mensagens recentes entram como contexto (10 = 5 trocas pergunta/resposta).
# Janela limitada para controlar o custo e o tamanho do prompt.
LIMITE_MENSAGENS_PADRAO = 10

REMETENTE_ESTUDANTE = "estudante"
REMETENTE_IA = "ia"


class HistoricoConversa:
    """Lê as mensagens de uma sessão de atendimento."""

    def consultar(
        self,
        id_estudante: int,
        id_sessao: str,
        mensagem_atual: Optional[str] = None,
        limite: int = LIMITE_MENSAGENS_PADRAO,
    ) -> List[Tuple[str, str]]:
        """
        Retorna as últimas mensagens da sessão, da mais antiga para a mais
        nova, como pares (remetente, conteudo).

        Se mensagem_atual for informada, ela é retirada do fim do histórico (o
        PHP a grava antes de chamar o /chat). Reenvios da mesma pergunta, que
        ficam gravados sem resposta quando a IA estava indisponível, também
        são retirados, para a pergunta não aparecer repetida para a LLM.
        """
        with SessionLocal() as db:
            linhas = db.execute(
                select(MensagemHistorico.remetente, MensagemHistorico.conteudo)
                .where(
                    MensagemHistorico.id_estudante == id_estudante,
                    MensagemHistorico.id_sessao == id_sessao,
                )
                # id_mensagem cresce a cada insert, então é a ordem cronológica
                # exata (data_envio tem precisão de segundos e pode empatar).
                .order_by(MensagemHistorico.id_mensagem.desc())
                # Margem para as cópias da mensagem atual que serão retiradas.
                .limit(limite + 5)
            ).all()

        historico = [(remetente, conteudo) for remetente, conteudo in reversed(linhas)]

        if mensagem_atual is not None:
            atual = mensagem_atual.strip()
            while (
                historico
                and historico[-1][0] == REMETENTE_ESTUDANTE
                and historico[-1][1].strip() == atual
            ):
                historico.pop()

        return historico[-limite:]

    def registrar(
        self, id_estudante: int, id_sessao: str, remetente: str, conteudo: str
    ) -> None:
        """
        Grava uma mensagem no histórico.

        Em produção quem grava é o módulo PHP; este método existe para os
        scripts de teste (test_chat.py) reproduzirem o mesmo comportamento.
        """
        if remetente not in (REMETENTE_ESTUDANTE, REMETENTE_IA):
            raise ValueError(f"Remetente inválido: {remetente}")
        with SessionLocal() as db:
            db.add(
                MensagemHistorico(
                    id_estudante=id_estudante,
                    id_sessao=id_sessao,
                    remetente=remetente,
                    conteudo=conteudo,
                )
            )
            db.commit()
