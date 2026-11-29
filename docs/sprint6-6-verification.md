# Verification

Use the project environment from the repository root. Install development dependencies, then run the deterministic checks.

```powershell
python -m pip install -r requirements-dev.txt
npm --prefix frontend ci
python -m pytest DeskSystemPROJECT/Tests
npm --prefix frontend test
npm --prefix frontend run build
```

For SQL checks, create a dedicated database ending in `_test` and set `TEST_DATABASE_URL` in the test terminal. Run pytest twice against the same target. Each test uses a private schema. The upgrade tests exercise a blank installation and each of the five legacy migration prefixes. The HTTP review regression checks the committed row and response together. [Database setup](../database/SETUP.md)

The optional movement integration starts its own in-memory simulator on a temporary local HTTP port. The launcher integration uses a temporary simulator copy and needs loopback ports 8000, 8080 and 5173 free.

```powershell
$env:DESK_RUN_MOVEMENT_TESTS = '1'
$env:DESK_RUN_LIVE_TESTS = '1'
python -m pytest DeskSystemPROJECT/Tests/test_movement_integration.py DeskSystemPROJECT/Tests/test_live_integration.py
Remove-Item Env:DESK_RUN_MOVEMENT_TESTS, Env:DESK_RUN_LIVE_TESTS
```

Frontend tests mount the desk dialog and warning panel, exercise fault refresh during submission, visibility and stale feeds, and check chart gaps. The host C++ transcript test exercises the firmware protocol without GPIO. [Hardware verification](../pico-firmware/README.md)

## Physical Pico checklist (manual; do not mark passed from mocks)

- [ ] Board connected before warning: expected active/countdown response received.
- [ ] USB removed before warning: warning device shown unavailable; dispatch is blocked.
- [ ] USB removed during countdown: missing final confirmation blocks dispatch.
- [ ] Pico reset during countdown: operation remains cancelled/uncertain; no stale release after reconnect.
- [ ] Button short press cancels; held press behaviour is recorded.
- [ ] Button press at countdown boundary is tested repeatedly.
- [ ] LED, buzzer and button wiring matches firmware constants.
- [ ] Wi-Fi health check works at the configured host/port; warning transport remains USB.
- [ ] Demonstration confirms button cancellation is not represented as a physical emergency stop after dispatch.

For every item, record tester, date/time, expected result, observed result, and evidence (test output, screenshot, or short video). Never mark a physical test passed based only on a mocked serial response.


[Historical course run record](archive/sprint6-6-run-record.md) · [Refactoring results](refactoring-progress.md)
