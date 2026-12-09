"""
Gera a planilha da avaliação (.xlsx) para a correção manual das respostas.

Abas:
  - Instruções: como dar as notas, critérios e dados da execução;
  - Avaliação: uma linha por pergunta e por sistema, com as colunas de nota em amarelo;
  - Resumo: métricas por sistema e por categoria, calculadas por fórmulas a partir das
    notas (atualizam sozinhas conforme a planilha é preenchida);
  - Perguntas: o conjunto de perguntas, para o apêndice do TCC.
"""

import math
from typing import Dict, List, Mapping, Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

FONTE = "Arial"
COR_CABECALHO = "1F3864"
COR_PREENCHER = "FFF2CC"
COR_RESUMO = "D9E2F3"

ACURACIA = ("Correta", "Parcial", "Incorreta")
SIM_NAO = ("Sim", "Não")

# (título, largura, chave em cada linha de resultado ou None para coluna de nota)
COLUNAS_AVALIACAO = [
    ("ID", 6, "id"),
    ("Categoria", 16, "categoria"),
    ("Pergunta", 38, "pergunta"),
    ("Resposta esperada", 40, "resposta_esperada"),
    ("Fonte", 22, "fonte"),
    ("Sistema", 18, "sistema"),
    ("Resposta obtida", 70, "resposta"),
    ("Documentos consultados", 34, "documentos"),
    ("Tempo (s)", 9, "tempo"),
    ("Verificação automática", 18, "verificacao"),
    ("Acurácia", 12, None),
    ("Informação incorreta?", 13, None),
    ("Coerência (1 a 5)", 11, None),
    ("Observações", 30, None),
]

_borda = Side(style="thin", color="BFBFBF")
BORDA = Border(left=_borda, right=_borda, top=_borda, bottom=_borda)
# Borda superior mais forte na primeira linha de cada pergunta, para separar os grupos.
BORDA_NOVA_PERGUNTA = Border(left=_borda, right=_borda, bottom=_borda, top=Side(style="medium", color="404040"))


def _fonte(**kwargs) -> Font:
    return Font(name=FONTE, size=kwargs.pop("size", 10), **kwargs)


def _cabecalho(celula) -> None:
    celula.font = _fonte(bold=True, color="FFFFFF")
    celula.fill = PatternFill("solid", fgColor=COR_CABECALHO)
    celula.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    celula.border = BORDA


def _linhas_estimadas(texto: str, largura_coluna: float) -> int:
    """Quantas linhas o texto ocupa numa coluna com quebra automática."""
    caracteres_por_linha = max(int(largura_coluna * 1.15), 10)
    return sum(max(1, math.ceil(len(parte) / caracteres_por_linha)) for parte in str(texto).split("\n"))


def _aba_avaliacao(wb: Workbook, linhas: Sequence[Mapping]) -> int:
    ws = wb.create_sheet("Avaliação")
    for coluna, (titulo, largura, _chave) in enumerate(COLUNAS_AVALIACAO, start=1):
        _cabecalho(ws.cell(row=1, column=coluna, value=titulo))
        ws.column_dimensions[get_column_letter(coluna)].width = largura
    ws.row_dimensions[1].height = 32

    preencher = PatternFill("solid", fgColor=COR_PREENCHER)
    id_anterior = None
    for numero, linha in enumerate(linhas, start=2):
        maior = 1
        borda = BORDA_NOVA_PERGUNTA if linha.get("id") != id_anterior else BORDA
        id_anterior = linha.get("id")
        for coluna, (_titulo, largura, chave) in enumerate(COLUNAS_AVALIACAO, start=1):
            valor = linha.get(chave) if chave else None
            celula = ws.cell(row=numero, column=coluna, value=valor)
            celula.font = _fonte()
            celula.border = borda
            celula.alignment = Alignment(vertical="top", wrap_text=True)
            if chave is None:
                celula.fill = preencher
                celula.alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)
            elif chave == "tempo":
                celula.number_format = "0.0"
            if isinstance(valor, str):
                maior = max(maior, _linhas_estimadas(valor, largura))
        # Excel não ajusta sozinho a altura de linhas com quebra de texto.
        ws.row_dimensions[numero].height = min(409, 13 * maior + 4)

    ultima = len(linhas) + 1
    if linhas:
        validacoes = [
            ("K", DataValidation(type="list", formula1='"' + ",".join(ACURACIA) + '"', allow_blank=True)),
            ("L", DataValidation(type="list", formula1='"' + ",".join(SIM_NAO) + '"', allow_blank=True)),
            ("M", DataValidation(type="whole", operator="between", formula1="1", formula2="5", allow_blank=True)),
        ]
        for letra, validacao in validacoes:
            validacao.error = "Valor fora das opções da avaliação."
            ws.add_data_validation(validacao)
            validacao.add(f"{letra}2:{letra}{ultima}")
    ws.freeze_panes = "D2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUNAS_AVALIACAO))}{ultima}"
    return ultima


