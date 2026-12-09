# Chatbot com LLM e RAG para Agência de Estágios

Microsserviço de IA em Python que responde dúvidas de estudantes sobre vagas e editais de estágio. Ele busca as respostas nos documentos oficiais e no banco de dados da agência, usando **RAG (Retrieval-Augmented Generation)** para que o modelo responda só com base em fontes reais, em vez de inventar.

Projeto desenvolvido no meu TCC de Ciência da Computação na FAESA (2026): *"Uso de Modelos de Linguagem de Grande Escala e Arquitetura RAG no Atendimento Automatizado de Agência de Estágios"*. Este repositório contém a minha parte do sistema, o microsserviço de IA.

![Python](https://img.shields.io/badge/Python-3.12+-3776AB?style=flat&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat&logo=fastapi&logoColor=white)
![LangChain](https://img.shields.io/badge/LangChain-1C3C3C?style=flat&logo=langchain&logoColor=white)
![OpenAI](https://img.shields.io/badge/OpenAI-GPT--4o--mini-412991?style=flat&logo=openai&logoColor=white)
![MySQL](https://img.shields.io/badge/MySQL-SQLAlchemy-4479A1?style=flat&logo=mysql&logoColor=white)
![Testes](https://img.shields.io/badge/testes-95%20passando-2EA44F?style=flat)

## Resultados

O sistema foi avaliado com 30 perguntas sobre 5 editais reais de estágio do Espírito Santo, comparando três abordagens. As respostas foram corrigidas manualmente.

| Sistema | Respostas corretas | Com informação falsa | Coerência (1 a 5) | Tempo médio |
|---|---|---|---|---|
| **RAG (este projeto)** | **96,7%** (29/30) | **0%** | **4,9** | 1,8 s |
| Busca por palavras-chave (BM25) | 36,7% | 26,7% | 2,2 | < 0,1 s |
| GPT-4o-mini sem RAG | 20,0% | 13,3% | 2,9 | 1,1 s |

- Nas 5 perguntas cujo assunto **não está** nos editais, o chatbot admitiu que não sabia em todas, sem inventar.
- Um segundo conjunto, com 10 perguntas escritas depois dos ajustes, passou 10/10 na verificação automática.

## Como funciona

```mermaid
flowchart LR
    E[Estudante] --> P[Portal web PHP]
    P -->|POST /chat| API[FastAPI]
    API --> S[ChatbotService]
    S -->|busca semântica| C[(ChromaDB)]
    S -->|perfil, vagas, histórico| M[(MySQL)]
    S -->|prompt com o contexto| L[GPT-4o-mini]
    A[Administrador] -->|envia PDF| P
    P -->|POST /vetorizar| API
    API -->|pypdf + embeddings| C
```

1. **Vetorização:** o PDF do edital é lido com pypdf, dividido em trechos, transformado em embeddings (`text-embedding-3-small`) e salvo no ChromaDB.
2. **Atendimento:** a cada pergunta, o serviço busca os trechos mais parecidos, junta o perfil do estudante, as vagas e o histórico da conversa (MySQL) e envia tudo ao GPT-4o-mini, com a instrução de responder só com esse contexto.
3. **Extração de vagas:** quando um edital é cadastrado, a LLM lê o PDF e sugere as vagas em JSON estruturado (validado com Pydantic). As vagas ficam pausadas até uma pessoa revisar.

## Decisões técnicas

- **Título do documento no embedding:** o número de vários editais não aparece no texto do PDF, só no título. Vetorizar cada trecho junto com o título fez a busca encontrar o edital certo.
- **Busca restrita ao edital citado:** embeddings confundem números parecidos (perguntas sobre o edital 125 traziam trechos do 123). Quando a pergunta cita um edital, a busca fica nele e no edital de regras gerais que o rege.
- **Anti-alucinação:** temperatura 0, prompt que obriga a usar só o contexto recuperado e limite de distância na busca semântica.
- **pypdf no lugar do PyPDF2:** o PyPDF2 quebrava palavras nos Diários Oficiais ("ESPÍRIT O SANTO"), o que prejudicava a busca.
- **Privacidade:** os dados do estudante são buscados só pelo `id_estudante`. E-mail, senha e contatos nunca são enviados à OpenAI.
- **Perguntas de continuação** ("e o prazo?") são reescritas como perguntas completas antes da busca.

## Rodando os testes

Os 95 testes automatizados **não precisam** de chave da OpenAI nem de MySQL: o banco vira um SQLite temporário, os embeddings são calculados localmente e a LLM é substituída por uma função de teste.

```bash
cd ia
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest
```

## Rodando a API

Precisa de Python 3.12+, MySQL 8+ ou MariaDB 10.5+ e uma chave da OpenAI.

1. Crie o banco e os dados de exemplo (fictícios):
   ```bash
   mysql -u root -p < database/schema.sql
   mysql -u root -p < database/dados_exemplo.sql
   ```
   No PowerShell, use `mysql -u root -p -e "source database/schema.sql"` (e o mesmo para o outro arquivo).
2. Baixe os 5 editais pelos links de `url_pdf` em `dados/editais/es/catalogo.json` e salve-os nessa mesma pasta, com os nomes do campo `arquivo`.
3. Configure e suba a API:
   ```bash
   cd ia
   cp .env.example .env            # preencha OPENAI_API_KEY e DATABASE_URL
   uvicorn main:app --port 8001
   ```
4. Em `http://127.0.0.1:8001/docs`, chame `POST /vetorizar` para cada edital, com o `id_documento` (1 a 5) e o nome do arquivo em `caminho_arquivo`.
5. Marque os documentos como ativos (no sistema completo, o portal faz isso):
   ```sql
   UPDATE agencia_estagios.documento_institucional SET status_vetorizacao = TRUE;
   ```
6. Converse pelo `POST /chat`:
   ```json
   { "id_estudante": 1, "id_sessao": "teste-1", "mensagem": "Qual o valor da bolsa do Jovens Valores?" }
   ```

A documentação completa (contrato da API, códigos de erro, testes manuais e avaliação) está em [`ia/README.md`](ia/README.md).

## Estrutura

```
ia/
├── main.py            # FastAPI: rotas e tratamento de erros
├── routers/           # /chat, /vetorizar, /extrair-vagas, /remover-vetores
├── services/          # ChatbotService e extração de vagas pela LLM
├── rag/               # RAGPipeline (busca semântica) e embeddings/ChromaDB
├── database/          # SQLAlchemy: modelos, consultas e histórico da conversa
├── utils/             # leitura de PDF e validação de caminhos
├── avaliacao/         # scripts e perguntas da avaliação do TCC
└── tests/             # testes automatizados (pytest)
database/              # schema do banco e dados de exemplo
dados/editais/es/      # catálogo dos editais públicos usados na base
```

## Créditos

TCC desenvolvido em dupla na FAESA, sob orientação da Profª Cinthia Caliari.

- **Arthur Salume Sobral:** microsserviço de IA (este repositório).
- **Eduardo Almeida** ([@Eduardo-0806](https://github.com/Eduardo-0806)): portal web e painel administrativo em PHP, que consomem esta API (não incluídos aqui).

Os editais usados na base de conhecimento são documentos públicos do Ministério Público do Espírito Santo e do Governo do Espírito Santo, disponíveis nos links do catálogo.
