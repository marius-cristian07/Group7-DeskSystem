# Group 7 Desk System

Run the desk simulator, FastAPI backend and React dashboard from the repository root after completing [local setup](SETUP.md).

```powershell
python run.py
```

Open **http://127.0.0.1:5173**. Ctrl+C stops the three services. For two deterministic desks with isolated simulator state, use `python run.py --stable-simulator`.

- [Database installation and upgrades](database/SETUP.md)
- [Dashboard, warning controls and stable demo](frontend/README.md)
- [CLI commands and exit codes](docs/sprint2-workflow.md)
- [Group operations](docs/group-operations.md), [cleaning schedules](docs/s5-2-cleaning.md) and [review decisions](docs/s6-3-review-workflow.md)
- [Pico wiring and physical verification](pico-firmware/README.md)
- [HTTP API](docs/backend-api-contract.md), [stored data](docs/database-schema.md) and [simulator record format](docs/desk-data-contract.md)
- [Automated checks and hardware checklist](docs/sprint6-6-verification.md)
- [Refactoring status by finding ID](docs/refactoring-progress.md)
