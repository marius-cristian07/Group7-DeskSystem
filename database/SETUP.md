# Local PostgreSQL setup

Each teammate creates their own local database. The Python application uses:

- Database: `group7_desksystem`
- Host: `127.0.0.1`
- Port: `5432`
- Configuration variable: `DATABASE_URL`
- URL: `postgresql://USERNAME:PASSWORD@127.0.0.1:5432/group7_desksystem`

Use your own PostgreSQL username and password, not the pgAdmin master password. If they contain URL punctuation such as `@`, `:`, `/`, or `%`, [percent-encode](https://www.postgresql.org/docs/current/libpq-connect.html#LIBPQ-CONNSTRING-URIS) those characters in the URL. Never commit a real password. The root `.gitignore` ignores `.env` files; [`.env.example`](../.env.example) contains placeholders only.

## 1. Create and check the database

1. Install PostgreSQL and pgAdmin if needed, then start your local PostgreSQL server. In pgAdmin, connect to that server with your own PostgreSQL account. Check that it listens on `127.0.0.1:5432`, or use the actual local port consistently if your installation differs.
2. In Object Explorer, right-click **Databases → Create → Database...**. Name it `group7_desksystem`, leave the other settings at their defaults, and save. If it already exists, use that database instead of creating another.
3. Right-click **group7_desksystem → Query Tool**. Check the database name in the Query Tool tab or connection selector before executing any SQL.
4. Run:

   ```sql
   SELECT current_database(), current_user;
   ```

   Expect `group7_desksystem` and the PostgreSQL user you connected as. An empty **Schemas → public → Tables** folder is normal before the schema is applied.

pgAdmin documents [database creation](https://www.pgadmin.org/docs/pgadmin4/latest/managing_cluster_objects.html) and [Query Tool execution](https://www.pgadmin.org/docs/pgadmin4/latest/query_tool.html).

## 2. Configure the connection

Set `DATABASE_URL` for the process that will save desk data. The example below is for PowerShell; replace both placeholders with your own credentials. This value lasts for the current terminal session:

```powershell
$env:DATABASE_URL = 'postgresql://USERNAME:PASSWORD@127.0.0.1:5432/group7_desksystem'
```

For bash/zsh:

```bash
export DATABASE_URL='postgresql://USERNAME:PASSWORD@127.0.0.1:5432/group7_desksystem'
```

The backend uses `DATABASE_URL` for automatic history collection, and the CLI uses it for `sync`. CLI `move` sends its request to the loopback backend, which uses its own database configuration. `show` only needs the simulator API key. The application does not load `.env` files automatically. Avoid pasting a real URL into screenshots, issues, or chat.

## 3. Apply the schema

From the repository root, activate the Python environment and run the migration command for both new and existing installations.

```powershell
python -m database.migrate
```

The runner recognizes legacy migrations 001–005, applies later files in numeric order and records checksums. A failure rolls back the upgrade. In pgAdmin, verify the recorded versions with `SELECT version FROM desk_schema_versions ORDER BY version;`.

## Disposable test database

Create a separate database with a name ending in `_test`. Set `TEST_DATABASE_URL` to that database in the test terminal. Each PostgreSQL test creates and removes its own schema.

## 4. Run the current simulator and application

Complete [project setup](../SETUP.md) once. To collect history automatically, set `DATABASE_URL` in the same terminal before starting the simulator, backend, and React from the repository root:

```powershell
$env:DATABASE_URL = 'postgresql://USERNAME:PASSWORD@127.0.0.1:5432/group7_desksystem'
python run.py
```

PostgreSQL remains your existing local service. The backend saves one reading per available desk at startup and repeats every 60 seconds. Set `DESK_HISTORY_INTERVAL_SECONDS` to change the interval. The launcher passes `DATABASE_URL` only to the backend. Without it, the dashboard still works but history collection is off.

Open a second terminal at the repository root for optional CLI database exercises and set its credentials:

```powershell
$env:DESK_API_KEY = (Get-Content wifi2ble-box-simulator/config/api_keys.json -Raw | ConvertFrom-Json)[0]
$env:DATABASE_URL = 'postgresql://USERNAME:PASSWORD@127.0.0.1:5432/group7_desksystem'
```

Replace `USERNAME` and `PASSWORD` with your local PostgreSQL credentials. Run the commands you want to try:

```powershell
.\.venv\Scripts\python.exe DeskSystemPROJECT/DeskSystemPROJECT.py show
.\.venv\Scripts\python.exe DeskSystemPROJECT/DeskSystemPROJECT.py sync
.\.venv\Scripts\python.exe DeskSystemPROJECT/DeskSystemPROJECT.py move DESK_ID 1000
```

On macOS/Linux, use `.venv/bin/python`. For simulator-only startup, see the manual commands in [SETUP.md](../SETUP.md).

`show` prints current simulator data without saving it. `sync` saves a new reading for every available desk. For `move`, replace `DESK_ID` with an ID printed by `show` or `sync`; it requests a height from the simulator, saves the command result, and saves a follow-up reading if accepted. See the [Sprint 2 workflow guide](../docs/sprint2-workflow.md) for more detail.

To verify the saved data in pgAdmin's `group7_desksystem` Query Tool, run these queries one at a time:

```sql
SELECT reading_id, desk_id, position_mm, status, recorded_at
FROM desk_readings ORDER BY reading_id DESC LIMIT 10;

SELECT command_id, desk_id, target_position_mm, status, requested_at
FROM desk_commands ORDER BY command_id DESC LIMIT 10;
```

## Troubleshooting

- **Server missing or connection refused:** start PostgreSQL and check its host and port in pgAdmin's server connection properties.
- **Authentication failed:** use the PostgreSQL role and password for your own server; the pgAdmin master password and simulator API key are different credentials.
- **Wrong database in Query Tool:** close that Query Tool tab and open one by right-clicking `group7_desksystem` itself. Check `SELECT current_database(), current_user;` again.
- **No tables:** run `python -m database.migrate` with the correct database URL, then refresh **Tables**. If the script reported an error, inspect the database before rerunning it.
- **`show` prints desks but tables stay empty:** `show` is read-only; run `sync` to save readings. Set `DATABASE_URL` in the same terminal as the application.
