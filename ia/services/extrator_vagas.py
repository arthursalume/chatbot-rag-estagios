"""
ExtratorVagas: leitura de editais pela LLM para sugerir as vagas que eles oferecem.

Atende ao POST /extrair-vagas. Quando o administrador envia um edital pelo
painel, o módulo PHP pede as vagas desse edital; elas são criadas como
"pausada" e só ficam visíveis aos estudantes depois da revisão do
administrador (o PHP controla isso).

A LLM responde em saída estruturada (JSON validado por um modelo Pydantic),
e não em texto livre, para o PHP sempre receber uma lista bem formada.
"""

import logging
import os
from pathlib import Path
from typing import Dict, List, Optional

from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

logger = logging.getLogger(__name__)

MODELO_PADRAO = "gpt-4o-mini"

# Limites de texto enviados à LLM (controlam custo e tempo de resposta). Os
# editais da base atual têm até ~65 mil caracteres, bem abaixo disso.
LIMITE_CARACTERES_EDITAL = 120_000
LIMITE_CARACTERES_BASE = 60_000

# Teto de vagas por edital: acima disso o edital deve ser agrupado (ex.: por nível).
LIMITE_VAGAS = 30

# O PHP espera até 60 s (IA_TIMEOUT) pela resposta; a chamada à OpenAI fica abaixo disso.
TIMEOUT_LLM_SEGUNDOS = 50

PROMPT_SISTEMA = """Você analisa editais de seleção de estagiários para uma agência de estágios. Sua tarefa é identificar as VAGAS que o edital indicado oferece, para cadastro no sistema da agência. Cada vaga é uma oportunidade que o estudante pode escolher.

COMO DIVIDIR AS VAGAS
1. Se o valor da bolsa muda conforme o nível de ensino (médio, técnico, superior), crie uma vaga por nível.
2. Senão, se o edital é para um único curso em locais definidos (municípios, promotorias, unidades), crie uma vaga por local.
3. Nos demais casos, crie uma vaga por curso ou área.
Nunca crie mais de {limite_vagas} vagas: se o edital listar muitas formações com as mesmas condições, agrupe-as numa mesma vaga.

O QUE PREENCHER
- titulo: curto e claro, com curso ou nível, local quando houver, e a sigla do órgão entre parênteses. Ex.: "Estágio de graduação em Direito — Aracruz (MPES)".
- descricao: órgão e local; valor da bolsa-auxílio e do auxílio-transporte; carga horária; período de inscrição; etapas da seleção. Inclua apenas o que estiver escrito nos textos.
- requisitos: curso, período mínimo e demais exigências para se candidatar. Use string vazia se o edital não disser.

REGRAS
- Use SOMENTE as informações dos textos fornecidos. Nunca invente valores, datas, locais ou requisitos.
- O PDF pode ser uma edição de Diário Oficial com outros atos (portarias, convites, outros editais). Considere apenas o edital indicado no título e ignore o restante.
- O edital base, quando fornecido, traz as regras gerais (requisitos, bolsa, etapas) que valem para o edital principal quando ele as remete ao edital base. As vagas vêm sempre do edital principal.
- Se o edital não oferecer nenhuma vaga de estágio, devolva a lista vazia.
- Escreva em português do Brasil, em texto simples, sem Markdown."""

PROMPT_USUARIO = """Edital indicado: {titulo_edital}

<edital_principal>
{texto_edital}
</edital_principal>

<edital_base>
{texto_base}
</edital_base>"""

PROMPT = ChatPromptTemplate.from_messages(
    [("system", PROMPT_SISTEMA), ("human", PROMPT_USUARIO)]
)


class VagaSugerida(BaseModel):
    """Formato que a LLM precisa devolver para cada vaga."""

    titulo: str = Field(description="Título curto da vaga, com a sigla do órgão entre parênteses")
    descricao: str = Field(description="Órgão, local, bolsa, auxílio-transporte, carga horária e inscrições")
    requisitos: str = Field(description="Requisitos para se candidatar; vazio se o edital não informar")


class ListaVagasSugeridas(BaseModel):
    vagas: List[VagaSugerida] = Field(description="Vagas oferecidas pelo edital indicado")


def _cortar(texto: str, limite: int) -> str:
    texto = texto.strip()
    if len(texto) <= limite:
        return texto
    return texto[:limite] + "\n[... texto cortado por tamanho ...]"


class ExtratorVagas:
    """Pede à LLM as vagas de um edital e devolve a lista já limpa."""

    def __init__(self, llm_estruturada: Optional[Runnable] = None):
        # A LLM pode ser injetada (testes automatizados); em produção é o
        # GPT-4o-mini com saída estruturada no formato ListaVagasSugeridas.
        if llm_estruturada is None:
            llm = ChatOpenAI(
                model=os.getenv("OPENAI_CHAT_MODEL", MODELO_PADRAO),
                temperature=0,
                timeout=TIMEOUT_LLM_SEGUNDOS,
                max_retries=0,
            )
            llm_estruturada = llm.with_structured_output(
                ListaVagasSugeridas, method="json_schema", strict=True
            )
        self._cadeia = PROMPT | llm_estruturada

    def extrair(
        self, titulo_edital: str, texto_edital: str, texto_base: Optional[str] = None
    ) -> List[Dict[str, str]]:
        """Devolve as vagas como dicionários {titulo, descricao, requisitos}."""
        resultado = self._cadeia.invoke(
            {
                "limite_vagas": LIMITE_VAGAS,
                "titulo_edital": titulo_edital.strip() or "edital enviado",
                "texto_edital": _cortar(texto_edital, LIMITE_CARACTERES_EDITAL),
                "texto_base": _cortar(texto_base, LIMITE_CARACTERES_BASE)
                if texto_base
                else "(nenhum)",
            }
        )

        vagas: List[Dict[str, str]] = []
        titulos_vistos = set()
        for vaga in resultado.vagas:
            titulo = vaga.titulo.strip()
            descricao = vaga.descricao.strip()
            if not titulo or not descricao or titulo.lower() in titulos_vistos:
                continue  # o PHP descartaria itens vazios; repetidos também saem
            titulos_vistos.add(titulo.lower())
            vagas.append(
                {
                    "titulo": titulo[:255],
                    "descricao": descricao,
                    "requisitos": vaga.requisitos.strip(),
                }
            )
            if len(vagas) >= LIMITE_VAGAS:
                break

        logger.info("Edital '%s': %d vaga(s) extraída(s).", titulo_edital, len(vagas))
        return vagas
