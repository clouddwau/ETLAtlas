INSERT INTO mart.event_tags (event_id, tag)
SELECT e.event_id, t.tag
FROM public.events e
CROSS JOIN LATERAL unnest(e.tags) AS t(tag);

INSERT INTO mart.event_tags (event_id, tag)
SELECT e.event_id, item ->> 'sku'
FROM public.events e,
     jsonb_array_elements(e.payload -> 'items') AS item;
