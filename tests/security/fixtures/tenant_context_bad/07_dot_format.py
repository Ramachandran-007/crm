def f(conn, t):
    conn.execute("SELECT set_config('app.tenant_id', '{}', true)".format(t))
