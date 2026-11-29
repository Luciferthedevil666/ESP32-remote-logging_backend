import asyncio
import csv
import io
import logging
import secrets
import sys
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from psycopg import errors
from psycopg.types.json import Jsonb

from .config import get_settings
from .database import Database, get_db
from .schemas import DeviceCreate, DevicePatch, LogBatch, LoginRequest
from .security import (admin_session, clear_rate_limit, key_hash, new_api_key,
                       rate_limit, require_admin, serializer, verify_password)
from .services import audit, keepalive, utc_now

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

settings = get_settings()
logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO), format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = Database(settings)
    await app.state.db.open()
    task = None
    if settings.keepalive_enabled and settings.keepalive_url:
        task = asyncio.create_task(keepalive(settings.keepalive_url, settings.keepalive_interval, settings.keepalive_timeout))
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await app.state.db.close()


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)


def unavailable(exc: Exception):
    logger.exception("database operation failed", exc_info=exc)
    raise HTTPException(503, "Database temporarily unavailable") from exc


@app.get("/health")
async def health(db: Database = Depends(get_db)):
    connected = await db.ping()
    return JSONResponse(status_code=200 if connected else 503, content={
        "status": "ok" if connected else "degraded", "database": "connected" if connected else "unavailable",
        "timestamp": utc_now(), "version": settings.app_version,
    })


