# Microsserviço de IA — Chatbot RAG para Agência de Estágios

API em Python (FastAPI) responsável pelo atendimento automatizado do sistema:
busca semântica em documentos institucionais (RAG com ChromaDB), consulta de dados
da agência no MySQL, geração de respostas com o GPT-4o-mini via LangChain e
sugestão das vagas de cada edital enviado pelo administrador.

No sistema completo do TCC, o portal web em PHP (desenvolvido pelo outro integrante da
dupla e **não incluído neste repositório**) consome esta API por HTTP, pela classe
`IntegracaoIAClient` (Guzzle). Para testar só o microsserviço, veja o README da raiz.

## Como funciona

**Fluxo A — vetorização de documentos (`POST /vetorizar`)**

1. O administrador envia um PDF pelo painel; o PHP o salva em `web/storage/uploads/`
   e chama este endpoint com o caminho absoluto do arquivo.
2. O texto é extraído com pypdf e dividido em *chunks*.
3. Os embeddings são gerados com `text-embedding-3-small` (OpenAI).
4. Os vetores são gravados no ChromaDB; com `sucesso: true`, o PHP marca o documento
   como vetorizado.

**Fluxo B — atendimento (`POST /chat`)**

1. O PHP grava a mensagem do estudante e chama este endpoint.
2. O histórico da sessão é lido do MySQL (contexto da conversa). Perguntas de
   continuação ("e o prazo?") são reescritas como perguntas completas antes da busca.
3. São buscados no ChromaDB os trechos mais próximos da pergunta, apenas dos documentos
   ativos (vetorizados e não excluídos no painel). Cada trecho vai ao prompt identificado
   pelo título do seu documento, para editais parecidos não se misturarem.
4. São consultados no MySQL o perfil e as candidaturas do estudante e as vagas cadastradas
   (as abertas primeiro; vagas sugeridas pela IA ainda não revisadas ficam de fora).
5. Um prompt restrito a esse contexto é enviado ao GPT-4o-mini (RF02, RF03, RNF03).
6. A resposta volta ao PHP, que a grava no histórico e a exibe ao estudante.

O prompt também recebe a data de hoje, para o chatbot saber se o período de inscrição
de um edital já terminou.

**Vagas dos editais (`POST /extrair-vagas`)**

1. Quando o administrador envia um documento do tipo edital, o PHP o vetoriza e, em
   seguida, chama este endpoint com o caminho do edital e, se houver, do edital de regras
   gerais que o rege.
2. O texto dos dois PDFs vai ao GPT-4o-mini junto com o título do edital (lido do banco),
   para que outros atos publicados no mesmo Diário Oficial sejam ignorados.
3. A LLM responde em saída estruturada (JSON validado por Pydantic): uma vaga por nível de
   ensino, por local ou por curso, com as mesmas regras do `web/scripts/importar_editais.php`.
4. O PHP cria as vagas como **pausadas**, para o administrador revisar antes de abri-las.

**Exclusão de documentos (`POST /remover-vetores`)**

Quando o administrador exclui um documento no painel, o PHP apaga o registro e o PDF e pede
a este endpoint que remova os trechos dele do ChromaDB.

## Requisitos

- Python 3.12 ou superior (desenvolvido com 3.13)
- O banco do módulo PHP criado com `../database/schema.sql` (MySQL 8+ ou MariaDB 10.5+;
  testado com o MariaDB 11.4 LTS). O MariaDB 10.4 que vem com o XAMPP 8.2 travou várias
  vezes durante os testes, até em consultas simples: use o PHP do XAMPP, mas um MariaDB
  atual na porta 3306, com o MySQL do XAMPP desligado.
- Chave da API da OpenAI

## Instalação

Windows (PowerShell), dentro da pasta `ia/`:

