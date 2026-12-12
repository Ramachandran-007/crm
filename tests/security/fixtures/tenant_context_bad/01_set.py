def f(conn, t):
    conn.execute("SET app.tenant_id = %s", (t,))
