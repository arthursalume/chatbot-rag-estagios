"""Identificação do edital citado pelo número na pergunta (rag.pipeline.documentos_citados)."""

import pytest

from rag.pipeline import documentos_citados
from tests.conftest import TITULOS


@pytest.mark.parametrize(
    "pergunta, esperado",
    [
        ("Qual o prazo do edital 125?", [5]),
        ("Qual o prazo de inscrição do edital SPGA nº 125/2026 do MPES?", [5]),
        ("O que diz o edital nº 21?", [4]),
        ("Quero o edital Seger nº 021/2026", [4]),
        ("Quando é a prova do 30º Processo de Seleção?", [1]),
        ("Requisitos do 43º processo de graduação", [3]),
        ("Diferença entre o edital 124 e o 125?", [2, 5]),
        ("Editais 124 e 125 têm a mesma bolsa?", [2, 5]),
        ("No edital 125 e no 100, qual a bolsa?", [3, 5]),
    ],
)
def test_reconhece_edital_citado(pergunta, esperado):
    assert documentos_citados(pergunta, TITULOS) == esperado


@pytest.mark.parametrize(
    "pergunta",
    [
        "Qual a bolsa do Jovens Valores?",          # sem número
        "Estágio de 30 horas semanais?",            # número que não é edital
        "Tenho 2 anos de estágio, posso?",
        "As inscrições até 08/10/2026 ainda valem?",  # data, não edital
        "Quais as vagas do edital 130?",            # edital que não está na base
        "O edital 125 exige 3 períodos e 2 anos?",  # só o 125 é edital aqui
    ],
)
def test_nao_inventa_citacao(pergunta):
    resultado = documentos_citados(pergunta, TITULOS)
    if "125" in pergunta:
        assert resultado == [5]
    else:
        assert resultado == []


def test_so_considera_documentos_informados():
    # Documento inativo (fora do dicionário) nunca é citado.
    ativos = {i: t for i, t in TITULOS.items() if i != 5}
    assert documentos_citados("Qual o prazo do edital 125?", ativos) == []
