"""Database session and engine setup."""
import os
from sqlmodel import SQLModel, create_engine, Session

DB_PATH = os.environ.get("YSTR_DB_PATH", "data/ystr.db")
os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)

DATABASE_URL = f"sqlite:///{DB_PATH}"
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)


def init_db():
    # Force model registration
    from . import models  # noqa: F401
    SQLModel.metadata.create_all(engine)


def get_session():
    with Session(engine) as session:
        yield session
