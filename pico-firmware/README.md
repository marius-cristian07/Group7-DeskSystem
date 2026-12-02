# One Pico W over USB

Connect the carrier board's red LED on GP7, active buzzer on GP20, and active-high button on GP10. The Pico W uses USB for all alerts. Build the `pico-firmware` folder for the `pico_w` board with the Pico SDK or the VS Code Raspberry Pi Pico extension. Hold BOOTSEL while connecting the board and copy `build/pico-firmware.uf2` to the RPI-RP2 drive. Let the board restart and close any application using its serial port.

The launcher detects a single Pico W USB serial device and reconnects when it appears. Start the application with `python run.py` from the repository root. To select a port explicitly in PowerShell, use the following commands.

```powershell
.\.venv\Scripts\python.exe -m serial.tools.list_ports -v
$env:DESK_PICO_PORT = "COM6"  # Replace with the board's port.
python run.py
```

| Event | Board signal | Button |
| --- | --- | --- |
| The active user is due a sitting reminder | Red LED alternates every 750 ms, with a single short chirp | Short press acknowledges. Holding for one second snoozes for ten minutes. |
| An admin group or cleaning movement is pending | Red LED and buzzer pulse together every 250 ms | Any press cancels the entire pending movement. |

A movement warning takes priority over a sitting reminder. During the prototype the one board represents the active user's desk for reminders and the demonstration room for admin movement warnings. Position it within hearing and sight of the people in that room. The dashboard shows whether a board replies. A missing, disconnected or silent Pico cannot release an automatic movement.

## Physical acceptance checks

1. Confirm connection in the dashboard and verify that the LED, sound and button match the table.
2. Trigger a user reminder on the claimed desk. Check acknowledgement and snooze in separate sitting intervals. Switch to the admin account and verify that reminders cease.
3. While a reminder is active, start a group movement and press the button during the fast warning. Verify every target desk stays at its original height. Repeat and allow the warning to finish before checking movement.
4. Disconnect USB before a warning and again during a countdown. Confirm the group stays still. Reconnect and verify that a fresh request works.
5. Exercise both cleaning legs independently, including cancellation before the return. The button vetoes a pending command and cannot physically stop a desk after dispatch.
