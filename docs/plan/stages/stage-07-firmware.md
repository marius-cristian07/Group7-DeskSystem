# Stage 07: Pico W firmware

**Goal:** the real board replaces the mock: fast red flashing and buzzer before movement,
button cancels, slow red flashing for reminders, reconnects after Wi-Fi loss.
**Requires:** stage 06 gate and the stage 00 network spike.

## Context

Protocol: `02-contracts.md` section 4. Behaviour is already defined by `tools/mock_pico.py`.
The Pico never talks to the simulator and holds no business rules: it shows the current
instruction and reports the button.

## Hardware (fill in during stage 00)

| Part | GPIO | Notes |
| --- | --- | --- |
| Red LED | 7 (from earlier code, confirm) | the only LED for signals; there is no yellow LED |
| Active buzzer | 20 (confirm) | |
| Button | 10 (confirm) | active high with pull-down in earlier code |
| On-board LED | CYW43 | connection indicator only |

The agent needs this table filled in. If a row is empty, it must stop and ask.

## Files

```text
pico-firmware/CMakeLists.txt  pico_sdk_import.cmake  lwipopts.h  config.example.h  .gitignore  README.md
pico-firmware/src/main.cpp
pico-firmware/src/wifi.hpp wifi.cpp
pico-firmware/src/api_client.hpp api_client.cpp
pico-firmware/src/protocol.hpp protocol.cpp
pico-firmware/src/indicators.hpp indicators.cpp
pico-firmware/src/button.hpp button.cpp
pico-firmware/tests/test_protocol.cpp
```

## Build

- C++17, Pico SDK, `PICO_BOARD pico_w`,
  `pico_cyw43_arch_lwip_threadsafe_background`. Copy `pico_sdk_import.cmake` from the SDK.
- `config.example.h`: `WIFI_SSID`, `WIFI_PASSWORD`, `BACKEND_IP`, `BACKEND_PORT 8000`,
  `DEVICE_ID "pico-1"`, `DEVICE_TOKEN`, pin numbers, button active level. The real
  `config.h` is ignored by git (`pico-firmware/.gitignore` lists `config.h` and `build/`).
- `protocol.*`: **pure C++, no SDK headers.** Builds the request body, parses the response
  (`type`, `event_id`, `seconds_remaining`, `next_poll_ms`; tolerate spaces; reject anything
  malformed or longer than the buffer), and holds the state machine: given the instruction,
  button events and link age, returns outputs, `showing` and `report`.
- `api_client.*`: minimal HTTP/1.1 POST over the lwIP raw TCP API, `Connection: close`,
  fixed buffers, 2 s timeout, non-blocking. Only status 200 counts. Wrap lwIP calls in
  `cyw43_arch_lwip_begin/end`.
- `indicators.*`: the two red LED patterns of section 4 (fast warning, slow reminder),
  driven by time so they continue while a request is in flight. Restart the pattern when the
  event changes. Do not add another signal LED or a yellow pin to the code or config.
  Connection indicator: the Pico W's built-in LED, solid when the last sync succeeded,
  blinking otherwise.
- `button.*`: interrupt latches a press, 30 ms debounce, reports short press or hold of 1 s.
- `main.cpp`: one non-blocking loop; Wi-Fi reconnect every 5 s while down; random `boot_id`
  at start; hardware watchdog of 8 s.

Safety behaviour:

1. All outputs off at boot and after reset.
2. A button held when a warning starts counts as cancel.
3. A press is latched and reported as `cancel` until the event disappears.
4. `clear` is sent only for an event the board has been showing, with no latched or held
   button and the link alive.
5. No good answer for 5 s during a warning: outputs off, connection pattern, and never
   `clear` for that event, even after reconnecting.
6. A press belongs to the event shown when it began. Drop an unsent press when the event
   changes; a button still held counts for nothing until released, except under rule 2.

## Tests

`test_protocol.cpp` (plain `assert`, no framework), built on the host:
`g++ -std=c++17 -Wall -Wextra pico-firmware/src/protocol.cpp pico-firmware/tests/test_protocol.cpp -o /tmp/t && /tmp/t`.
Cover each instruction type, malformed input, every safety rule, short versus long press,
and a press that spans a change from warning to reminder.

## Reference (read only)

`git show main:pico-firmware/CMakeLists.txt`, `...:lwipopts.h`, `...:pico-firmware.cpp`
(Wi-Fi start-up) and `git show refactor-trying:pico-firmware/pico-firmware.cpp` (button
latching and pulse timing). Both differ from this protocol: do not reuse their messaging.

## Gate

- [ ] Host test passes. Firmware builds without warnings in our code; `.uf2` produced.
- [ ] `git status` does not show `config.h`.
- [ ] **Human, on the board** (record date and result in the PR; the agent must report these as
      NOT VERIFIED):
  - [ ] On-board LED solid when the backend is reachable; blinks when backend stops; recovers.
  - [ ] Group move: fast red flashing and pulsing buzzer for 15 s, desks still, then movement.
  - [ ] Button during countdown: no desk moves. Repeat with a press during an "off" phase.
  - [ ] Button held before the warning starts: cancelled.
  - [ ] Unplug the board during countdown: blocked.
  - [ ] Turn Wi-Fi off during countdown: blocked; no movement after Wi-Fi returns.
  - [ ] `GET /api/pico` shows it offline within 10 s of unplugging.
- [ ] Mock Pico stopped for all of the above.
