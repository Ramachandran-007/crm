from sqlalchemy import text

SET_SQL = text("SELECT set_config('app.tenant_id', :tenant_id, true)")
READ_SQL = text("SELECT current_setting('app.tenant_id', true)")
PG = "SELECT set_config('app.tenant_id', %s, true)"
