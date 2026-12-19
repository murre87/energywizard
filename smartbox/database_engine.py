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

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, 
    pool_size=5, 
    max_overflow=10, 
    pool_pre_ping=True  # Säkerställer att döda anslutningar rensas bort
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()