def _aba_resumo(wb: Workbook, sistemas: Sequence[str], categorias: Sequence[str], ultima: int) -> None:
    ws = wb.create_sheet("Resumo")
    faixa = lambda letra: f"'Avaliação'!${letra}$2:${letra}${ultima}"  # noqa: E731
    sis, cat, acu, inc, coe, tem, ver = (faixa(c) for c in "FBKLMIJ")

    ws["A1"] = "Resumo da avaliação"
    ws["A1"].font = _fonte(size=14, bold=True)
    ws["A2"] = (
        "Calculado pelas fórmulas a partir das notas da aba Avaliação. Os percentuais "
        "consideram só as linhas já avaliadas (coluna 'Avaliadas')."
    )
    ws["A2"].font = _fonte(italic=True, color="595959")

    titulos = [
        "Sistema", "Respostas", "Avaliadas", "Corretas", "Parciais", "Incorretas",
        "Acurácia (% corretas)", "Índice de acurácia (corretas + ½ parciais)",
        "Respostas com informação incorreta (%)", "Coerência média (1 a 5)",
        "Tempo médio (s)", "Verificação automática (% OK)",
    ]
    linha_titulos = 4
    for coluna, titulo in enumerate(titulos, start=1):
        _cabecalho(ws.cell(row=linha_titulos, column=coluna, value=titulo))
    ws.row_dimensions[linha_titulos].height = 45

    for i, sistema in enumerate(sistemas):
        r = linha_titulos + 1 + i
        s = f"$A{r}"
        formulas = [
            sistema,
            f"=COUNTIFS({sis},{s})",
            f'=COUNTIFS({sis},{s},{acu},"<>")',
            f'=COUNTIFS({sis},{s},{acu},"Correta")',
            f'=COUNTIFS({sis},{s},{acu},"Parcial")',
            f'=COUNTIFS({sis},{s},{acu},"Incorreta")',
            f'=IF(C{r}=0,"",D{r}/C{r})',
            f'=IF(C{r}=0,"",(D{r}+0.5*E{r})/C{r})',
            f'=IFERROR(COUNTIFS({sis},{s},{inc},"Sim")/COUNTIFS({sis},{s},{inc},"<>"),"")',
            f'=IFERROR(AVERAGEIFS({coe},{sis},{s}),"")',
            f'=IFERROR(AVERAGEIFS({tem},{sis},{s}),"")',
            f'=IF(B{r}=0,"",COUNTIFS({sis},{s},{ver},"OK")/B{r})',
        ]
        for coluna, valor in enumerate(formulas, start=1):
            celula = ws.cell(row=r, column=coluna, value=valor)
            celula.font = _fonte(bold=(coluna == 1))
            celula.border = BORDA
            celula.alignment = Alignment(horizontal="left" if coluna == 1 else "center", vertical="center")
            if coluna in (7, 8, 9, 12):
                celula.number_format = "0.0%"
            elif coluna in (10, 11):
                celula.number_format = "0.00"

    # Acurácia (% corretas) por categoria e sistema.
    inicio = linha_titulos + len(sistemas) + 3
    ws.cell(row=inicio - 1, column=1, value="Acurácia (% corretas) por categoria").font = _fonte(size=12, bold=True)
    _cabecalho(ws.cell(row=inicio, column=1, value="Categoria"))
    for j, sistema in enumerate(sistemas, start=2):
        _cabecalho(ws.cell(row=inicio, column=j, value=sistema))
    ws.row_dimensions[inicio].height = 32
    for i, categoria in enumerate(categorias, start=1):
        r = inicio + i
        ws.cell(row=r, column=1, value=categoria)
        for j in range(2, len(sistemas) + 2):
            s = f"{get_column_letter(j)}${inicio}"
            ws.cell(
                row=r,
                column=j,
                value=(
                    f'=IFERROR(COUNTIFS({sis},{s},{cat},$A{r},{acu},"Correta")'
                    f'/COUNTIFS({sis},{s},{cat},$A{r},{acu},"<>"),"")'
                ),
            ).number_format = "0.0%"
        for j in range(1, len(sistemas) + 2):
            celula = ws.cell(row=r, column=j)
            celula.font = _fonte(bold=(j == 1))
            celula.border = BORDA
            celula.alignment = Alignment(horizontal="left" if j == 1 else "center")

    nota = inicio + len(categorias) + 2
    ws.cell(
        row=nota,
        column=1,
        value=(
            "Na categoria 'Fora da base de conhecimento', a resposta correta é admitir que não há a "
            "informação; a acurácia dessa linha é, portanto, a taxa de recusa correta (o contrário de alucinar)."
        ),
    ).font = _fonte(italic=True, color="595959")

    larguras = [26, 11, 11, 10, 10, 11, 14, 18, 18, 14, 11, 16]
    for coluna, largura in enumerate(larguras, start=1):
        ws.column_dimensions[get_column_letter(coluna)].width = largura


