# Office database

The local application uses PostgreSQL for accounts, desk claims, heights, posture intervals, incidents and scheduled operations. Start PostgreSQL and use a database role that owns the database or can create and alter its tables.

## Create and connect

Create a database named `group7_desksystem` in pgAdmin or with `createdb`. An existing Group 7 database can be upgraded in place. Back it up before upgrading. In a terminal at the repository root, set the connection URL using your PostgreSQL username and password. Percent-encode reserved characters in credentials.

```powershell
$env:DATABASE_URL = 'postgresql://USERNAME:PASSWORD@127.0.0.1:5432/group7_desksystem'
```

## Apply migrations and create the first Admin

After installing the project dependencies, bootstrap the first application account.

```powershell
python run.py --create-admin USERNAME
```

Use the desired application username and enter its password at the prompts. Bootstrap and normal backend startup apply pending numbered SQL migrations in order and record them in `schema_versions`. A migration transaction rolls back on failure. If startup reports a partial legacy schema, inspect the reported missing tables and your backup before repairing that database.

Start the web application with `python run.py` in the same terminal. Use **Accounts** in the Admin dashboard for further logins. The database preserves height readings, usage counters and the operation state needed to recover an interrupted schedule. New individual height commands do not produce a command ledger entry.

## Verify the connection

In pgAdmin's Query Tool for the chosen database, run the following queries.

```sql
SELECT current_database(), current_user;
SELECT version, applied_at FROM schema_versions ORDER BY version;
SELECT desk_id, position_mm, status, recorded_at
FROM desk_readings ORDER BY recorded_at DESC LIMIT 10;
```

Readings appear after the backend observes desks. A connection failure at startup usually means that PostgreSQL is stopped, the role lacks access to the database, or the terminal running the launcher has the wrong `DATABASE_URL`. [Full setup and live smoke test](../SETUP.md)
