-- S01-SEC-21 negative self-test fixture: never applied. Expected rule: tests/ci/test_ci_checks.py::EXPECTED_RULES
CREATE FUNCTION f() RETURNS int LANGUAGE sql SECURITY DEFINER AS 'select 1';