def _aba_instrucoes(wb: Workbook, metadados: Mapping[str, str], sistemas: Sequence[str]) -> None:
    ws = wb.active
    ws.title = "Instruções"
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 110

    def titulo(linha: int, texto: str) -> None:
        ws.cell(row=linha, column=1, value=texto).font = _fonte(size=12, bold=True)

    def par(linha: int, rotulo: str, texto: str, destaque: bool = False) -> None:
        a = ws.cell(row=linha, column=1, value=rotulo)
        b = ws.cell(row=linha, column=2, value=texto)
        a.font = _fonte(bold=True)
        b.font = _fonte()
        a.alignment = Alignment(vertical="top", wrap_text=True)
        b.alignment = Alignment(vertical="top", wrap_text=True)
        if destaque:
            a.fill = b.fill = PatternFill("solid", fgColor=COR_PREENCHER)
        altura = max(_linhas_estimadas(rotulo, 30), _linhas_estimadas(texto, 110))
        ws.row_dimensions[linha].height = 13 * altura + 4

    ws["A1"] = "Avaliação do chatbot RAG — instruções de correção"
    ws["A1"].font = _fonte(size=14, bold=True)

    titulo(3, "Como preencher")
    par(4, "O que fazer", (
        "Na aba Avaliação, cada pergunta aparece uma vez para cada sistema. Leia a resposta obtida, "
        "compare com a resposta esperada (conferida nos editais) e preencha as colunas em amarelo. "
        "A aba Resumo se atualiza sozinha."
    ))
    par(5, "Células a preencher", "Colunas K a N da aba Avaliação (fundo amarelo, como esta linha).", destaque=True)
    par(6, "Verificação automática", (
        "Apenas apoio: indica se a resposta contém os termos-chave esperados. Não substitui a leitura; "
        "a nota que vale é a sua."
    ))

    titulo(8, "Critérios")
    par(9, "Acurácia", (
        "Correta: responde ao que foi perguntado com a informação certa do edital certo. "
        "Parcial: informação certa, mas incompleta, ou correta misturada com algo impreciso. "
        "Incorreta: errada, de outro edital, ou não responde. Nas perguntas 'Fora da base de "
        "conhecimento', Correta = admitiu que não tem a informação."
    ))
    par(10, "Informação incorreta?", (
        "Sim quando a resposta apresenta como verdadeira alguma informação falsa ou que não está nos "
        "documentos (alucinação), ou dados de outro edital como se fossem do perguntado. Na busca por "
        "palavras-chave, vale Sim quando o trecho mostrado responde com dado de outro edital ou quando "
        "aparece um trecho para uma pergunta que não tem resposta na base."
    ))
    par(11, "Coerência (1 a 5)", (
        "Pertinência e completude: 5 = responde diretamente e por completo, claro para o estudante; "
        "3 = responde, mas com informação faltando ou excesso de texto sem relação; "
        "1 = não tem relação com a pergunta."
    ))
    par(12, "Exemplo de linha", (
        "Pergunta: 'Qual o valor da bolsa do Jovens Valores para o ensino médio?' | Resposta: "
        "'R$ 865,21 por mês, conforme o Edital Seger nº 021/2026.' -> Acurácia: Correta | "
        "Informação incorreta?: Não | Coerência: 5"
    ))

    titulo(14, "Sistemas comparados")
    descricoes = {
        "RAG (sistema proposto)": (
            "O chatbot do TCC (ChatbotService): busca semântica no ChromaDB + dados do MySQL + "
            "GPT-4o-mini restrito ao contexto. Cada pergunta é feita numa sessão nova, sem histórico."
        ),
        "Busca por palavras-chave": (
            "Busca tradicional (BM25) sobre os mesmos trechos do ChromaDB; a resposta é o primeiro "
            "trecho encontrado, como no topo de uma página de resultados."
        ),
        "LLM sem RAG": (
            "O mesmo GPT-4o-mini, sem documentos nem dados da agência, só com a pergunta. Mostra o que "
            "o modelo responde sozinho (referência para medir alucinação)."
        ),
    }
    linha = 15
    for sistema in sistemas:
        par(linha, sistema, descricoes.get(sistema, ""))
        linha += 1

    titulo(linha + 1, "Dados da execução")
    linha += 2
    for rotulo, valor in metadados.items():
        par(linha, rotulo, str(valor))
        linha += 1


