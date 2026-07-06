import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

#  Connects SQLAlchemy to the PostgreSQL database with standard connection pooling.

DATABASE_URL = os.getenv(
    "DATABASE_URL", 
    "postgresql://postgres:postgres@localhost:5432/interview_db"
)

# Connect with pooling and configuration
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
