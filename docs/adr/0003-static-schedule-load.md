# ADR 0003: Load the static schedule as raw text tables and swap it in one transaction

- Status: accepted
- Date: 2026-12-17

## Context

TransMilenio publishes its planned schedule as `GTFS.zip` (about 118 MB), with a new version
announced in `manifest.json` almost every day. The real-time feed only says "bus X is on trip T
near stop S"; to know where that bus should be, the pipeline needs the planned trips and times.

Three things make the load harder than a plain import:

1. We have not seen every file of the real feed yet. Columns can differ from the GTFS
   reference, and real feeds often carry a byte order mark, CRLF line endings, blank lines,
   rows with missing fields, or Windows-1252 text instead of UTF-8.
2. `stop_times.txt` has millions of rows, and GTFS times go past `24:00:00` for trips that
   end after midnight, so they cannot be stored as a SQL `time`.
3. Other parts of the pipeline will query the schedule while a new version is loading.

## Decision

1. **Raw landing layer.** Each `.txt` file becomes a table with one `TEXT` column per header
   column, named after the cleaned header. Values are stored exactly as published (empty cells
   become `NULL`). Typing and modeling (times as seconds after midnight, service calendars per
   date) come in a later step, after profiling the real files with `tm-schedule profile`.
2. **Fast path first, repair only when needed.** Each file is streamed from the zip straight into
   `COPY ... (FORMAT csv)`. If PostgreSQL rejects it, that file alone is reloaded row by row:
   decoded as UTF-8 or Windows-1252, blank lines skipped, short rows padded and long rows cut.
   Repaired rows and non-UTF-8 files are recorded with the load.
3. **Staging and swap.** Tables are built in `gtfs_staging`, indexed for the joins we need, and
   then `gtfs` is dropped and `gtfs_staging` renamed to `gtfs` in the same transaction. Readers
   see either the old schedule or the new one, never a mix. If anything fails (for example a
   required file is missing), the transaction is rolled back and the old schedule stays.
4. **One current version in PostgreSQL.** Every load is recorded in `gtfs_meta.feed_versions`
   (file, SHA-256, publication time, row counts, repairs); loading the same file again is
   skipped. Older versions stay as zips in `data/gtfs`; schedule history will live in Iceberg.
5. An advisory lock lets only one load run at a time.

## Consequences

- A feed with unexpected columns or dirty rows still loads, and the profile shows what to model.
- Every column is text until the modeling step, so queries must cast (`stop_sequence::int`).
- In the test environment, 3 million synthetic `stop_times` rows loaded in about 5 seconds and
  were profiled in about 6; the real feed is larger, and Docker Desktop on a laptop is slower.
- The swap needs a short exclusive lock on the old schema at the end of the load.
