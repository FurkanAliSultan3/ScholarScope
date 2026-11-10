from pathlib import Path
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, create_engine, inspect, text
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from sqlalchemy.sql import func

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "scholarscope.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base = declarative_base()

class Project(Base):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True)
    owner_id = Column(String(255), nullable=True, index=True)
    name = Column(String(200), nullable=False)
    description = Column(Text, default="")
    created_at = Column(DateTime, server_default=func.now())
    papers = relationship("Paper", back_populates="project")
    chunks = relationship("Chunk", back_populates="project")
    interactions = relationship("Interaction", back_populates="project")
    searches = relationship("SearchHistory", back_populates="project", cascade="all, delete-orphan")

class Paper(Base):
    __tablename__ = "papers"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    title = Column(Text, nullable=False)
    authors = Column(Text, default="")
    year = Column(String(20), default="")
    venue = Column(Text, default="")
    doi = Column(String(255), default="")
    abstract = Column(Text, default="")
    url = Column(Text, default="")
    external_id = Column(String(255), default="")
    source = Column(String(50), default="")
    tags = Column(Text, default="")
    notes = Column(Text, default="")
    created_at = Column(DateTime, server_default=func.now())
    project = relationship("Project", back_populates="papers")
    chunks = relationship("Chunk", back_populates="paper", cascade="all, delete-orphan")

class Chunk(Base):
    __tablename__ = "chunks"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    paper_id = Column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    page = Column(Integer, default=1)
    section = Column(String(100), default="Document")
    text = Column(Text, nullable=False)
    project = relationship("Project", back_populates="chunks")
    paper = relationship("Paper", back_populates="chunks")

class Interaction(Base):
    __tablename__ = "interactions"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(50), nullable=False)
    question = Column(Text, default="")
    answer = Column(Text, nullable=False)
    evidence_json = Column(Text, default="[]")
    created_at = Column(DateTime, server_default=func.now())
    project = relationship("Project", back_populates="interactions")

class SearchHistory(Base):
    __tablename__ = "search_history"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    owner_id = Column(String(255), nullable=False, index=True)
    query = Column(Text, nullable=False)
    year_from = Column(Integer)
    year_to = Column(Integer)
    page = Column(Integer, default=1)
    sources = Column(Text, default="[]")
    result_count = Column(Integer, default=0)
    created_at = Column(DateTime, server_default=func.now())
    project = relationship("Project", back_populates="searches")

Base.metadata.create_all(engine)

for table_name, column_name, column_type in (
    ("projects", "owner_id", "VARCHAR(255)"),
    ("papers", "tags", "TEXT"),
    ("papers", "notes", "TEXT"),
):
    existing_columns = {column["name"] for column in inspect(engine).get_columns(table_name)}
    if column_name not in existing_columns:
        with engine.begin() as connection:
            connection.execute(text(
                f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"
            ))

if "page" not in {column["name"] for column in inspect(engine).get_columns("search_history")}:
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE search_history ADD COLUMN page INTEGER DEFAULT 1"))
