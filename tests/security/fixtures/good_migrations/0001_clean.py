"""S01-SEC-21 positive control (never applied): realistic, compliant migration text.
Must produce ZERO findings, so the scan is not "always fail"."""

TENANT_EXPR = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade(op):
    op.execute("CREATE TABLE goals (id uuid PRIMARY KEY, tenant_id uuid NOT NULL)")
    op.execute("ALTER TABLE goals ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE goals FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY goals_tenant_isolation ON goals USING (tenant_id = {TENANT_EXPR}) WITH CHECK (tenant_id = {TENANT_EXPR})")
    op.execute("REVOKE SELECT, INSERT, UPDATE ON goals FROM revenueos_app")
    op.execute("GRANT SELECT, INSERT ON goals TO revenueos_app")
    op.execute("INSERT INTO public.goals (id, tenant_id) SELECT gen_random_uuid(), gen_random_uuid() WHERE false")
    # all tenants are isolated; the role can read public schema tables it was granted
