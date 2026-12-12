-- S01-SEC-21 negative self-test fixture: never applied. Expected rule: tests/ci/test_ci_checks.py::EXPECTED_RULES
ALTER TABLE goals ENABLE ROW LEVEL SECURITY;
-- the reader role is given BYPASSRLS (comments are scanned too)
