# Data profile: TransMilenio GTFS-Realtime

Generated 2026-12-11 15:26 UTC by `scripts/explore_feed.py` from 17 archived files.

## Snapshots

- 16 positions snapshots from 2026-11-18 12:20:02 UTC (07:20:02 Bogotá) to 2026-11-18 12:30:44 UTC (07:30:44 Bogotá)
- Feed header changes every 35 s (median), longest gap 84 s
- Snapshot size: 232,149 bytes (median, as stored)

| Downloaded | Header time | Vehicles | New reports |
| --- | --- | --- | --- |
| 2026-11-18 12:20:02 UTC (07:20:02 Bogotá) | 2026-11-18 12:19:52 UTC (07:19:52 Bogotá) | 5,522 | 5,522 |
| 2026-11-18 12:20:43 UTC (07:20:43 Bogotá) | 2026-11-18 12:20:26 UTC (07:20:26 Bogotá) | 5,539 | 5,472 |
| 2026-11-18 12:21:02 UTC (07:21:02 Bogotá) | 2026-11-18 12:20:58 UTC (07:20:58 Bogotá) | 5,547 | 5,481 |
| 2026-11-18 12:21:43 UTC (07:21:43 Bogotá) | 2026-11-18 12:21:33 UTC (07:21:33 Bogotá) | 5,547 | 0 |
| 2026-11-18 12:22:23 UTC (07:22:23 Bogotá) | 2026-11-18 12:22:08 UTC (07:22:08 Bogotá) | 5,560 | 5,495 |
| 2026-11-18 12:23:23 UTC (07:23:23 Bogotá) | 2026-11-18 12:23:07 UTC (07:23:07 Bogotá) | 5,571 | 5,507 |
| 2026-11-18 12:24:02 UTC (07:24:02 Bogotá) | 2026-11-18 12:23:44 UTC (07:23:44 Bogotá) | 5,572 | 5,505 |
| 2026-11-18 12:24:22 UTC (07:24:22 Bogotá) | 2026-11-18 12:24:19 UTC (07:24:19 Bogotá) | 5,584 | 5,520 |
| 2026-11-18 12:25:02 UTC (07:25:02 Bogotá) | 2026-11-18 12:24:54 UTC (07:24:54 Bogotá) | 5,585 | 5,518 |
| 2026-11-18 12:26:23 UTC (07:26:23 Bogotá) | 2026-11-18 12:26:07 UTC (07:26:07 Bogotá) | 5,583 | 5,516 |
| 2026-11-18 12:27:02 UTC (07:27:02 Bogotá) | 2026-11-18 12:26:42 UTC (07:26:42 Bogotá) | 5,580 | 5,511 |
| 2026-11-18 12:27:23 UTC (07:27:23 Bogotá) | 2026-11-18 12:27:19 UTC (07:27:19 Bogotá) | 5,576 | 5,507 |
| 2026-11-18 12:28:02 UTC (07:28:02 Bogotá) | 2026-11-18 12:27:54 UTC (07:27:54 Bogotá) | 5,544 | 5,475 |
| 2026-11-18 12:29:23 UTC (07:29:23 Bogotá) | 2026-11-18 12:29:18 UTC (07:29:18 Bogotá) | 5,552 | 5,489 |
| 2026-11-18 12:30:02 UTC (07:30:02 Bogotá) | 2026-11-18 12:29:53 UTC (07:29:53 Bogotá) | 5,556 | 5,495 |
| 2026-11-18 12:30:44 UTC (07:30:44 Bogotá) | 2026-11-18 12:30:28 UTC (07:30:28 Bogotá) | 5,618 | 5,553 |

## Field coverage

| Field | Present |
| --- | --- |
| `vehicle_id` | 100.0 % |
| `vehicle_label` | 100.0 % |
| `license_plate` | 100.0 % |
| `trip_id` | 100.0 % |
| `route_id` | 100.0 % |
| `start_date` | 100.0 % |
| `start_time` | 100.0 % |
| `stop_id` | 100.0 % |
| `stop_sequence` | 100.0 % |
| `lat` | 100.0 % |
| `lon` | 100.0 % |
| `vehicle_ts` | 100.0 % |
| `bearing` | 0.0 % |
| `speed` | 0.0 % |
| `occupancy_status` | 0.0 % |
| `current_status` | 0.0 % |

## Timing

- Feed header minus vehicle report time: median 54 s, p95 80 s, max 6,561,629 s
- Older than 5 min: 0.7 %; older than 30 min: 0.4 %
- Reports repeated from an earlier snapshot: 7.3 % (6,470 of 89,036)

## Validation with the current rules

| Result | Reports | Share |
| --- | --- | --- |
| valid | 88,544 | 99.4 % |
| stale | 484 | 0.5 % |
| missing_position | 8 | 0.0 % |

## Coverage

- Distinct vehicles: 5,990; distinct routes: 667
- Busiest routes (reports): 13833 (810), 13179 (608), 13177 (556), 13840 (492), 13780 (437)
- First letter of vehicle labels: Z: 65,111, K: 3,794, T: 3,581, N: 2,868, D: 2,804, U: 2,308, E: 2,284, A: 1,845, B: 1,707, S: 1,373, M: 731, C: 630

## Alerts

- 151 alerts at 2026-11-18 12:30:01 UTC (07:30:01 Bogotá)
- By effect: DETOUR: 151
