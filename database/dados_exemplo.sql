-- =====================================================================
-- Dados de exemplo para testar o microsserviço sem o painel web
--
-- Execute DEPOIS do schema.sql. Todos os nomes e e-mails são fictícios.
-- A coluna senha_hash só é usada no login do portal web (não incluído
-- neste repositório); o microsserviço de IA nunca a lê.
--
-- Os documentos começam com status_vetorizacao = FALSE: vetorize cada um
-- pelo POST /vetorizar e depois marque-os como ativos (veja o README).
-- =====================================================================

SET NAMES utf8mb4;

USE agencia_estagios;

INSERT INTO administrador (id_admin, nome, email, senha_hash) VALUES
(1, 'Administrador de Exemplo', 'admin@exemplo.com', 'sem-login');

INSERT INTO estudante (id_estudante, nome, email, senha_hash, curso, perfil_habilidades) VALUES
(1, 'Ana Souza', 'ana@exemplo.com', 'sem-login', 'Direito',
 'Interesse em estágio no setor público, disponibilidade no período da tarde.');

-- Os 5 editais públicos da base de conhecimento (links em dados/editais/es/catalogo.json).
-- O edital 125 segue as regras gerais do edital 100 (id_documento_base = 3).
INSERT INTO documento_institucional
    (id_documento, id_admin, titulo, tipo, id_documento_base, caminho_arquivo, status_vetorizacao) VALUES
(1, 1, 'MPES — Edital SPGA nº 123/2026 — 30º Processo de Seleção de Estagiários de Pós-Graduação',
    'edital', NULL, '2026-mpes-spga-123-pos-graduacao-30o-processo.pdf', FALSE),
(2, 1, 'MPES — Edital SPGA nº 124/2026 — Estágio de graduação em Direito — Venda Nova do Imigrante',
    'edital', NULL, '2026-mpes-spga-124-graduacao-direito-venda-nova-do-imigrante.pdf', FALSE),
(3, 1, 'MPES — Edital SPGA nº 100/2026 — 43º Processo de Seleção de Estagiários de Graduação (regras gerais)',
    'edital', NULL, '2026-mpes-spga-100-graduacao-43o-processo-regras-gerais.pdf', FALSE),
(4, 1, 'Governo do ES — Edital de Inscrições Seger nº 021/2026 — Programa Jovens Valores 2026 (versão 2, 15/07/2026)',
    'edital', NULL, '2026-seger-021-jovens-valores.pdf', FALSE),
(5, 1, 'MPES — Edital SPGA nº 125/2026 — Estágio de graduação em Direito — Aracruz, Conceição do Castelo e Viana',
    'edital', 3, '2026-mpes-spga-125-graduacao-direito-aracruz-conceicao-do-castelo-viana.pdf', FALSE);

-- Vagas fictícias de empresas (sem edital), para o chatbot também responder sobre elas.
INSERT INTO vaga (id_admin, titulo, descricao, requisitos, status) VALUES
(1, 'Estágio em Desenvolvimento Web',
 'Atuação no desenvolvimento e manutenção de sistemas web internos, com foco em PHP e JavaScript. Carga horária de 6 horas diárias, bolsa-auxílio e auxílio-transporte.',
 'Cursando a partir do 3º período de Ciência da Computação, Sistemas de Informação ou áreas afins. Conhecimentos básicos de HTML, CSS, JavaScript e SQL.',
 'aberta'),
(1, 'Estágio em Análise de Dados',
 'Apoio na coleta, tratamento e visualização de dados para relatórios gerenciais. Carga horária de 4 horas diárias.',
 'Cursando Estatística, Engenharia, Computação ou Administração. Conhecimento em Excel avançado; Python ou SQL será um diferencial.',
 'aberta'),
(1, 'Estágio em Suporte Técnico',
 'Atendimento a usuários, instalação e configuração de equipamentos e softwares.',
 'Cursando Redes de Computadores, Ciência da Computação ou áreas afins. Boa comunicação.',
 'pausada'),
(1, 'Estágio em Marketing Digital',
 'Produção de conteúdo para redes sociais e acompanhamento de métricas de campanhas.',
 'Cursando Publicidade, Marketing ou Jornalismo.',
 'fechada');