```powershell
py -3.13 -m venv venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass   # libera a ativação do venv nesta janela
venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

macOS/Linux:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

O `requirements.txt` impede que as bibliotecas usadas pelo código passem da versão principal
testada (por exemplo, `chromadb<2`), para que uma instalação feita mais tarde não traga
mudanças incompatíveis.

Depois, edite o `.env` (ele **nunca** deve ser commitado: já está no `.gitignore`):

| Variável | Obrigatória | Descrição |
|---|---|---|
| `OPENAI_API_KEY` | sim | Chave da API da OpenAI |
| `DATABASE_URL` | sim | Conexão com o mesmo banco do PHP, ex.: `mysql+pymysql://root:@127.0.0.1:3306/agencia_estagios?charset=utf8mb4` |
| `CHROMA_PERSIST_DIR` | não | Pasta dos vetores, relativa a `ia/` (padrão: `chroma_data`) |
| `UPLOADS_BASE_DIR` | não | Pasta dos PDFs que podem ser vetorizados (no sistema completo, a pasta de uploads do portal; sem o portal: `../dados/editais/es`). Se definida, `/vetorizar` só lê arquivos dentro dela |
| `OPENAI_CHAT_MODEL` | não | Modelo de chat (padrão: `gpt-4o-mini`) |
| `RAG_DISTANCIA_MAXIMA` | não | Distância máxima aceita na busca semântica (padrão: `1.5`; menor = mais parecido) |
| `RAG_K` | não | Quantos trechos são recuperados por pergunta (padrão: `6`) |

## Execução

O módulo PHP espera o microsserviço em `http://127.0.0.1:8001` (`IA_URL` em `web/.env`),
porque a porta 8000 é usada pelo `composer serve`:

```powershell
uvicorn main:app --reload --port 8001
```

A documentação interativa (Swagger) fica em `http://127.0.0.1:8001/docs`.

O uvicorn escuta só em `127.0.0.1` (o padrão), porque a API não tem autenticação: não use
`--host 0.0.0.0` (veja **Decisões de projeto**). No terminal dele aparecem, com data e hora,
os documentos vetorizados, as vagas extraídas e as falhas, com o traceback (que nunca vai
para o PHP).

## Integração com o módulo PHP

> Referência do sistema completo do TCC: o portal PHP não faz parte deste repositório.

1. Ligue o banco (MariaDB ou MySQL; veja **Requisitos**) e suba o microsserviço (comando acima, dentro de `ia/`).
2. Em `web/.env`, defina `IA_MODO_SIMULADO=false` e confira `IA_URL=http://127.0.0.1:8001`.
3. Suba o portal (`composer serve` dentro de `web/`) e acesse `http://localhost:8000`.
4. Importe os editais da base (`php scripts/importar_editais.php`, dentro de `web/`) ou envie
   PDFs pela área administrativa: com o microsserviço no ar, eles são vetorizados na hora.
   Documentos enviados enquanto o modo simulado estava ativo ficam pendentes e podem
   ser reenviados pela tela de documentos.

Pontos do contrato entre os dois módulos:

- **Histórico:** o PHP grava a mensagem do estudante antes de chamar o `/chat` e a
  resposta depois. O microsserviço apenas lê o histórico e desconsidera a mensagem atual
  (que já veio no corpo da requisição).
- **Documentos ativos:** o chatbot só usa trechos de documentos com
  `status_vetorizacao = TRUE`. Um documento excluído no painel deixa de ser usado
  imediatamente; o PHP também pede a remoção dos trechos dele (`/remover-vetores`). Se o
  microsserviço estiver fora do ar nessa hora, os trechos ficam no ChromaDB, mas não são usados.
- **Timeout:** respostas do `/chat` costumam levar alguns segundos; o PHP espera até
  `IA_TIMEOUT` (60 s).
- **Formato:** o chat exibe texto puro, então as respostas são geradas sem Markdown.

## Contrato da API

### `POST /chat`

```json
{
  "id_estudante": 1,
  "id_sessao": "uuid-da-conversa",
  "mensagem": "Quais são os requisitos para a vaga de desenvolvimento web?"
}
```

Resposta (200):

```json
{ "resposta": "Os requisitos são estar cursando a partir do 3º período..." }
```

Limites: `mensagem` até 2000 caracteres; `id_sessao` até 255. O mesmo `id_sessao`
identifica a conversa: um id novo inicia um contexto novo.

### `POST /vetorizar`

