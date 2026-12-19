# Static schedule profile (GTFS.zip)

Generated 2026-12-18 22:02 by `tm-schedule profile` from `GTFS_20261218T092051Z.zip` (115.8 MB, published 2026-12-18 09:20 UTC).

SHA-256: `4e97d8d469b8607680d60bf07453da00f9b5f511153d23404298e207d275cea2`

## Files

| File | Rows | Size (MB, unzipped) | Columns | Always empty |
| --- | ---: | ---: | --- | --- |
| agency.txt | 7 | 0.0 | agency_id, agency_name, agency_url, agency_timezone, agency_lang, agency_phone, agency_fare_url | — |
| calendar.txt | 7 | 0.0 | service_id, monday, tuesday, wednesday, thursday, friday, saturday, sunday, start_date, end_date | — |
| calendar_dates.txt | 133 | 0.0 | service_id, date, exception_type | — |
| fare_attributes.txt | 1 | 0.0 | fare_id, price, currency_type, payment_method, transfers, agency_id, transfer_duration | transfers |
| feed_info.txt | 1 | 0.0 | feed_publisher_name, feed_start_date, feed_version, feed_end_date, feed_lang, feed_publisher_url, feed_contact_email | — |
| frequencies.txt | 14 | 0.0 | trip_id, start_time, end_time, headway_secs | — |
| routes.txt | 1,054 | 0.1 | agency_id, route_color, route_id, route_long_name, route_short_name, route_text_color, route_type | — |
| shapes.txt | 941,756 | 44.2 | shape_id, shape_pt_lat, shape_pt_lon, shape_pt_sequence | — |
| stops.txt | 8,343 | 0.6 | location_type, parent_station, stop_code, stop_id, stop_lat, stop_lon, stop_name, wheelchair_boarding, zone_id | — |
| trips.txt | 174,684 | 5.8 | route_id, service_id, shape_id, trip_headsign, trip_id | trip_headsign |
| stop_times.txt | 8,871,317 | 542.9 | trip_id, arrival_time, departure_time, stop_id, stop_sequence, stop_headsign, timepoint, shape_dist_traveled | — |

## Checks

- All required GTFS files are present.
- Routes by type: bus: 1,053, 6: 1
- Trips: 174,684 distinct trip_id, 3 service calendars
- Stop times: 174,684 trips have times; 0 rows point to a trip that is not in trips.txt
- Times after midnight (hour 24 or more): 41,686 rows, latest hour 26
- calendar.txt covers 20260101 to 20271231
- calendar_dates.txt covers 20260101 to 20261225 (added: 19, removed: 114)
