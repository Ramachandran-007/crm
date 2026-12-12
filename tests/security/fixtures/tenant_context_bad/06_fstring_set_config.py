def f(conn, t):
    conn.execute(f"SELECT set_config('app.tenant_id', '{t}', true)")