@app.post("/api/v1/auth/login")
async def login(data: LoginRequest, request: Request, response: Response, db: Database = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    rate_limit(ip)
    if not (settings.admin_username and settings.admin_password_hash and
            secrets.compare_digest(data.username, settings.admin_username) and
            verify_password(data.password, settings.admin_password_hash)):
        await audit(db, data.username[:100], "login_failed")
        raise HTTPException(401, "Invalid credentials")
    clear_rate_limit(ip)
    csrf = secrets.token_urlsafe(32)
    response.set_cookie("wms_session", serializer().dumps({"u": data.username, "c": csrf}),
                        max_age=settings.session_expire_minutes * 60, httponly=True,
                        secure=settings.app_env == "production", samesite="strict", path="/")
    await audit(db, data.username, "login")
    return {"username": data.username, "csrf_token": csrf}


@app.post("/api/v1/auth/logout")
async def logout(response: Response, db: Database = Depends(get_db), admin: str = Depends(require_admin)):
    response.delete_cookie("wms_session", path="/", samesite="strict", secure=settings.app_env == "production")
    await audit(db, admin, "logout")
    return {"status": "success"}


@app.get("/api/v1/auth/me")
async def me(request: Request):
    data = admin_session(request)
    return {"username": data["u"], "csrf_token": data["c"]}


@app.post("/api/v1/logs/batch")
async def ingest(request: Request, db: Database = Depends(get_db)):
    maximum = settings.max_request_size_mb * 1024 * 1024
    try:
        declared_size = int(request.headers.get("content-length", "0") or 0)
    except ValueError:
        raise HTTPException(400, "Invalid content length")
    if declared_size > maximum:
        raise HTTPException(413, "Payload too large")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > maximum:
            raise HTTPException(413, "Payload too large")
    try:
        batch = LogBatch.model_validate_json(body)
    except Exception as exc:
        from pydantic import ValidationError
        if isinstance(exc, ValidationError):
            raise HTTPException(422, exc.errors(include_context=False, include_url=False)) from exc
        raise HTTPException(400, "Invalid JSON") from exc
    if len(batch.logs) > settings.max_batch_size:
        raise HTTPException(413, "Batch size exceeded")
    token = request.headers.get("Authorization", "")
    if not token.startswith("Bearer ") or not token[7:].strip():
        raise HTTPException(401, "Device API key required")
    if not db.pool:
        raise HTTPException(503, "Database temporarily unavailable")
    try:
        async with db.pool.connection() as conn:
            async with conn.transaction():
                device = await (await conn.execute(
                    "select device_id, is_active from public.devices where device_id=%s and api_key_hash=%s",
                    (batch.device_id, key_hash(token[7:].strip())))).fetchone()
                if not device:
                    raise HTTPException(401, "Invalid device credentials")
                if not device["is_active"]:
                    raise HTTPException(403, "Device inactive")
                rows = [{
                    "event_id": str(item.event_id),
                    "device_id": batch.device_id,
                    "uptime_ms": item.uptime_ms,
                    "timestamp": item.timestamp.isoformat() if item.timestamp is not None else None,
                    "level": item.level,
                    "tag": item.tag,
                    "task_name": item.task_name,
                    "message": item.message,
                    "metadata": item.metadata,
                } for item in batch.logs]
                inserted = await (await conn.execute("""
                    insert into public.logs
                        (event_id, device_id, uptime_ms, timestamp, level, tag, task_name, message, metadata)
                    select
                        event_id, device_id, uptime_ms, "timestamp", level, tag, task_name, message, metadata
                    from jsonb_to_recordset(%s::jsonb) as x(
                        event_id uuid,
                        device_id varchar,
                        uptime_ms bigint,
                        "timestamp" timestamptz,
                        level varchar,
                        tag varchar,
                        task_name varchar,
                        message text,
                        metadata jsonb
                    )
                    on conflict (event_id) do nothing
                    returning id
                """, (Jsonb(rows),))).fetchall()
                await conn.execute("update public.devices set last_seen=now(), firmware_version=coalesce(%s,firmware_version), updated_at=now() where device_id=%s",
                                   (batch.firmware_version, batch.device_id))
        return {
            "status": "success",
            "device_id": batch.device_id,
            "received": len(rows),
            "inserted": len(inserted),
            "duplicates": len(rows) - len(inserted),
            "received_at": utc_now(),
        }
    except HTTPException:
        raise
    except Exception as exc:
        unavailable(exc)


def filters(device_id, level, tag, search, start, end):
    terms, values = [], []
    if device_id:
        terms.append("device_id=%s"); values.append(device_id)
    if level:
        terms.append("level=%s"); values.append(level)
    if tag:
        terms.append("tag=%s"); values.append(tag)
    if search:
        terms.append("(message ilike %s or tag ilike %s)"); values.extend([f"%{search}%", f"%{search}%"])
    if start:
        terms.append("timestamp >= %s"); values.append(start)
    if end:
        terms.append("timestamp <= %s"); values.append(end)
    return (" where " + " and ".join(terms)) if terms else "", values


@app.get("/api/v1/logs/statistics")
async def statistics(db: Database = Depends(get_db), admin: str = Depends(require_admin)):
    if not db.pool:
        raise HTTPException(503, "Database temporarily unavailable")
    try:
        async with db.pool.connection() as conn:
            devices = await (await conn.execute("select count(*) total, count(*) filter (where is_active) active from public.devices")).fetchone()
            counts = await (await conn.execute("""select count(*) filter (where received_at >= date_trunc('day', now() at time zone 'UTC') at time zone 'UTC') today,
                count(*) filter (where level='ERROR') errors, count(*) filter (where level='WARN') warnings from public.logs""")).fetchone()
            severity = await (await conn.execute("select level, count(*) count from public.logs group by level")).fetchall()
            by_device = await (await conn.execute("select device_id, count(*) count from public.logs group by device_id order by count desc limit 10")).fetchall()
            timeline = await (await conn.execute("""select date_trunc('hour',received_at) bucket, count(*) count,
                count(*) filter (where level='ERROR') errors from public.logs where received_at >= now()-interval '24 hours'
                group by 1 order by 1""")).fetchall()
        return {"total_devices": devices["total"], "active_devices": devices["active"],
                "inactive_devices": devices["total"]-devices["active"], "logs_today": counts["today"],
                "errors": counts["errors"], "warnings": counts["warnings"],
                "severity": severity, "by_device": by_device, "timeline": timeline}
    except Exception as exc:
        unavailable(exc)


@app.get("/api/v1/logs")
async def list_logs(page: int = Query(1, ge=1), page_size: int = Query(25, ge=1),
                    device_id: str | None = None, level: str | None = None, tag: str | None = None,
                    search: str | None = Query(None, max_length=200), start: datetime | None = None,
                    end: datetime | None = None, db: Database = Depends(get_db), admin: str = Depends(require_admin)):
    if page_size > settings.max_page_size:
        raise HTTPException(422, "Page size exceeds maximum")
    if level and level not in ("ERROR", "WARN", "INFO", "DEBUG", "VERBOSE"):
        raise HTTPException(422, "Invalid level")
    where, values = filters(device_id, level, tag, search, start, end)
    if not db.pool:
        raise HTTPException(503, "Database temporarily unavailable")
    try:
        async with db.pool.connection() as conn:
            total = (await (await conn.execute("select count(*) total from public.logs" + where, values)).fetchone())["total"]
            rows = await (await conn.execute("select * from public.logs" + where + " order by timestamp desc nulls last, id desc limit %s offset %s",
                                             [*values, page_size, (page-1)*page_size])).fetchall()
        return {"items": rows, "total": total, "page": page, "page_size": page_size}
    except Exception as exc:
        unavailable(exc)


@app.get("/api/v1/logs/export")
async def export_logs(device_id: str | None = None, level: str | None = None, tag: str | None = None,
                      search: str | None = Query(None, max_length=200), start: datetime | None = None,
                      end: datetime | None = None, db: Database = Depends(get_db), admin: str = Depends(require_admin)):
    if level and level not in ("ERROR", "WARN", "INFO", "DEBUG", "VERBOSE"):
        raise HTTPException(422, "Invalid level")
    if not db.pool:
        raise HTTPException(503, "Database temporarily unavailable")
    where, values = filters(device_id, level, tag, search, start, end)
    async def generate():
        output = io.StringIO()
        writer = csv.writer(output)
        columns = ("id", "event_id", "uptime_ms", "timestamp", "received_at", "device_id", "level", "tag", "task_name", "message", "metadata")
        writer.writerow(columns)
        yield output.getvalue()
        try:
            async with db.pool.connection() as conn:
                async with conn.cursor(name="wms_export") as cursor:
                    await cursor.execute("select " + ",".join(columns) + " from public.logs" + where + " order by timestamp desc nulls last, id desc", values)
                    while rows := await cursor.fetchmany(500):
                        output.seek(0); output.truncate(0)
                        for row in rows:
                            cells = [str(value) if value is not None else "" for value in row.values()]
                            writer.writerow(["'" + cell if cell.startswith(("=", "+", "-", "@")) else cell for cell in cells])
                        yield output.getvalue()
        except Exception:
            logger.exception("log export failed")
    return StreamingResponse(generate(), media_type="text/csv", headers={"Content-Disposition":"attachment; filename=wms-logs.csv"})


@app.get("/api/v1/logs/{log_id}")
async def get_log(log_id: int, db: Database = Depends(get_db), admin: str = Depends(require_admin)):
    try:
        async with db.pool.connection() as conn:
            row = await (await conn.execute("select * from public.logs where id=%s", (log_id,))).fetchone()
        if not row:
            raise HTTPException(404, "Log not found")
        return row
    except HTTPException:
        raise
    except Exception as exc:
        unavailable(exc)


DEVICE_COLUMNS = "id,device_id,device_name,firmware_version,hardware_version,is_active,last_seen,created_at,updated_at"


@app.get("/api/v1/devices")
async def list_devices(db: Database = Depends(get_db), admin: str = Depends(require_admin)):
    try:
        async with db.pool.connection() as conn:
            return await (await conn.execute(f"select {DEVICE_COLUMNS} from public.devices order by device_id")).fetchall()
    except Exception as exc:
        unavailable(exc)


@app.get("/api/v1/devices/{device_id}")
async def get_device(device_id: str, db: Database = Depends(get_db), admin: str = Depends(require_admin)):
    try:
        async with db.pool.connection() as conn:
            row = await (await conn.execute(f"select {DEVICE_COLUMNS} from public.devices where device_id=%s", (device_id,))).fetchone()
            if not row:
                raise HTTPException(404, "Device not found")
            metrics = await (await conn.execute("select count(*) log_volume, count(*) filter (where level='ERROR') error_count from public.logs where device_id=%s", (device_id,))).fetchone()
        return {**row, **metrics}
    except HTTPException:
        raise
    except Exception as exc:
        unavailable(exc)


@app.post("/api/v1/devices", status_code=201)
async def create_device(data: DeviceCreate, db: Database = Depends(get_db), admin: str = Depends(require_admin)):
    raw = new_api_key()
    try:
        async with db.pool.connection() as conn:
            row = await (await conn.execute(f"""insert into public.devices
                (device_id, device_name, firmware_version, hardware_version, api_key_hash)
                values (%s, %s, %s, %s, %s) returning {DEVICE_COLUMNS}""",
                (data.device_id, data.device_name, data.firmware_version,
                 data.hardware_version, key_hash(raw)))).fetchone()
        await audit(db, admin, "device_registration", data.device_id)
        return {**row, "api_key": raw}
    except errors.UniqueViolation:
        raise HTTPException(409, "Device ID already exists")
    except Exception as exc:
        unavailable(exc)


@app.patch("/api/v1/devices/{device_id}")
async def patch_device(device_id: str, data: DevicePatch, db: Database = Depends(get_db), admin: str = Depends(require_admin)):
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(422, "No changes supplied")
    assignments = ", ".join(f"{name}=%s" for name in changes)
    try:
        async with db.pool.connection() as conn:
            row = await (await conn.execute(f"update public.devices set {assignments}, updated_at=now() where device_id=%s returning {DEVICE_COLUMNS}",
                                            [*changes.values(), device_id])).fetchone()
        if not row:
            raise HTTPException(404, "Device not found")
        await audit(db, admin, "device_update", device_id, changes)
        return row
    except HTTPException:
        raise
    except Exception as exc:
        unavailable(exc)


@app.delete("/api/v1/devices/{device_id}/api-key")
async def revoke_key(device_id: str, db: Database = Depends(get_db), admin: str = Depends(require_admin)):
    try:
        async with db.pool.connection() as conn:
            row = await (await conn.execute("update public.devices set api_key_hash=%s, is_active=false, updated_at=now() where device_id=%s returning device_id",
                                            (key_hash(new_api_key()), device_id))).fetchone()
        if not row:
            raise HTTPException(404, "Device not found")
        await audit(db, admin, "api_key_revocation", device_id)
        return {"status": "revoked", "device_id": device_id}
    except HTTPException:
        raise
    except Exception as exc:
        unavailable(exc)
