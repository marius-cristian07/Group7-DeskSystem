# Stage 04: Live dashboard

**Goal:** a signed-in person sees a 2D floor plan that follows the desks within a few seconds.
Requirements: show all desks in a web interface, show errors to the manager.
**Requires:** stage 03 gate.

## Context

The dashboard uses only the API of stages 01 to 03. Measurable target: a simulator change is
visible within 5 seconds (1 s backend poll + 2 s frontend poll + margin).

## Files

```text
frontend/package.json package-lock.json vite.config.js   (test environment jsdom)
frontend/src/main.jsx App.jsx styles.css
frontend/src/api/client.js auth.js desks.js
frontend/src/hooks/usePolling.js
frontend/src/context/AuthContext.jsx
frontend/src/pages/LoginPage.jsx DashboardPage.jsx
frontend/src/components/FloorPlan.jsx DeskTile.jsx DeskDetails.jsx SummaryBar.jsx ErrorList.jsx HistoryTable.jsx
frontend/src/utils/deskState.js deskState.test.js
frontend/src/api/client.test.js
frontend/src/components/DeskTile.test.jsx
```

## Build

- `client.js`: `request(method, path, body)` with `fetch("/api" + path, {credentials:
  "same-origin"})`, JSON, 5 s timeout, throws `{status, code, message}`. A 401 sends the
  person to `/login`.
- `usePolling(loader, 2000)`: no overlapping requests, stops when unmounted, keeps the last
  data and exposes `error` and `updatedAt`.
- Routes: `/login`, `/dashboard` (default). Later stages add routes; do not add empty pages.
- `deskState.js`: one function from a desk to `{key, label}` with this priority: fault,
  offline, unknown or stale, moving, standing, sitting.
- `FloorPlan`: CSS grid placed by `pos_x`/`pos_y`; desks without a position in a row below.
- `DeskTile`: name, height in cm with one decimal, state label. State must be readable
  without colour (text and symbol).
- `DeskDetails`: selected desk values, last seen, faults; `HistoryTable` for managers
  (or own desk later), 24 h, newest 50.
- `SummaryBar`: counts per state and the time of the last successful update. If polling
  fails, show a visible "connection lost, data may be old" message.
- `ErrorList` (manager): open errors with acknowledge button.
- Plain CSS in `styles.css`. Usable at 1280 px and 390 px width.

## Tests

`deskState.test.js` (every priority), `client.test.js` (error mapping, 401),
`DeskTile.test.jsx` (fault shows text label, offline keeps last height marked as old).

## Out of scope

Claim, move, schedule or report controls. Charts. Dark mode.

## Gate

- [ ] `docker compose exec frontend npm test` and `npm run build` pass.
- [ ] Log in as manager: 6 desks on the grid at their positions.
- [ ] PUT a height on the simulator with curl: the tile shows moving, then the new height,
      first change within 5 s.
- [ ] Stop the simulator: desks show unknown, not offline. Stop the backend: banner appears.
      Start both: recovery without reload.
- [ ] Recreate the simulator with `SIM_COLLISION_CHANCE=100 docker compose up -d simulator`,
      PUT a new height: fault on the tile and in the error list. Recreate with 0
      (`docker compose up -d simulator`; recreation also resets the desks).
- [ ] Log in as a user: no error list or history for desks that are not theirs.
- [ ] Browser developer tools show requests only to port 5173 `/api`.
