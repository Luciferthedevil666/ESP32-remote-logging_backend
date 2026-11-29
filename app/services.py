import asyncio
import logging
from datetime import datetime, timezone
import httpx
from psycopg.types.json import Jsonb

logger = logging.getLogger(__name__)


async def audit(db, username: str, action: str, target: str | None = None, metadata: dict | None = None):
    if not db.pool:
        return
    try:
        async with db.pool.connection() as conn:
            await conn.execute(
                "insert into public.audit_logs (admin_username, action, target, metadata) values (%s,%s,%s,%s)",
                (username, action, target, Jsonb(metadata or {})),
            )
    except Exception:
        logger.exception("audit write failed")


async def keepalive(url: str, interval: int, timeout: float):
    async with httpx.AsyncClient(timeout=timeout) as client:
        while True:
            await asyncio.sleep(interval)
            try:
                response = await client.get(url)
                response.raise_for_status()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("keepalive failed: %s", type(exc).__name__)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
