import logging
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from .config import Settings

logger = logging.getLogger(__name__)


class Database:
    def __init__(self, settings: Settings):
        self.pool = AsyncConnectionPool(
            conninfo=settings.supabase_db_url,
            min_size=0,
            max_size=settings.database_pool_size,
            timeout=8,
            kwargs={"row_factory": dict_row, "connect_timeout": 5},
            open=False,
        ) if settings.supabase_db_url else None

    async def open(self):
        if self.pool:
            await self.pool.open(wait=False)

    async def close(self):
        if self.pool:
            await self.pool.close()

    async def ping(self) -> bool:
        if not self.pool:
            return False
        try:
            async with self.pool.connection() as conn:
                await conn.execute("select 1")
            return True
        except Exception:
            logger.exception("database health check failed")
            return False


def get_db():
    from .main import app
    return app.state.db
