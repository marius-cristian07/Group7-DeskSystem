# Desk dashboard

Start the system with `python run.py` from the repository root. Open the dashboard URL printed by the launcher and sign in with a local account.

Users claim an available desk, save sitting and standing heights, set a reminder interval and control their desk. Admins monitor the office, place desks on the floor plan, schedule cleaning or stand-up, inspect faults and usage, and create accounts. The connected Pico provides warnings and cancellation for automatic movements.

Run `npm test` and `npm run build` in this directory to check the client. For a separate local frontend, run `npm run dev`. Vite proxies same-origin `/api` calls to `VITE_API_BASE_URL` (default `http://127.0.0.1:8080`). A deployment serving the built files must also serve or proxy `/api` on the same origin.
