INSERT INTO stg.events (event_id, user_id, event_ts_utc, event_date)
SELECT event_id,
       user_id,
       event_ts::timestamp with time zone AS event_ts_utc,
       event_ts::date AS event_date
FROM raw.events;
