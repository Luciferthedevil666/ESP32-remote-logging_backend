# API documentation

All endpoints use JSON. Production should use HTTPS. The interactive OpenAPI document is at `/docs`.

## Authentication

`POST /api/v1/auth/login` with `{ "username": "...", "password": "..." }` sets an HTTP-only signed session cookie and returns `username` and `csrf_token`. The frontend sends `X-CSRF-Token` on authenticated POST, PATCH, and DELETE requests. `GET /api/v1/auth/me` returns the current username and CSRF token. `POST /api/v1/auth/logout` clears the cookie. The cookie expires after `SESSION_EXPIRE_MINUTES` and is Secure in production. Five failed attempts from an IP within five minutes produce 429; use one process for consistent in-memory limits.

## Device ingestion

`POST /api/v1/logs/batch` requires `Authorization: Bearer <device-api-key>`. See [device integration](DEVICE_INTEGRATION.md). This endpoint does not use admin cookies.

## Dashboard

`GET /api/v1/logs?page=1&page_size=25&device_id=WMS-001&level=ERROR&tag=RFID&search=timeout&start=2026-11-27T00:00:00Z&end=2026-11-27T23:59:59Z` returns `{items,total,page,page_size}` in descending event time. `page_size` is capped by `MAX_PAGE_SIZE`. `GET /api/v1/logs/export` accepts the same filters and streams CSV. `GET /api/v1/logs/{id}` returns one event. `GET /api/v1/logs/statistics` returns device counts, today's UTC received log count, total error and warning counts, severity/device distributions, and a 24-hour hourly timeline.

`GET /api/v1/devices` returns devices without key hashes. `GET /api/v1/devices/{device_id}` includes log volume and error count. `POST /api/v1/devices` accepts `device_id`, `device_name`, `device_mode`, optional firmware and hardware versions. It returns the new raw `api_key` **once**. `PATCH /api/v1/devices/{device_id}` changes allowed profile fields or `is_active`. `DELETE /api/v1/devices/{device_id}/api-key` replaces the stored hash with a hash of an undisclosed random key and deactivates the device. To reconnect after revocation, register a new device ID; key rotation can be added later.

`GET /health` returns status, database connectivity, UTC timestamp, and version; it returns 503 when the database is unavailable.

Common errors: 400 malformed JSON, 401 missing/invalid credentials, 403 inactive device or invalid CSRF token, 404 missing resource, 409 duplicate device ID, 413 oversized batch/body, 422 invalid input, 429 login throttling, 503 database unavailable. Database stack traces are server-only.
