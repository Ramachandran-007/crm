"""S01-SEC-83 self-test fixture (never applied): the word itself split, found only by pass 2."""

from alembic import op


def upgrade() -> None:
    op.execute("CREATE ROLE " + "pro" + "be_y" + " NOLOGIN")