```json
{
  "id_documento": 3,
  "caminho_arquivo": "C:/.../web/storage/uploads/20260928_ab12cd.pdf"
}
```

Resposta (200):

```json
{ "sucesso": true, "mensagem": "Documento vetorizado e armazenado no ChromaDB com sucesso." }
```

Vetorizar de novo o mesmo `id_documento` substitui a versão anterior (sem duplicar trechos).

### `POST /extrair-vagas`

```json
{
  "id_documento": 7,
  "caminho_arquivo": "C:/.../web/storage/uploads/20260929_ab12cd.pdf",
  "caminho_arquivo_base": "C:/.../web/storage/uploads/20260807_ef34gh.pdf"
}
```

`caminho_arquivo_base` é opcional (`null` quando o edital não é regido por outro).
Resposta (200):

```json
{
  "vagas": [
    {
      "titulo": "Estágio de graduação em Direito — Aracruz (MPES)",
      "descricao": "Promotoria de Justiça de Aracruz. Bolsa-auxílio: R$ 1.100,00 ...",
      "requisitos": "Estar cursando Direito, no mínimo no 3º período."
    }
  ]
}
```

Uma lista vazia significa que a LLM não encontrou vagas. No máximo 30 vagas por edital;
vagas sem título ou descrição e títulos repetidos são descartados.

### `POST /remover-vetores`

```json
{ "id_documento": 3 }
```

Resposta (200):

```json
{ "sucesso": true, "mensagem": "75 trecho(s) removido(s) do ChromaDB.", "trechos_removidos": 75 }
```

Um documento sem trechos no ChromaDB devolve `trechos_removidos: 0`, sem erro.

### Erros

Toda resposta fora de 2xx tem o corpo `{"sucesso": false, "mensagem": "..."}`. No chat, o
PHP mostra ao estudante só um aviso amigável. Na vetorização e na sugestão de vagas, mostra
ao administrador a `mensagem` devolvida (por exemplo, PDF sem texto ou chave da OpenAI
recusada), para ele saber o que corrigir.

| Código | Quando |
|---|---|
| 400 | `/vetorizar`, `/extrair-vagas`: arquivo não é PDF ou está fora de `UPLOADS_BASE_DIR` |
| 404 | `/chat`: estudante não existe · `/vetorizar`, `/extrair-vagas`: arquivo não encontrado |
| 422 | Payload inválido (campo faltando, mensagem vazia ou longa demais...) · PDF corrompido, protegido ou sem texto |
| 502 | `/chat`: a IA não conseguiu gerar uma resposta · `/extrair-vagas`: resposta da IA fora do formato |
| 503 | OpenAI ou banco de dados indisponível (vale tentar de novo em instantes). A mensagem diz quando a OpenAI recusou a chave da API ou a conta está sem créditos, casos em que tentar de novo não resolve |
| 500 | Erro interno inesperado (detalhes apenas no log do servidor) |

## Estrutura

Organização conforme o Diagrama de Classes do TCC (Figura 3):

| Classe | Arquivo |
|---|---|
| `APIEndpointRouter` | `main.py`, `routers/` |
| `ChatbotService` | `services/chatbot_service.py` |
| `RAGPipeline` | `rag/pipeline.py` |
| `MotorEmbedding` | `rag/embeddings.py` |
| `ProcessadorDocumento` | `utils/pdf_processor.py` |
| `ConsultaDadosEstruturados` | `database/orm.py` (modelos em `database/models.py`) |
| `HistoricoConversa` | `database/historico.py` |
| `ExtratorVagas` | `services/extrator_vagas.py` (vagas dos editais) |

As pastas `avaliacao/` e `tests/` não fazem parte do serviço: têm os scripts da avaliação
do TCC e os testes automatizados (ver abaixo).

## Testes automatizados

Dentro de `ia/`, com o venv ativo:

```powershell
python -m pytest
```

Não precisam de chave da OpenAI, de MySQL nem dos vetores reais, e levam poucos segundos:
o banco vira um SQLite temporário com as mesmas tabelas, o ChromaDB fica numa pasta
temporária, os embeddings são calculados localmente (contagem de palavras) e a LLM é
substituída por uma função de teste. O `ia/.env` da máquina não interfere: os testes
definem os próprios valores.

