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

The AGV page shows the cause when the link is lost. The recovery notice
shows the recovery time for 30 seconds.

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
