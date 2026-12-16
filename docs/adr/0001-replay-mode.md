# ADR 0001: Replay archived snapshots through the live code path

- Status: accepted
- Date: 2026-12-11

## Context

TransMilenio's GTFS-Realtime feed only shows the current moment. It keeps no history, so a
snapshot nobody saved is lost. The feed is also unreliable: it stops every night at 23:59, it
stayed frozen for almost 8 hours on 2026-11-20 and 2026-11-23, it returned 0 vehicles on
2026-11-24, and on 2026-12-11 the portal said real-time data was down for maintenance.

We cannot build and test a streaming pipeline that only works when the publisher is up.

## Decision

1. The live producer saves every changed snapshot to `data/raw/YYYY/MM/DD/<kind>_<UTC>.pb.gz`.
2. A replay command reads archived snapshots, oldest first, and sends them through **the same
   pipeline classes** used in live mode. Only the source of the bytes changes.
3. The folder layout matches the community archive at
   https://github.com/Fozzy3/parallel-computing-final (2026-11-11 to 2026-11-24), so replay reads
   our own captures and that archive the same way.
4. Validation uses the feed header time, not the wall clock, so a replayed day behaves exactly
   like the original day.

## Consequences

- Development, tests and demos work while the feed is down.
- Any bug found on an archived day can be reproduced exactly.
- Raw snapshots take about 450 MB per day of capture; retention must be managed.
- Archive files are not ours: they stay out of git (`data/` is ignored) and the README credits
  the source.
