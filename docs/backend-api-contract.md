# Office backend API

Start the system with `python run.py`. The dashboard sends same-origin `/api` calls through its development proxy. The backend listens on port 8080 by default. Set `DESK_BACKEND_PORT` to change it. With the backend running, use the generated documentation for all routes, request and response schemas, and validation rules. [FastAPI documentation](http://127.0.0.1:8080/docs) · [First-time setup](../SETUP.md)

## Sessions and access

| Access | Endpoints and behavior |
| --- | --- |
| Public | `GET /api/health` checks the HTTP process. `GET /api/readiness` reports database, scheduler and Pico state. `POST /api/login` accepts a username and password and sets the HTTP-only `desk_session` cookie. |
| Signed-in accounts | `GET /api/me` returns the current role, desk claim and preferences. `POST /api/logout` ends the session. `GET /api/my-warnings` lists applicable warnings. `POST /api/my-warnings/{operation_id}/cancel` cancels a whole pending operation. Users see warnings involving their claimed desk. Admins see room-wide warnings. |
| User | `GET /api/available-desks`, `PUT /api/claim` and `DELETE /api/claim` manage the workstation assignment. A claim carries the desk ID, sitting height, standing height and reminder interval in minutes. `POST /api/reminder/acknowledge` and `POST /api/reminder/snooze` act on the current reminder. |
| Claimed User or Admin | `GET /api/desks/{desk_id}`, `GET /api/desks/{desk_id}/history` and `POST /api/desks/{desk_id}/height` provide current state, dated telemetry and individual manual movement. Users can access their claimed desk. Admins can access any desk. |
| Admin | `GET /api/desks` lists the live fleet including known offline desks. `GET /api/stored-desks` lists stored identities. `GET /api/office` provides posture and usage summaries, and `PUT /api/office/{desk_id}/position` saves a floor-plan position. Admins manage accounts, group operations, schedules, desk incidents and review records. |

An expired or missing session returns HTTP 401. Role or claim restrictions return 403. A busy desk, active warning or conflicting schedule can return 409. A new login restores saved preferences, and the User confirms an available desk for the new session.

## Movement, schedules and history

- An explicit request to `POST /api/desks/{desk_id}/height` takes `{"target_position_mm": 1000}`. Heights are whole millimetres from 680 through 1320. Inspect the returned `status` and `movement_outcome`. An accepted target can still be moving. An unknown result requires a fresh observation before issuing another command.
- An Admin creates a group with `POST /api/group-operations` and a list of desk IDs plus a target height. The service publishes a dashboard warning and waits for the physical Pico countdown and final clearance. A cancellation before dispatch cancels the group. Operation detail and history contain per-desk results. [Group movement behavior](group-operations.md)
- Admins create and edit daily schedules at `/api/cleaning-schedules`. Both kinds accept selected desks, `start_time`, `end_time` and `cleaning_height_mm` in the Europe/Copenhagen office timezone. A `cleaning` run raises at the start and uses a separately warned lower `return_height_mm` at the end. A `standup` run schedules one rise within its start/end window and omits the return height.
- `GET /api/cleaning-schedules/runs` returns recent summaries with `limit` and `offset`. Fetch `GET /api/cleaning-schedules/runs/{run_id}` for operation details. Failed or uncertain runs and desk incidents are available through the Admin review endpoints.
- Desk history accepts timezone-aware `start` and `end` filters plus `limit`. Each reading retains its observed position and ordered errors. Individual manual requests return their result directly. PostgreSQL retains scheduled occurrences, dispatch state, telemetry and incidents. [Database setup](../database/SETUP.md)

## Command line

With the backend running, `python DeskSystemPROJECT/DeskSystemPROJECT.py move DESK_ID HEIGHT_MM --username ADMIN_NAME` prompts privately for the application password and uses the same authenticated height endpoint. A caller with an existing claimed User session can supply `DESK_SESSION_TOKEN` to use that session. `DESK_BACKEND_URL` overrides the application address for this command. The local maintenance commands `show` and `sync` use the simulator settings. Run `python DeskSystemPROJECT/DeskSystemPROJECT.py --help` for their environment variables.
