CREATE TABLE mart.event_totals AS
SELECT e.event_id,
       transform(e.tags, t -> upper(t)) AS tags_upper,
       aggregate(e.items, 0, (acc, x) -> acc + x.qty) AS total_qty,
       size(filter(e.items, x -> x.qty > 0)) AS positive_lines
FROM sales.events e;
