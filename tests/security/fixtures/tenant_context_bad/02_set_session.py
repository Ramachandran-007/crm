def f(conn, t):
    conn.execute("SET SESSION app.tenant_id = %s", (t,))
