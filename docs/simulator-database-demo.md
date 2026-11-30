# Simulator and database demo

Complete [database setup](../database/SETUP.md), then use the [stable dashboard demo](../frontend/README.md).
Run `show` in a second terminal to see both simulator desks. Run `sync`, then open a desk's history and confirm a new reading. Issue a group request through the dashboard, keep its warning and cancel button visible, and inspect each desk's final reading and command history. [CLI reference](sprint2-workflow.md)

The stable launcher isolates simulator files. Its readings and commands still go to the configured database.

For the normal seven-desk demo, use `python run.py` without `--stable-simulator`; this loads the existing saved simulator desks.

If a desk stays in `Collision`, open its card and choose **Recover collision** in its details. This explicitly requests a 10 mm move to clear the supplied simulator's latched collision. Wait for a fresh `Normal` reading before selecting it for a group. Recovery is unavailable for moving/reserved desks or desks with additional faults. The backend checks the latest state again before sending. Errors and recovery movements remain in history; no saved desk files are reset. The simulator can generate another collision during later movements.