| Arquivo | O que cobre |
|---|---|
| `tests/test_api.py` | Contratos dos endpoints com o PHP: respostas, códigos de erro, validação dos campos, título no embedding, limpeza das vagas sugeridas, remoção dos vetores e mensagens das falhas da OpenAI (chave recusada, sem créditos, fora do ar) |
| `tests/test_chatbot.py` | `ChatbotService`: busca no edital citado (com complemento e o dobro de trechos), reescrita das perguntas de continuação, prompt sem dados de contato |
| `tests/test_rag.py` | Gravação no ChromaDB, filtro por documento, complemento do edital de regras gerais, limite de distância, revetorização |
| `tests/test_banco.py` | Consultas ao banco (documentos ativos, vagas, perfil) e histórico da conversa |
| `tests/test_referencias.py` | Reconhecimento do edital citado pelo número ("edital 125", "nº 123/2026", "43º processo") |
| `tests/test_documentos.py` | Leitura dos PDFs com pypdf, segmentação e bloqueio de caminhos fora da pasta de uploads |
| `tests/test_avaliacao.py` | Conjuntos de perguntas, verificação automática e busca BM25 da avaliação |

## Testes manuais

Com o venv ativado, dentro de `ia/`, e o banco ligado. Os scripts usam os dados do
banco: crie as tabelas e os dados de exemplo com `database/schema.sql` e
`database/dados_exemplo.sql` (veja o README da raiz).

| Comando | O que valida |
|---|---|
| `python -m database.test_connection` | Conexão com o MySQL |
| `python test_vetorizacao.py` | Extração, chunking, embeddings e ChromaDB (usa a OpenAI de verdade; apaga os vetores de teste no final) |
| `python test_consultas.py` | Consultas ao MySQL (vagas, perfil, candidaturas, documentos ativos) |
| `python test_rag.py` | Busca semântica nos documentos ativos, com as distâncias de cada trecho (sem chamar a LLM) |
| `python test_chat.py [id_estudante] [--debug]` | Conversa completa no terminal, gravando o histórico como o PHP faria |

## Avaliação

Avaliação do protótipo descrita na seção 3.3 do TCC: as mesmas perguntas são feitas
a três sistemas e as respostas vão para uma planilha, onde recebem as notas.

| Sistema | O que é |
|---|---|
| RAG (sistema proposto) | O `ChatbotService` real: busca semântica + dados do MySQL + GPT-4o-mini |
| Busca por palavras-chave | Busca tradicional (BM25) nos mesmos trechos do ChromaDB; a resposta é o primeiro resultado |
| LLM sem RAG | O GPT-4o-mini sozinho, sem documentos (referência para medir alucinação) |

- `avaliacao/perguntas.json`: 30 perguntas sobre os 5 editais de `dados/editais/es`, com
  resposta esperada e fonte (edital e item). São 4 categorias: fatos objetivos, regras e
  procedimentos, desambiguação entre editais parecidos e perguntas sem resposta na base,
  em que o certo é admitir que não sabe.
- `avaliacao/executar.py`: faz as perguntas e gera `avaliacao/resultados/avaliacao_<data>.xlsx`
  (e um `.json` com as respostas brutas).

Pré-requisitos: os 5 editais cadastrados e vetorizados pelo painel e o estudante de
exemplo (id 1) no banco. Depois, com o venv ativo:

```powershell
python avaliacao/executar.py                    # avaliação completa (~5 min, ~100 chamadas à OpenAI)
python avaliacao/executar.py --apenas P01,P26   # teste rápido com 2 perguntas
python avaliacao/executar.py --sem-llm-pura     # só RAG x palavras-chave
python avaliacao/executar.py --perguntas avaliacao/perguntas_validacao.json   # validação
```

As 30 perguntas de `perguntas.json` também foram usadas para ajustar o sistema (título do
documento no embedding, busca no edital citado). Por isso há um segundo conjunto,
`avaliacao/perguntas_validacao.json`, com 10 perguntas escritas depois dos ajustes, para
conferir se o resultado se mantém em perguntas novas.

