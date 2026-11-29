# ESP32-S3 integration contract

Firmware changes are outside this repository. Configure each device with the service's HTTPS base URL and the one-time API key returned when an administrator registers it.

`POST https://YOUR-APP.onrender.com/api/v1/logs/batch`

Headers: `Authorization: Bearer <individual-device-key>` and `Content-Type: application/json`.

```json
{
  "device_id": "WMS-001", "device_mode": "palletiser", "firmware_version": "1.0.0",
  "logs": [{"event_id":"550e8400-e29b-41d4-a716-446655440000", "timestamp":"2026-11-27T14:30:00+05:30", "level":"INFO", "tag":"RFID", "task_name":"RFID-Task", "message":"RFID tag detected", "metadata":{"rssi":-62}}]
}
```

Required batch fields are `device_id`, `device_mode`, and a nonempty `logs` array. Each log requires a UUID `event_id`, timezone-aware ISO 8601 `timestamp`, `level` (`ERROR`, `WARN`, `INFO`, `DEBUG`, `VERBOSE`), nonempty `tag`, and nonempty `message`. Optional fields: batch `firmware_version`, log `task_name`, and object `metadata`. Maximum message length is 4096 characters. Default maximum is 100 events and 2 MiB per request; deployment may configure lower or higher limits.

Success: `{"status":"success","device_id":"WMS-001","received":1,"inserted":1,"duplicates":0,"timestamp":"2026-11-27T09:00:05Z"}`. `event_id` is unique globally. Generate it once per original event and retain it across retries. Duplicate events are counted but not reinserted. A batch and `last_seen` update share one database transaction; failures roll back the whole batch. Reuse the same IDs when retrying.

Status codes: 200 accepted, 400 invalid JSON, 401 bad/missing key, 403 inactive device, 413 body or batch too large, 422 schema validation failed, 503 database unavailable. Configure a 10–15 second request timeout, persist unsent logs locally if possible, and retry 503/network failures with exponential backoff and jitter. Do not retry 401/403/422 until configuration or payload is corrected. Render Free may take longer after a cold start; allow a longer first timeout and retry safely.
