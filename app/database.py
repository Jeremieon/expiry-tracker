import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# Connection details point at the "db" Postgres service defined in
# docker-compose.yml. The data itself lives in the named "pg-data" volume
# so it survives container restarts, rebuilds and `docker compose down`.
#
# DATABASE_URL can be set directly to override; otherwise it is assembled
# from the same POSTGRES_* values the db container is configured with.
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    user = os.getenv("POSTGRES_USER", "expiry")
    password = os.getenv("POSTGRES_PASSWORD", "expiry")
    host = os.getenv("POSTGRES_HOST", "db")
    port = os.getenv("POSTGRES_PORT", "5432")
    name = os.getenv("POSTGRES_DB", "expiry")
    DATABASE_URL = f"postgresql+psycopg://{user}:{password}@{host}:{port}/{name}"

# pool_pre_ping recycles connections that the server dropped (e.g. after the
# db container restarts) instead of handing the app a dead socket.
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()
