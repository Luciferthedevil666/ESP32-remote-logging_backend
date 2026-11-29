# Manual database setup

Run `schema.sql` and then `indexes.sql` in the Supabase SQL Editor. Neither the application nor its tests create tables. The SQL revokes all access to these tables from Supabase browser roles and enables RLS with policies only for the restricted `wms_app` role. The role starts without a password. Set a strong password with `alter role wms_app password 'YOUR_PRIVATE_PASSWORD';` in the SQL Editor, then construct `SUPABASE_DB_URL` using that role. Never commit that password. Existing project grants should be reviewed before using the scripts on an established database.

`event_id` has a unique constraint and ingestion uses `ON CONFLICT DO NOTHING`, making a retransmitted batch safe. A batch is inserted in one transaction, including `last_seen`. A database error rolls the entire batch back; the device should retry the same event IDs.

At millions of rows, review query plans with `EXPLAIN (ANALYZE, BUFFERS)`, tune indexes based on actual filters, and consider monthly range partitions on `timestamp`. PostgreSQL requires a partitioned table's unique key to include the partition key, so global `event_id` uniqueness would need a separate deduplication table before partitioning. No retention or deletion runs automatically.
