"""Revenue OS workers: the event relay, the purge command, and the S03 processes around Temporal.

Contract: ``docs/architecture/S02_DB_RELAY_DESIGN.md`` sections 3, 5 and 10, and
``docs/architecture/S03_WORKFLOW_DESIGN.md`` sections 2, 8 and 9. The only network connections are to
PostgreSQL and to Temporal on 127.0.0.1. No model, no message, no external effect.
"""