Se o banco ou a OpenAI saírem do ar no meio da execução, o script para na hora e não grava
planilha incompleta.

Na planilha, a aba **Avaliação** tem uma linha por pergunta e sistema. As colunas em
amarelo recebem as notas: acurácia (Correta/Parcial/Incorreta), informação incorreta
(Sim/Não) e coerência (1 a 5). A aba **Resumo** calcula as métricas por sistema e por
categoria, e a aba **Instruções** traz os critérios. A coluna "Verificação automática"
confere os termos-chave da resposta esperada e serve só de apoio.

A pergunta P24 depende da data: a resposta esperada ("inscrições encerradas") vale para
avaliações feitas depois de 08/10/2026.

## Decisões de projeto

- **Anti-alucinação (RNF03):** o prompt obriga o modelo a responder só com o contexto
  recuperado e a admitir quando não souber; temperatura 0. Trechos acima do limite de
  distância não chegam ao modelo.
- **Vagas da IA revisadas por uma pessoa:** as vagas sugeridas a partir de um edital só
  chegam ao chatbot depois que o administrador as revisa e muda o status, assim como só
  então aparecem para o estudante no portal.
- **Privacidade:** os dados do estudante são buscados apenas pelo `id_estudante` do
  payload, nunca pelo texto da mensagem; e-mail, senha e contatos não são lidos nem
  enviados à OpenAI.
- **Edital citado pelo número:** quando a pergunta cita um edital ("edital 125",
  "nº 123/2026", "43º processo"), a busca fica nesse edital. O edital de regras gerais que
  o rege (`id_documento_base`) entra com mais 2 trechos, buscados à parte, para o edital
  geral (bem maior) não tomar o lugar do perguntado. Com a busca restrita, são recuperados
  o dobro de trechos (12), porque num edital curto a informação pode estar num trecho
  dominado por outro assunto. Embeddings não distinguem bem números
  parecidos: na avaliação, perguntas sobre o edital 125 recuperavam trechos do 123. Sem
  edital citado, ou citando um que não está na base, a busca usa todos os documentos ativos.
- **Título do documento no embedding:** cada trecho é vetorizado junto com o título do
  documento cadastrado no painel (o ChromaDB guarda o trecho original). Sem isso, perguntas
  que citam o edital pelo número falhavam: o número do edital 125, por exemplo, não aparece
  no texto extraído do PDF, só no título. Ao mudar isso, os documentos precisam ser
  vetorizados de novo.
- **Extração de texto com pypdf:** o PyPDF2, usado no início, separava letras de palavras
  nos Diários Oficiais do MPES ("ESPÍRIT O SANTO", "Subprocur adora-Ger al"), o que
  prejudica a busca semântica. O pypdf, projeto que sucedeu o PyPDF2 (descontinuado), extrai
  esses textos corretamente. Depois da troca, os documentos já cadastrados precisam ser
  vetorizados de novo.
- **Limite de distância (1.5), conferido na avaliação:** nas 40 perguntas (as 30 principais
  e as 10 de validação), o trecho mais próximo ficou entre 0.42 e 0.79 nas perguntas com
  resposta na base e entre 0.50 e 0.90 nas sem resposta, e nenhum trecho recuperado passou
  de 0.97. Como as faixas se sobrepõem, nenhum limite descartaria os trechos das perguntas
  sem resposta sem descartar também os de perguntas respondíveis. O 1.5 ficou apenas como
  proteção contra trechos sem relação nenhuma com a pergunta; quem evitou respostas
  inventadas foi a regra do prompt de usar só o contexto e admitir quando não souber (o
  chatbot admitiu não saber nas 7 perguntas sem resposta).
- **API restrita à máquina local:** a API não tem autenticação própria. Ela confia no PHP,
  que autentica o estudante e envia o `id_estudante`; quem acessasse a API diretamente
  poderia conversar como qualquer estudante, com o perfil e as candidaturas dele. Por isso
  o uvicorn escuta só em `127.0.0.1`. Para publicar o sistema, a API precisaria de proteção
  própria, por exemplo uma chave compartilhada entre o PHP e o microsserviço.
