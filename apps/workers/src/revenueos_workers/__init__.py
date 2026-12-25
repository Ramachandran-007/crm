"""Revenue OS workers (S02): the event relay with its dispatcher, and the purge command.

Contract: ``docs/architecture/S02_DB_RELAY_DESIGN.md`` sections 3, 5 and 10. The only network
connections are to PostgreSQL. No model, no message, no external effect.
"""
