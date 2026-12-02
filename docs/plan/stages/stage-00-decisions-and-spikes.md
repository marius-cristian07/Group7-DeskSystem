# Stage 00: Decisions and spikes

**Who:** the team, not the coding agent. **No application code.**
**Goal:** remove the unknowns that would otherwise appear in stages 06 and 07.

## Tasks

1. **Decisions.** Go through D1 to D13 in `00-flaws.md`. Record "accepted" or the change.
   Send the four supervisor questions today; continue with the defaults while waiting.
2. **Repository.** Follow "Setup (once)" in `README.md`. Everyone pulls `rebuild/main` into a
   fresh clone (not the shared archive, which carries leftovers).
3. **Tools on every laptop:** Git, Docker Desktop (running), VS Code. One or two people also
   install the Raspberry Pi Pico VS Code extension (Pico SDK).
4. **Submodule check.** `git submodule update --init --recursive` succeeds and
   `wifi2ble-box-simulator/simulator/main.py` exists. Submodule commit is `7b8835f`.
5. **Hardware inventory.** The board has only a red LED (no yellow LED is needed, D13).
   Write down: board model (Pico W), red LED GPIO pin, buzzer pin and type, button pin and
   active level. Earlier code used red GP7, buzzer GP20, button GP10 active high. Confirm on
   the real board.
6. **Network spike.** Prove the Pico can reach a laptop, using the earlier Wi-Fi firmware
   without writing new code (commands for Git Bash):
   ```bash
   git worktree add ../g7-spike main
   # in ../g7-spike/pico-firmware: copy wifi_credentials.example.h to wifi_credentials.h,
   # fill in the network and the laptop's LAN IP, build for pico_w, flash.
   mkdir -p ../g7-health/api && echo ok > ../g7-health/api/health
   python -m http.server 8085 --bind 0.0.0.0 --directory ../g7-health
   ```
   Pass: requests from the Pico appear in the server log and the on-board green LED stays on.
   Allow the port in the laptop firewall. Try the network you will use for the demo; if it
   fails try a phone hotspot or your own router. Afterwards:
   `git worktree remove --force ../g7-spike`.
7. **If no network works by 4 December:** stop and re-plan stage 07 around a USB link
   (a bridge program on the laptop that calls the same `sync` endpoint). Do not let the agent
   improvise this.

## Files

Only edits to `docs/plan/` if a decision changes.

## Gate

- [ ] D1 to D13 recorded; supervisor questions sent.
- [ ] `rebuild/main` exists with `AGENTS.md` and `docs/plan/`.
- [ ] `docker run --rm hello-world` works on every laptop.
- [ ] Hardware inventory written into `stage-07-firmware.md` (pin table).
- [ ] Network spike passed, or the USB re-plan is decided.
