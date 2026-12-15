# Dev console manual

## AGV and robot Stop

Select **AGV and robot Stop (software)** or press Escape.
On Calibration, Teaching, and Pick/place, Escape sends one AGV and robot Stop
through the priority IPC link. It also cancels the review of earlier AGV
controls. Escape works during an active job and before the first status reply.
Select the Stop button for an active job to send Stop for that job.

You can request Stop before browser enrollment and after enrollment expires.
If the Stop reply gives no confirmation, use the physical e-stops if necessary.
Check the AGV and the robot before further work.

The console saves unconfirmed Stop receipts. It checks the original
request again after a restart. A later Stop can have a different ID.
If **Stop unconfirmed** stays on the page, check the original request
and the IPC status. If the console reports a file error, call a technician.
Do not change the saved receipts. Position loss can keep the warning active
after staff confirm Stop.

The AGV page shows the cause when the link is lost. The recovery notice
shows the recovery time for 30 seconds.

During supervised Dev testing, **Clear Stop** is available to an enrolled
browser after fresh AGV feedback confirms the current Stop. Use it while
the AGV is idle, disarmed, and stopped at zero speed. The IPC checks the
current Stop and clears its latch without sending an AGV command. The console
requires a compatible IPC operator snapshot. The IPC setting
`ANODIZING_DEV_ACK_RESET=1` enables this action and **Reset AGV link**.
If the console tells you to switch the AGV off and on, follow the site
procedure. The console shows that instruction while fresh feedback reports
the AGV Stop flag unless the IPC reports position loss.

The Dev console shows **Position lost** while the IPC reports the latch.
The banner includes the station if the Stop receipt gives one. Follow the
homing steps on the IPC status screen.

## Dev bypass

Read the status below the Stop button on the AGV page.
The Dev console and the IPC kiosk show read-only bypass status.
Only the IPC dev key can change the bypass.
Keep this key outside the console and the browser.

- **Dev bypass OFF** means that the IPC applies the configured travel pose checks.
  The IPC starts with the bypass OFF.
- **Dev bypass ON. The IPC skips travel pose checks. Homing also skips the UR10e program check.**
- **Dev bypass unknown** means that the console has no current IPC status.
  Check the IPC link. Do not assume that the bypass is OFF.

The console shows **Dev bypass unknown** until it receives a valid IPC sample.
It also shows this message if the link fails or the sample reaches three seconds of age.
The age includes time in the console cache and the browser.
After a failed status poll, a delayed reply from the port list keeps this message in place.
After the link returns, the status can change before the link alarm clears.
The bypass status alone does not show whether the AGV link is ready.

If the console restarts without a gateway, the first status reply clears the previous owner.
The open AGV page shows **Dev bypass unknown**. You do not need to reload the page.

Keep the arm folded. Complete each staff confirmation.
Stop, priority Stop, the physical e-stop and laser checks remain in effect.
The bypass gives no permission to move the AGV.

Before production, ask the developer to select OFF with the IPC dev key.
Ask the IPC administrator to revoke the `dev-bypass` grant.
Check for **Dev bypass OFF** in current IPC status.
See the IPC executor manual for the complete procedure.

## AGV status and battery history

The AGV controls give a recovery instruction when fresh feedback shows that
the AGV needs to find the station 1 marker. A fresh report of an AGV Stop or
Pause takes priority. Stale feedback hides the recovery instruction.

**Heartbeat** shows the age of the last lease renewal that the IPC accepted.
**Lease** shows the remaining IPC lease time. Both show a dash when the IPC
does not answer. **Data age** continues to show the age of the last AGV
report when available.

The battery charts cover 24 hours and ten days. The dashed line marks the
configured battery floor. A green line below each chart marks estimated
charging based on increases in battery percentage.

## UR10e status

On the AGV page, select **Machine details & log** to see **UR10e status**.
The panel shows the dashboard connection, robot mode, and program state.
If the IPC reports a power block, the panel shows its message.
If the IPC cannot provide the status, the fields show **Unknown**.
Follow the power steps on the IPC status screen.

The panel reads the status only while this tab is open. It uses the
read-only `GET /api/ur-power` route. The route reads from the keyed IPC
`GET /v1/ur-power` route and returns HTTP 503 if the status is unavailable.

## Setup

1. Copy [the example profile](site-profile.example.json) to `site-profile.json`
   in the data directory.
2. Set the IPC address and the station and tank map for the installation.
3. Set the existing executor API port and the priority Stop port.
4. Keep the gateway key, operator key, and robot key in private files.
   Keep these files outside the data directory.
5. Use the pinned IPC certificate and the existing Dev console hostname.
6. Select **Enroll this browser** before you send a control request.

Use `ANODIZING_EXECUTOR_PORT`, `ANODIZING_EXECUTOR_TOKEN_FILE`,
`ANODIZING_EXECUTOR_CERT_FILE`, and `ANODIZING_OPERATOR_KEY_FILE` with the
existing launch procedure. Use `ANODIZING_ROBOT_KEY_FILE` for managed robot
jobs. The gateway must accept that key for the `dev-console-robot` owner.

The AGV page shows the current owner and Arm state. To use managed robot
jobs, select **Select robot control**. Use the Arm confirmation for the
reviewed station. The IPC checks the owner, lease, station and Stop
generation for each job.
Use the same reviewed `manual_pick_place` reference in the console and IPC
site profiles for managed PICK and PLACE. Select its inputs on the page.

Use the `calibration` and `teacher` sections of the site profile to set
installation defaults. Keep Teaching project, calibration, and board manifest
paths inside the data directory.

Use `calibration.robot_ip` and `teacher.robot_ip` for the robot address.
Pick/place reads the address from the saved Teaching project. For a
Hikrobot camera, use `hikrobot` for `camera_provider`. Select **Load IPC
calibration profile** in Calibration. Check the camera serial number,
measured intrinsics, board and robot address before use.

On the Teaching page, open **Teaching inputs**. Use **Tank for this capture** to keep or clear
the saved tank. To record a tank, select it from the list or enter its number.
Select **Capture marker** to apply the tank selection with the new capture.
When the console accepts the request, the selector returns to **Keep the saved tank**.

Keep Teaching visible during a joint motion. If the console receives no
Teaching heartbeat for two seconds, it requests Stop.

Open the full collision editor from Calibration. The editor uses the
enrollment in the current browser tab.

The Teaching page checks the current IPC job and control status before it
enables motion review. For vertical descent, complete a new checked
alignment if the station, IPC boot, lease, or Stop generation changes.

Use the IPC executor repo for the gateway, wired AGV link, and device
configuration. Install `bleak==3.1.0` in the Katana environment for the
Bluetooth tools. The Bluetooth tools keep their wired-control interlocks.

## Offline checks

Install the Python test requirements in an isolated environment.

```sh
python -m pip install -r src/anodizing-modules/app/requirements-dev.txt
ANODIZING_PYTHON="$(command -v python)" ./src/anodizing-modules/tools/test-all.bash
(cd src/anodizing-modules/operator-ui && npm ci && npm test && npm run build)
```

Use a separate port and data directory for each console instance. For managed
jobs, use a fake IPC executor. The calibration repository also has standalone
tests for its three pages.
