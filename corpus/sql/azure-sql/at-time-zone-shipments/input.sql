INSERT INTO dw.shipments_local (shipment_id, shipped_at_local, region)
SELECT shipment_id, shipped_at AT TIME ZONE 'UTC' AT TIME ZONE 'Pacific Standard Time', region
FROM dbo.shipments