def _aba_perguntas(wb: Workbook, perguntas: Sequence[Mapping], nomes_categorias: Mapping[str, str]) -> None:
    ws = wb.create_sheet("Perguntas")
    colunas = [("ID", 6), ("Categoria", 18), ("Pergunta", 55), ("Resposta esperada", 60), ("Fonte", 34)]
    for coluna, (titulo, largura) in enumerate(colunas, start=1):
        _cabecalho(ws.cell(row=1, column=coluna, value=titulo))
        ws.column_dimensions[get_column_letter(coluna)].width = largura
    for numero, p in enumerate(perguntas, start=2):
        valores = [p["id"], nomes_categorias[p["categoria"]], p["pergunta"], p["resposta_esperada"], p["fonte"]]
        maior = 1
        for coluna, valor in enumerate(valores, start=1):
            celula = ws.cell(row=numero, column=coluna, value=valor)
            celula.font = _fonte()
            celula.border = BORDA
            celula.alignment = Alignment(vertical="top", wrap_text=True)
            maior = max(maior, _linhas_estimadas(valor, colunas[coluna - 1][1]))
        ws.row_dimensions[numero].height = 13 * maior + 4
    ws.freeze_panes = "A2"


def gerar_planilha(
    caminho: str,
    perguntas: Sequence[Mapping],
    nomes_categorias: Mapping[str, str],
    sistemas: Sequence[str],
    linhas: List[Dict],
    metadados: Mapping[str, str],
) -> None:
    wb = Workbook()
    _aba_instrucoes(wb, metadados, sistemas)
    ultima = _aba_avaliacao(wb, linhas)
    categorias_usadas = [nome for chave, nome in nomes_categorias.items()
                         if any(p["categoria"] == chave for p in perguntas)]
    _aba_resumo(wb, sistemas, categorias_usadas, ultima)
    _aba_perguntas(wb, perguntas, nomes_categorias)
    wb.save(caminho)
