# ADR 0002: Deduplicate in the producer, and again in Spark

- Status: accepted
- Date: 2026-12-11

## Context

The data profile shows that 7.3 % of vehicle reports repeat from one snapshot to the next, and
sometimes the feed refreshes its header while every report stays the same (5,547 repeated
reports in one snapshot on 2026-11-18 07:21 Bogotá time). Kafka itself can also deliver a
message more than once if a client retries.

## Decision

- **Producer:** publish a report only if its `vehicle_ts` is newer than the last one published
  for that vehicle (in-memory state, one integer per vehicle, about 6,000 vehicles). Older
  reports are dropped as well.
- **Kafka:** the producer is idempotent (`enable.idempotence=true`, `acks=all`), so retries do
  not create duplicates inside a partition. Messages are keyed by vehicle id, which keeps each
  bus's reports in order.
- **Spark (milestone 3):** deduplicate again on `(vehicle_id, vehicle_ts)` within the watermark,
  because the producer's memory is lost on restart.

## Consequences

- About 7 % less data reaches Kafka.
- After a producer restart, the first snapshot may repeat reports that are already in Kafka;
  Spark removes them. Downstream results stay exact.
