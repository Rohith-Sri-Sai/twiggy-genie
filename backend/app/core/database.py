from sqlalchemy import URL, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.models.base import Base


def build_database_url(config):
    if config.DATABASE_URL:
        url = make_url(config.DATABASE_URL.get_secret_value())
        if url.drivername not in {'postgresql', 'postgresql+psycopg'}:
            raise ValueError('DATABASE_URL must use postgresql:// or postgresql+psycopg://')
        return url.set(drivername='postgresql+psycopg')
    password = config.POSTGRES_PASSWORD.get_secret_value() if config.POSTGRES_PASSWORD else None
    if not all((config.POSTGRES_USER, password, config.POSTGRES_DB)):
        raise ValueError('Set DATABASE_URL or POSTGRES_USER, POSTGRES_PASSWORD and POSTGRES_DB')
    return URL.create(drivername='postgresql+psycopg', username=config.POSTGRES_USER,
        password=password, host=config.POSTGRES_HOST, port=config.POSTGRES_PORT,
        database=config.POSTGRES_DB)


DATABASE_URL = build_database_url(settings)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)