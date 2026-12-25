# S01-SEC-21 negative self-test fixture: never applied. Expected rule: tests/ci/test_ci_checks.py::EXPECTED_RULES
def upgrade():
    op.execute("ALTER TABLE goals NO FORCE ROW LEVEL SECURITY")
