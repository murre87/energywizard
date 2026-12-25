import os
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

DB_HOST = os.environ.get("POSTGRES_HOST", "postgres-smartbox")
DB_USER = os.environ.get("POSTGRES_USER")
DB_PASS = os.environ.get("POSTGRES_PASSWORD")
DB_NAME = os.environ.get("POSTGRES_DB")

# Använder psycopg (version 3) dialekt för maximal prestanda och kompatibilitet
# URL.create escaper användare/lösenord: ett lösenord med @, : eller /
# bryter annars anslutningen eller pekar den fel.
SQLALCHEMY_DATABASE_URL = URL.create(
    "postgresql+psycopg", username=DB_USER, password=DB_PASS,
    host=DB_HOST, database=DB_NAME)

# Pool- och frågetak (2026-12-21, hus 684a1da6/556484fe): utan tak väntade en fråga på en ledig
# anslutning i 30 s (SQLAlchemy-standard) och höll den sedan utan tidsgräns, så en långsam databas
# band upp alla anslutningar i alla processer samtidigt. Nu: högst 5+5 anslutningar, 5 s poolväntan,
# 5 s låsväntan och 2 min frågetak - samma sorts gränser som settings.CONNECT_OPTS, fast kortare
# eftersom de här frågorna (planer, rapporter, skuggjämförelser) aldrig ska blockera styrningen.
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    pool_size=5,
    max_overflow=5,
    pool_timeout=5,
    pool_pre_ping=True,  # Säkerställer att döda anslutningar rensas bort
    connect_args={"connect_timeout": 10,
                  "options": "-c lock_timeout=5000 -c statement_timeout=120000 -c idle_in_transaction_session_timeout=120000"},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()