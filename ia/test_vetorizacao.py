"""
Script standalone para validar o Fluxo A (extração + vetorização) de ponta a ponta,
sem passar pelo endpoint /vetorizar.

Rode a partir da pasta ia/, com o venv ativado:
    python test_vetorizacao.py

Pré-requisito: a OPENAI_API_KEY precisa estar preenchida no .env (esse teste
faz chamadas reais à API da OpenAI e consome créditos, embora bem pouco).

Os vetores de teste usam um id que não pertence a nenhum documento real e são
apagados no final, para não se misturarem aos documentos enviados pelo painel.
"""

from pathlib import Path

from rag.embeddings import MotorEmbedding
from utils.pdf_processor import ProcessadorDocumento

CAMINHO_PDF_TESTE = Path(__file__).resolve().parent / "regulamento_exemplo.pdf"
ID_DOCUMENTO_TESTE = 999999

if __name__ == "__main__":
    processador = ProcessadorDocumento()

    print(f"Extraindo texto de '{CAMINHO_PDF_TESTE.name}'...")
    texto = processador.extrair_texto_de_pdf(str(CAMINHO_PDF_TESTE))
    print(f"  {len(texto)} caracteres extraídos.")

    print("Segmentando em chunks...")
    chunks = processador.segmentar_em_chunks(texto)
    print(f"  {len(chunks)} chunks gerados.")

    print("Gerando embeddings via OpenAI e salvando no ChromaDB...")
    motor = MotorEmbedding()
    try:
        vetores = motor.gerar_embeddings(chunks)
        quantidade = motor.salvar_no_chromadb(chunks, vetores, ID_DOCUMENTO_TESTE)
        print(f"\n{quantidade} chunks vetorizados e persistidos com sucesso!")
    finally:
        motor.remover_documento(ID_DOCUMENTO_TESTE)
        print("Vetores de teste removidos do ChromaDB.")
