def f(conn, t):
    conn.execute(f"SET LOCAL app.tenant_id = '{t}'")
