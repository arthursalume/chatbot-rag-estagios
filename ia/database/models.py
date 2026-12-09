"""
Modelos SQLAlchemy (ORM) das tabelas do banco relacional.

Espelham o Diagrama Entidade-Relacionamento aprovado no TCC (Figura 4) e o
database/schema.sql do repositório. As tabelas são CRIADAS por esse script (e
gerenciadas pelo módulo PHP); aqui o Python apenas as LÊ, então nunca chamamos
create_all().

Os nomes das tabelas ficam em minúsculas, exatamente como no schema.sql: no
Windows o MySQL ignora maiúsculas/minúsculas, mas no Linux não, e um nome
diferente faria as consultas falharem.

As datas são preenchidas pelo próprio banco (DEFAULT CURRENT_TIMESTAMP);
server_default avisa o SQLAlchemy disso, para ele não enviar NULL num INSERT.

As colunas de status são mapeadas como String (e não como Enum) de propósito:
o próprio MySQL já restringe os valores permitidos via ENUM, e assim o Python
não quebra caso a lista de status evolua no lado PHP.
"""

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, func

from database.connection import Base


class Administrador(Base):
    __tablename__ = "administrador"

    id_admin = Column(Integer, primary_key=True)
    nome = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False, unique=True)
    # A coluna senha_hash existe na tabela, mas NÃO é mapeada de propósito:
    # o microsserviço de IA nunca precisa dela, então ela nunca é lida.


class Estudante(Base):
    __tablename__ = "estudante"

    id_estudante = Column(Integer, primary_key=True)
    nome = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False, unique=True)
    # Assim como no administrador, senha_hash (usada no login do portal PHP)
    # não é mapeada.
    curso = Column(String(100))
    perfil_habilidades = Column(Text)
    data_cadastro = Column(DateTime, nullable=False, server_default=func.now())


class Vaga(Base):
    __tablename__ = "vaga"

    id_vaga = Column(Integer, primary_key=True)
    id_admin = Column(Integer, ForeignKey("administrador.id_admin"), nullable=False)
    # Edital que originou a vaga (opcional: vagas de empresas não têm edital).
    id_documento = Column(Integer, ForeignKey("documento_institucional.id_documento"))
    titulo = Column(String(255), nullable=False)
    descricao = Column(Text)
    requisitos = Column(Text)
    status = Column(String(20), nullable=False)  # aberta | fechada | pausada
    # Vaga sugerida pela LLM a partir do edital; nasce "pausada" até a revisão do admin.
    gerada_por_ia = Column(Boolean, nullable=False, server_default="0")
    data_criacao = Column(DateTime, nullable=False, server_default=func.now())


class Candidatura(Base):
    __tablename__ = "candidatura"

    id_estudante = Column(Integer, ForeignKey("estudante.id_estudante"), primary_key=True)
    id_vaga = Column(Integer, ForeignKey("vaga.id_vaga"), primary_key=True)
    status = Column(String(20), nullable=False)  # em_analise | aprovado | rejeitado
    data_inscricao = Column(DateTime, nullable=False, server_default=func.now())


class DocumentoInstitucional(Base):
    __tablename__ = "documento_institucional"

    id_documento = Column(Integer, primary_key=True)
    id_admin = Column(Integer, ForeignKey("administrador.id_admin"), nullable=False)
    titulo = Column(String(255), nullable=False)
    tipo = Column(String(20), nullable=False)  # edital | regulamento | manual | outro
    # Edital de regras gerais que rege este documento (ex.: edital local -> edital geral).
    id_documento_base = Column(Integer, ForeignKey("documento_institucional.id_documento"))
    caminho_arquivo = Column(String(255), nullable=False)
    status_vetorizacao = Column(Boolean, nullable=False)
    data_upload = Column(DateTime, nullable=False, server_default=func.now())


class MensagemHistorico(Base):
    __tablename__ = "mensagem_historico"

    id_mensagem = Column(Integer, primary_key=True)
    id_estudante = Column(Integer, ForeignKey("estudante.id_estudante"), nullable=False)
    id_sessao = Column(String(255), nullable=False)
    remetente = Column(String(20), nullable=False)  # estudante | ia
    conteudo = Column(Text, nullable=False)
    data_envio = Column(DateTime, nullable=False, server_default=func.now())
