from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from .config import settings

_engine = create_async_engine(
    str(settings.data_base.sql_url),
    # A database error's text otherwise quotes the values it was given, and
    # that text ends in the log: statement rows, password hashes.
    hide_parameters=True,
)
_session_factory = async_sessionmaker(
    _engine, class_=AsyncSession, expire_on_commit=False
)


async def get_session() -> AsyncGenerator[AsyncSession]:
    async with _session_factory() as session:
        yield session
