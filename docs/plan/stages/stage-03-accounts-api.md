# Stage 03: Accounts, roles, read API

**Goal:** two roles can sign in and read desks, history and errors through the SmartOffice API.
Requirements: two login roles, saved sitting and standing height, show errors to the manager.
**Requires:** stage 02 gate.

## Context

API and objects: `02-contracts.md` section 3 (rows marked 03). Authorization is decided in
`Domain/`, not only hidden in the interface. No JWT, no password library: use
`hashlib.scrypt` and random opaque session tokens.

## Files

```text
Domain/models.py errors.py ports.py auth_service.py desk_service.py
Data/tables.py unit_of_work.py repositories/user_repository.py repositories/desk_repository.py
Data/migrations/versions/0003_users.py
UI/errors.py deps.py cli.py
UI/routes/auth.py users.py desks.py errors.py
UI/schemas/__init__.py common.py auth.py desks.py
main.py config.py
Tests/fakes.py test_auth.py test_desk_api.py test_user_repository.py
.env.example README.md
```
(paths relative to `DeskSystemPROJECT/` except the last two)

## Build

- `auth_service.py`: `create_user`, `login(email, password) -> (token, user)`,
  `user_for_token`, `logout`, `update_preferences`.
  - Password 8 to 128 characters. Store `scrypt$<salt hex>$<hash hex>` (n=16384, r=8, p=1,
    16-byte salt). Compare with `hmac.compare_digest`. Do the same work for unknown emails.
  - Token `secrets.token_urlsafe(32)`; store only its SHA-256. Expiry `SESSION_HOURS`.
  - Email is stored lower case.
- `desk_service.py`: `list_desks(viewer)`, `get_desk(viewer, id)`, `update_layout` (manager),
  `history(viewer, id, hours, limit)`, `list_errors(viewer, open_only)`,
  `acknowledge_error` (manager). It builds the `Desk` view of the contract, including
  `stale`, `faults`, `claim` (always free until stage 05) and `active_batch_id` (null).
  "Open" error means `cleared_at` is null or `acknowledged_at` is null.
- `UI/deps.py`: `current_user`, `require_manager`; services are taken from `app.state`.
- `UI/errors.py`: one exception handler per domain error class; validation errors also use
  the contract error shape with code `invalid_request`.
- `UI/cli.py`: `run(argv, auth_service)` implements
  `create-user --role manager|user --name N --email E`, reading the password twice with
  `getpass`. `main.py` calls it when run as
  `python -m DeskSystemPROJECT.main create-user ...` (no background threads in that mode).

## Tests

- `test_auth.py`: hash differs per user; wrong password and unknown email give the same
  error; expired session rejected; logout invalidates; preference limits (stand - sit >= 100,
  limit 1..240).
- `test_desk_api.py` (FastAPI `TestClient`, in-memory unit of work): no cookie -> 401; user
  on `/users` -> 403; user history of an unclaimed desk -> 403; manager allowed; error shape;
  desk JSON matches the contract field for field; cookie flags.
- `test_user_repository.py` (database): duplicate email with different case rejected.

## Reference (read only)

`git show refactor-trying:DeskSystemPROJECT/accounts.py` for scrypt and hashed sessions. Do
not copy its SQL, role names or 18:00 expiry.

## Out of scope

Claims, movement, registration page, password reset.

## Gate

- [ ] All tests pass, 0 skipped.
- [ ] Create one manager and one user:
      `docker compose exec backend python -m DeskSystemPROJECT.main create-user ...`
- [ ] In http://localhost:8000/docs: log in as manager, `GET /api/desks` returns 6 desks with
      the contract fields; set `pos_x`/`pos_y` for all six.
- [ ] As user: `GET /api/users` -> 403.
- [ ] `select password_hash from users` shows no readable password.
- [ ] Restart the backend: the session still works.
