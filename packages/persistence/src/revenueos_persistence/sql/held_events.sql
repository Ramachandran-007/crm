-- Second line of SR-78/SR-84/SR-85: held-back and suppressed events of every tenant.
-- One text for both readers: infra/local/s02-operator.sh check-events (psql, superuser over the
-- container socket) and revenueos_persistence.held_events (inspector, tests). Both replace the one
-- variable. The reader must see all tenants; a role bound by row level security would see nothing.
SELECT o.id AS event_id, o.tenant_id, f.finding,
       floor(extract(epoch FROM now() - o.occurred_at))::bigint AS age_seconds
  FROM outbox_events o
 CROSS JOIN LATERAL (
        SELECT 'published_without_inbox_row' AS finding
         WHERE o.published_at IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM consumer_inbox i
                            WHERE i.tenant_id = o.tenant_id AND i.event_id = o.id AND i.consumer = o.delivered_by)
        UNION ALL
        SELECT 'quarantined' WHERE o.quarantined_at IS NOT NULL
        UNION ALL
        SELECT 'waiting_too_long'
         WHERE o.published_at IS NULL AND o.quarantined_at IS NULL
           AND o.occurred_at < now() - make_interval(secs => :limit_seconds)
       ) f
 ORDER BY o.occurred_at, o.id, f.finding
