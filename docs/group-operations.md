# Group movements and scheduled desk control

An Admin can set a height for up to 50 desks. The same group movement service handles scheduled stand-ups and both legs of a cleaning run. It reserves the target desks, publishes a cancellable warning, and collects a fresh position and fault status for each desk after dispatch.

## Warning, cancellation and dispatch

1. The backend checks the requested height, the target desks and their current status. It saves the pending operation and makes the warning available to the Admin and the Users who claimed an affected desk.
2. The USB bridge sends the operation ID to the Pico. The board flashes red and pulses the buzzer. Its first acknowledgement starts the countdown. The board continues confirming the same operation until the deadline. The scheduler can run with all browser tabs closed.
3. Before dispatch, a button press on the board, an Admin dashboard cancellation or a cancellation from an affected User cancels the entire group. Closing a tab has no effect on a pending request.
4. The board must return a final clear for that operation. Missing hardware, lost contact or a missing final confirmation stops the pending movement. A desk reservation prevents a conflicting request through the application.
5. The backend commits the dispatch state and rechecks desk readiness. It records each desk's dispatch intent before its individual request. Up to eight requests run concurrently. Faulty or unavailable desks receive a per-desk result. Movement after dispatch depends on the desk controller. The cancellation window ends at dispatch.
6. Fresh readings determine whether each desk reached its target. A stopped desk within 2 mm of target and with a healthy state is confirmed. Unknown results and faults remain visible to the Admin for review.

The prototype has one USB Pico. The active User's claimed desk receives posture reminders. The same board signals pending group movements for the demonstration room. The faster group warning takes priority over a posture reminder. See [board setup and signals](../pico-firmware/README.md).

## States and results

| Operation state | Meaning |
| --- | --- |
| `pending_warning` | Waiting for the board to report that it started the warning. |
| `countdown` | The physical warning is active and the operation is cancellable. |
| `dispatching` | The backend committed dispatch and is checking and sending requests to desks. |
| `monitoring` | Fresh readings are being checked for movement and faults. |
| `completed` | All target desks were confirmed at their target height. |
| `partial_failure` or `failed` | At least one desk failed to reach a confirmed target. Inspect the individual results. |
| `cancelled` or `blocked` | The movement ended before any command was sent. The result gives the reason. |
| `interrupted` | Startup recovery or a storage failure left an incomplete operation for review. |

Per-desk outcomes include `pending`, `moving`, `reached`, `not_reached`, `unverified`, `desk_error`, `rejected`, `unknown`, `not_sent` and `cancelled`. The detail includes the accepted height when available, the latest observed position and speed, fault codes, and the saved dispatch intent. A desk can accept a command and subsequently report a collision.

## Scheduled movements and recovery

A cleaning schedule raises its selected desks and requests a fresh warning before returning them to sitting height. A cancelled raise suppresses the return. A cancelled return leaves the desks at their observed height and records a result for the Admin. A stand-up schedule authorizes one raise during its start/end window.

PostgreSQL retains group summaries, per-desk dispatch intents and results, schedule occurrences and fault incidents. The normal individual height workflow returns its immediate result to the caller. A single-desk request does not create a permanent command log entry.

The backend reconciles unfinished operations at startup. Pending desks with a recorded dispatch intent become `unknown`. Previously moving desks become `unverified`. A confirmed, persisted cleaning raise remains eligible for its scheduled return, which receives a new warning. Recovery never replays an uncertain movement. The Admin can inspect earlier operations and incidents in the review interface.

## HTTP routes

| Role | Route | Use |
| --- | --- | --- |
| Admin | `POST /api/group-operations` | Create a group request with `desk_ids` and `target_position_mm`. |
| Admin | `GET /api/group-operations` | List live operations and recent results. |
| Admin | `GET /api/group-operations/{id}` | Read a live or previously saved operation. |
| Admin | `POST /api/group-operations/{id}/cancel` | Cancel a pending operation. |
| Admin | `GET /api/group-operations/history` | Page through saved group results. |
| Admin | `GET /api/desk-incidents` | Inspect current and historical fault incidents. |
| User or Admin | `GET /api/my-warnings` | List warnings visible to the signed-in account. |
| User or Admin | `POST /api/my-warnings/{id}/cancel` | Cancel a warning visible to the signed-in account. |

## Timing and setup

| Setting | Default | Purpose |
| --- | --- | --- |
| `DESK_PICO_PORT` | Discover one Pico W USB CDC device | Set a specific port when several boards are attached or discovery needs an override. |
| `GROUP_WARNING_COUNTDOWN_SECONDS` | 10 | Length of the physical warning once acknowledged. |
| `GROUP_WARNING_ACK_TIMEOUT_SECONDS` | 15 | Time allowed for the board to start the warning. |
| `GROUP_WARNING_STALE_SECONDS` | 15 | Maximum age of the board's acknowledgement. |
| `GROUP_MONITOR_TIMEOUT_SECONDS` | 60 | Time allowed to confirm movement results. |
| `GROUP_MONITOR_POLL_SECONDS` | 1 | Interval between movement readings. |

Start the application with `python run.py` and sign in as Admin to request a group movement. To check a repeatable demonstration with fresh desks and fault simulation disabled, use `python run.py --stable-simulator`. Both modes require a responding physical Pico for group and scheduled movement. Automated tests exercise the USB protocol with a test peripheral.
