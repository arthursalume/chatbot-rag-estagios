"""
Mostra o que a busca semântica (RAG) recupera para algumas perguntas,
SEM chamar a LLM. Custa só o embedding de cada pergunta (frações de centavo).

Serve para duas coisas:
  1. Conferir se a busca encontra o trecho certo do documento.
  2. Calibrar o limite de distância (RAG_DISTANCIA_MAXIMA), observando quão
     distantes ficam as perguntas relevantes e as sem relação.

Rode a partir da pasta ia/, com o venv ativado:
    python test_rag.py

Pré-requisito: ter enviado ao menos um PDF pelo painel administrativo.
"""

from database.orm import ConsultaDadosEstruturados
from rag.pipeline import RAGPipeline

PERGUNTAS = [
    "Qual o valor da bolsa do Programa Jovens Valores para o ensino superior?",
    "Quais os requisitos para o estágio de Direito no MPES em Aracruz?",
    "Qual a carga horária do estágio de pós-graduação do MPES?",
    "Como funciona a prova do processo seletivo de estagiários do MPES?",
    "Existe reserva de vagas para pessoas com deficiência?",
    "Qual a receita de bolo de chocolate?",  # totalmente fora do assunto
]

if __name__ == "__main__":
    rag = RAGPipeline()
    # Mesma restrição do chatbot: só documentos ativos (vetorizados no painel).
    ids_ativos = ConsultaDadosEstruturados().ids_documentos_ativos()
    print(f"Limite de distância atual: {rag.distancia_maxima} (menor = mais parecido)")
    print(f"Documentos ativos: {ids_ativos or 'nenhum'}\n")
    titulos = ConsultaDadosEstruturados().documentos_ativos()

    for pergunta in PERGUNTAS:
        print("=" * 72)
        print("PERGUNTA:", pergunta)

        resultados = rag.recuperar_trechos(pergunta, ids_documentos=ids_ativos)
        if not resultados:
            print("  (nenhum trecho disponível: envie e vetorize um PDF pelo painel administrativo)")
            continue

        for doc, distancia in resultados:
            situacao = "aceito" if distancia <= rag.distancia_maxima else "descartado"
            trecho = " ".join(doc.page_content.split())[:100]
            id_doc = doc.metadata.get("id_documento", "?")
            origem = (titulos.get(id_doc) or f"doc #{id_doc}")[:45]
            print(f"  distância {distancia:.2f} [{situacao:10}] {origem}: {trecho[:70]}...")
