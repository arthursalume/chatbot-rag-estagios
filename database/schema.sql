-- =====================================================================
-- Banco de dados do Sistema de Atendimento Automatizado
-- Agência de Estágios — Chatbot com LLM + RAG
--
-- Baseado no Modelo ER (Figura 4 do projeto de TCC).
-- Compatível com MySQL 8+ e MariaDB 10.5+.
--
-- Para atualizar um banco criado com uma versão anterior deste arquivo,
-- execute os scripts da pasta database/migracoes/ em ordem.
-- =====================================================================

CREATE DATABASE IF NOT EXISTS agencia_estagios
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE agencia_estagios;

-- ---------------------------------------------------------------------
-- Administrador da agência
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS administrador (
    id_admin    INT          NOT NULL AUTO_INCREMENT,
    nome        VARCHAR(255) NOT NULL,
    email       VARCHAR(255) NOT NULL,
    senha_hash  VARCHAR(255) NOT NULL,
    PRIMARY KEY (id_admin),
    UNIQUE KEY uq_administrador_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Documento institucional (Administrador 1 : N Documento — "faz upload")
--
-- tipo: apenas documentos do tipo 'edital' podem ser vinculados a vagas.
-- id_documento_base: edital de regras gerais que rege este documento
--   (ex.: um edital local de convocação regido por um edital geral).
-- status_vetorizacao: indica se o PDF já foi indexado no ChromaDB
--   pelo microsserviço de IA.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS documento_institucional (
    id_documento       INT          NOT NULL AUTO_INCREMENT,
    id_admin           INT          NOT NULL,
    titulo             VARCHAR(255) NOT NULL,
    tipo               ENUM('edital', 'regulamento', 'manual', 'outro') NOT NULL DEFAULT 'edital',
    id_documento_base  INT          NULL,
    caminho_arquivo    VARCHAR(255) NOT NULL,
    status_vetorizacao BOOLEAN      NOT NULL DEFAULT FALSE,
    data_upload        DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id_documento),
    KEY idx_documento_tipo (tipo),
    CONSTRAINT fk_documento_admin
        FOREIGN KEY (id_admin) REFERENCES administrador (id_admin)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_documento_base
        FOREIGN KEY (id_documento_base) REFERENCES documento_institucional (id_documento)
        ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Vaga de estágio
--   Administrador 1 : N Vaga — "gerencia"
--   Documento (edital) 1 : 0..N Vaga — "origina"
--
-- id_documento é opcional: vagas de empresas privadas cadastradas
-- diretamente pela agência não possuem edital. Cada registro representa
-- uma oportunidade que o estudante pode escolher (ex.: curso + local);
-- um mesmo edital pode originar várias vagas.
--
-- gerada_por_ia: vaga extraída do edital pela LLM (microsserviço de IA).
--   Essas vagas nascem "pausada" e só ficam visíveis aos estudantes
--   depois que o administrador as revisa e abre.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vaga (
    id_vaga       INT          NOT NULL AUTO_INCREMENT,
    id_admin      INT          NOT NULL,
    id_documento  INT          NULL,
    titulo        VARCHAR(255) NOT NULL,
    descricao     TEXT         NOT NULL,
    requisitos    TEXT         NULL,
    status        ENUM('aberta', 'fechada', 'pausada') NOT NULL DEFAULT 'aberta',
    gerada_por_ia BOOLEAN      NOT NULL DEFAULT FALSE,
    data_criacao  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id_vaga),
    KEY idx_vaga_status (status),
    KEY idx_vaga_documento (id_documento),
    CONSTRAINT fk_vaga_admin
        FOREIGN KEY (id_admin) REFERENCES administrador (id_admin)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_vaga_documento
        FOREIGN KEY (id_documento) REFERENCES documento_institucional (id_documento)
        ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Estudante
-- Observação: a coluna senha_hash não consta no Modelo ER original;
-- foi adicionada para permitir a autenticação do estudante no chat.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS estudante (
    id_estudante       INT          NOT NULL AUTO_INCREMENT,
    nome               VARCHAR(255) NOT NULL,
    email              VARCHAR(255) NOT NULL,
    senha_hash         VARCHAR(255) NOT NULL,
    curso              VARCHAR(100) NULL,
    perfil_habilidades TEXT         NULL,
    data_cadastro      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id_estudante),
    UNIQUE KEY uq_estudante_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Candidatura (tabela associativa Estudante N : N Vaga)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS candidatura (
    id_estudante    INT      NOT NULL,
    id_vaga         INT      NOT NULL,
    status          ENUM('em_analise', 'aprovado', 'rejeitado') NOT NULL DEFAULT 'em_analise',
    data_inscricao  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id_estudante, id_vaga),
    KEY idx_candidatura_vaga (id_vaga),
    CONSTRAINT fk_candidatura_estudante
        FOREIGN KEY (id_estudante) REFERENCES estudante (id_estudante)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_candidatura_vaga
        FOREIGN KEY (id_vaga) REFERENCES vaga (id_vaga)
        ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Histórico de mensagens (Estudante 1 : N Mensagem — "interage")
-- id_sessao agrupa as mensagens de uma mesma conversa e é usado
-- pelo microsserviço de IA para recuperar o contexto do diálogo.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mensagem_historico (
    id_mensagem  INT          NOT NULL AUTO_INCREMENT,
    id_estudante INT          NOT NULL,
    id_sessao    VARCHAR(255) NOT NULL,
    remetente    ENUM('estudante', 'ia') NOT NULL,
    conteudo     TEXT         NOT NULL,
    data_envio   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id_mensagem),
    KEY idx_mensagem_sessao (id_estudante, id_sessao, data_envio),
    CONSTRAINT fk_mensagem_estudante
        FOREIGN KEY (id_estudante) REFERENCES estudante (id_estudante)
        ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
