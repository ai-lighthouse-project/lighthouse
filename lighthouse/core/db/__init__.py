"""The database service (DESIGN.md, step 38): the one process that opens the home's databases, and its clients.

    server.py    the service, served by the log service's process on run/db.sock (db.json its interface)
    client.py    its Python client: connections that read and write as sqlite3's do
    sql.py       what both read of a statement and its values

The platform's client: lighthouse/platform/src/connections/services/db_client.ts.
"""
