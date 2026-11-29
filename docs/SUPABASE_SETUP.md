# Supabase manual setup

1. Create a project in the [Supabase dashboard](https://supabase.com/dashboard), choose a region near Render, and save its database password privately.
2. The project URL, publishable key, secret key, and JWKS URL do not configure this backend's PostgreSQL connection. The secret key is privileged and must never be placed in the browser or ESP32. See the [credential map](END_TO_END_DEPLOYMENT.md#credential-map).
3. Select **Connect** at the top of the project and copy the **session pooler** PostgreSQL URL if your Render host needs IPv4. Copy the host exactly; pooler hosts cannot be inferred from the region. Use the direct connection only if the host has the required IP connectivity. Keep the client pool small (`DATABASE_POOL_SIZE=3`). Transaction pooling is not needed for this persistent backend.
4. Open **SQL Editor**. Run `database/schema.sql` first, then `database/indexes.sql`. Inspect each file before running it. No application command runs schema changes.
5. The script creates `wms_app` with no password and grants only the operations FastAPI uses. In SQL Editor run `alter role wms_app password 'YOUR_PRIVATE_PASSWORD';` using a strong random password. For the shared session pooler, replace the username in the copied URL with `wms_app.<PROJECT_REF>` and replace its password placeholder with the URL-encoded `wms_app` password. Set `SUPABASE_DB_URL` to that complete URL. Do not save it in source control.
6. Verify `devices`, `logs`, `admin_users`, and `audit_logs` under **Table Editor** or with `select tablename from pg_tables where schemaname='public'`. Verify indexes using `select indexname from pg_indexes where schemaname='public'`.
7. Check that RLS is enabled and `anon`, `authenticated`, and `service_role` have no table grants. The frontend uses FastAPI exclusively. In Supabase Data API settings, disable automatic exposure of new tables if available. Never add public policies for these tables.
8. Verify backend connectivity by starting FastAPI and requesting `/health`. It should report `database: connected`. A 503 means the URL, role grants, networking, or password need review. Do not run ingestion tests against production data until a device has been registered.

The `admin_users` table is reserved for future multiple administrators. The initial release authenticates the single administrator from environment variables and stores only an Argon2id hash. `audit_logs` records sign-in and device operations. RLS is defense in depth; the restricted SQL role accesses tables through explicit grants.

Supabase connection and API security guidance: [Postgres connection methods](https://supabase.com/docs/guides/database/connecting-to-postgres), [Data API security](https://supabase.com/docs/guides/api/securing-your-api).
