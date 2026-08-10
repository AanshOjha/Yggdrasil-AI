import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv

load_dotenv()

# Prefer a full `DATABASE_URL` if provided (used in local dev), otherwise
# construct from individual parts and default DB host to `db` for Docker.
database_url = os.environ.get("DATABASE_URL")
if not database_url:
    db_host = os.environ.get("DB_HOST", "db")
    db_user = os.environ.get("DB_USER", "yggdrasil")
    db_password = os.environ.get("DB_PASSWORD", "password123")
    db_name = os.environ.get("DB_NAME", "yggdrasil")
    database_url = f"postgresql://{db_user}:{db_password}@{db_host}:5432/{db_name}"

SQLALCHEMY_DATABASE_URL = database_url

engine = create_engine(SQLALCHEMY_DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
