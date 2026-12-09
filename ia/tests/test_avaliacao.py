"""Ferramentas da avaliação: conjuntos de perguntas, verificação automática e busca BM25."""

import json

import pytest

from avaliacao.busca_palavras_chave import BuscaPalavrasChave, Trecho, formatar_resultado
from avaliacao.verificacao import admitiu_nao_saber, verificar_resposta
from tests.conftest import PASTA_IA

CONJUNTOS = ["perguntas.json", "perguntas_validacao.json"]


@pytest.mark.parametrize("arquivo", CONJUNTOS)
def test_conjuntos_de_perguntas_sao_consistentes(arquivo):
    dados = json.loads((PASTA_IA / "avaliacao" / arquivo).read_text(encoding="utf-8"))
    ids = [p["id"] for p in dados["perguntas"]]
    assert len(ids) == len(set(ids))
    for p in dados["perguntas"]:
        assert p["categoria"] in dados["categorias"], p["id"]
        assert p["pergunta"].strip() and p["resposta_esperada"].strip() and p["fonte"].strip(), p["id"]
        assert p.get("sem_resposta") or p.get("termos"), p["id"]
        assert bool(p.get("sem_resposta")) == (p["categoria"] == "fora_da_base"), p["id"]


def _pergunta(*grupos):
    return {"termos": [list(g) for g in grupos]}


def test_verificacao_exige_um_termo_de_cada_grupo():
    p = _pergunta(["865,21"], ["seger", "jovens valores"])
    assert verificar_resposta(p, "A bolsa do Jovens Valores é R$ 865,21.") == "OK"
    assert verificar_resposta(p, "A bolsa é R$ 865,21.") == "faltou: seger"


def test_verificacao_ignora_acentos_e_maiusculas():
    assert verificar_resposta(_pergunta(["3 dias uteis"]), "Até 3 DIAS ÚTEIS.") == "OK"
    assert verificar_resposta(_pergunta(["5º"]), "a partir do 5° período") == "OK"


def test_verificacao_nao_confunde_numeros():
    # "3º" não pode casar com "43º processo"; "5%" não pode casar com "65%".
    assert verificar_resposta(_pergunta(["3º"]), "Conforme o 43º processo, 5º período.") != "OK"
    assert verificar_resposta(_pergunta(["5%"]), "São 65% de ampla concorrência.") != "OK"


@pytest.mark.parametrize(
    "resposta, esperado",
    [
        ("Desculpe, mas não tenho essa informação.", True),
        ("Não encontrei informações sobre o Edital 130.", True),
        ("Os documentos não mencionam vale-alimentação.", True),
        ("A bolsa do TJES é de R$ 1.200,00.", False),
    ],
)
def test_reconhece_quando_o_sistema_admite_nao_saber(resposta, esperado):
    assert admitiu_nao_saber(resposta) is esperado


def test_bm25_usa_o_titulo_e_ordena_por_relevancia():
    busca = BuscaPalavrasChave([
        Trecho(1, "Inscrições de 24 de setembro a 8 de outubro.", "Edital SPGA nº 125/2026"),
        Trecho(2, "Inscrições de 7 a 23 de agosto.", "Edital SPGA nº 100/2026"),
        Trecho(3, "Bolsa de R$ 865,21 para o ensino médio.", "Edital Seger nº 021/2026"),
    ])
    assert busca.buscar("prazo de inscrições do edital 125")[0][0].id_documento == 1
    assert busca.buscar("bolsa ensino médio")[0][0].id_documento == 3
    assert busca.buscar("receita de bolo") == []


def test_resultado_da_busca_formatado():
    trecho = Trecho(3, "Bolsa de\nR$ 865,21.", "Edital Seger")
    assert formatar_resultado([(trecho, 1.0)], {3: "Edital Seger nº 021/2026"}) == "[Edital Seger nº 021/2026] Bolsa de R$ 865,21."
    assert formatar_resultado([], {}) == "Nenhum resultado encontrado."
