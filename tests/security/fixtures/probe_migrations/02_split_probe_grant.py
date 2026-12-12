"""S01-SEC-83 self-test fixture (never applied): the probe name split across string literals."""

from alembic import op


def upgrade() -> None:
    op.execute("GRANT revenueos_app TO " '"PROBE_" "x"')
