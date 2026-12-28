# Dev console manual

## Station 3 tabs

Set `ANODIZING_STATION3_SOCKET` to the private Unix socket for the IPC page service.
See [Station 3 tunnel on Katana](#station-3-tunnel-on-katana) for the installation.
Keep the operator key file outside the data directory.
The console requires browser enrollment for all station requests, including station Stop.
The console sends these requests to `/station3/`. It does not retry them on the local adapter.
After login, the console waits for the IPC settings before it opens the station tabs.
If the settings are unavailable, the console tries again every 3 seconds.
A failed enrollment check leaves the current page open. A refusal closes the station pages.
Tabs at the same console address share enrollment for up to 12 hours.
The console keeps up to 256 station sessions. Reloading settings keeps other valid sessions active.
If all sessions are in use, a new browser receives HTTP 503 for station settings.
Try again after a session expires.
If access expires, enroll again. After an IPC restart, the console can get a new page token.
If the IPC refuses the token, the console tries the request once more with a new token.
Reload the console if the message tells you to do so.
Check the original request ID before you send another command.

In **Calibration** > **Setup**, select the camera and **Arm camera** or **Body camera**.
The integrated page uses this selection for Plan and collection through the IPC gateway.
The proxy permits these requests and their Arm reply through `/api/body-calibration`.
It blocks direct robot commands. Keep the page open to renew control.
An available device in the IPC status does not give permission to use it.
You can read saved results, check saved Pick/place inputs and use permitted simulations.
The console supplies the collision editor. The IPC supplies the model and example scene after login.
The editor checks the model hash before it shows the scene. **Use robot pose** shows the arm in its present position. It only reads the robot.

In **Calibration**, select **Tool box** and **AGV boxes** at the top. The IPC combines the two files and keeps the combination up to date.
**Pick/place** has the same two selections and keeps the last ones.
Open **Config** and select **Boxes** to edit them. Select **Tool box** or **AGV boxes** above the list. Then select a box in the list or in the 3D view.
Check the physical model again after a change. Select **Save** to replace the file. Enter a different name for **Save as new**.
Select **Delete** to delete the file on the screen. The IPC keeps the previous file in `collision/deleted`.
You cannot delete the IPC default. Wait for the active job to finish before you delete a file.

The Stop panel and receipt warnings stay visible.
Press **Escape** to request Stop, including when you edit a box.
The tool and cell boxes have transparent faces and solid edges. Save changes before you leave Calibration.
The console uses the same login for saved images and downloads.

1. Open `/dev/`.
2. Select **Calibration**, **Teaching** or **Pick/place**.
3. Select **Enroll this browser** if necessary. Use the console login.
4. Check the selected tab after login.

Old page addresses and `#/tests/` bookmarks open the selected tab. For example, `/calibration#/teaching` opens Teaching.
The simulator cannot open these tabs. Use the standalone service for local simulation.
If enrollment expires, the console closes the station workspace. The console Stop control stays available.

All four tabs show the same job owner. Use the AGV tab or the Pick/place loop to select the owner.
Check the operator name and the station before you select **Confirm and Arm**.
The browser shows the last name you used and the station from the AGV report.
If the AGV is stopped and disarmed, the form can stay open for the 10-second idle interval.
Wait for a fresh report before you confirm.

If **Operator check** blocks owner selection, complete the check on the AGV tab.

## Pick/place loop

Use an enrolled browser. Open **Pick/place**. The loop uses the IPC job gateway.
The station proxy supplies project data only for this loop. It cannot start motion.

1. Check that both devices are idle. Check that the tanks are clear. Keep the equipment off for the run.
2. Select an **Action**. **Single PICK** or **Single PLACE** does one step at one tank. Use **Single PLACE** only if the item is in the gripper.
   In **Pick from** and **Place in**, select the tank. Each entry is a saved teaching. It sets the station and the camera.
   For **Loop**, select A and B. Select the same tank for A and B to use one tank. The AGV does not move.
   A **Single PICK** or **Single PLACE** first moves the AGV to the station of the teaching if the AGV is not there.
   Two tanks must have different stations. The IPC checks its map.
   A value of **Unknown** prevents Start. To add a location, open the teaching in Teaching.
   Select the tank. Check the camera selection. Select **Save location**.
3. Select **Tool box**: the gripper or the board on the arm. Select **AGV boxes**: parts on the AGV that the arm must not touch.
   **More settings** shows the workspace limits. The UR10e checks its own joint limits.
   The IPC switches on the 24 V of the gripper by itself. If the UR10e refuses, set it on the pendant.
   Enter 1 to 100 transfers. The maximum speeds are 100 mm/s (vertical) and 22 degrees/s (joints). The arm goes to the item height plus 100 mm above the end position. It moves at the fast vertical speed to 100 mm above the end position. The last 100 mm have one speed without an item and one speed with an item.
4. Go to the e-stop. In Dev mode, turn on **Arm** and select **Start**. The robot moves.
   Your Arm approval covers all PLC permits for the job. Continue requires a new approval.
   With Dev mode off, select **Select robot control** first. Then select **Start**, enter your name and
   select **Confirm and Arm**.

With two projects, the IPC picks at A, calls station B and places the item at B.
Each completed transfer reverses the direction. With one project, the AGV stays parked. The IPC disarms and releases control at the limit.
Check the job ID, step, transfer count, gripper reply and item state.
Tight and Open cannot prove grip or release.
Closing the browser does not stop the loop. Each enrolled browser can open Pick/place to see the same job.
If a reply is missing, check the job ID. Do not repeat the request.
If the Arm reply is missing, the console requests priority Stop.
If the submission reply is missing, the console checks the job ID with the IPC.
If the console cannot verify job acceptance, it requests priority Stop.

Use **AGV and robot Stop (software)** or Escape. Check both device records.
Select **Details** below the Stop button to see the routine status.
**Stop auto-confirm** shows the IPC setting. The last automatic confirmation can refer to an earlier Stop.
Wait for confirmation of the current Stop. Complete any check that the IPC requires.
After an interruption, check the item. If necessary, set **Arm** and press **Move the arm to the travel pose**.
If the gripper is low and points down, for example in a tank after Teaching, the arm first goes 100 mm straight up. Release Pause is not necessary for this move.
To let the item go or to hold it, set **Arm** and press **Open gripper** or **Close gripper**. The arm does not move. Hold the item before you open the gripper.
The AGV must stand at a station. The arm uses the selected teaching, tool and boxes to plan the path.
If the IPC accepted a later job, review a new loop and select **Start**. Otherwise, check the saved job ID and inputs.
In Dev mode, turn on **Arm** and select **Continue**. With Dev mode off, select **Continue** and use **Confirm and Arm**.
The IPC starts the interrupted step again with the same inputs and a new job ID.
After a restart, the console checks the saved job ID, owner and transfer count against the IPC record.
The IPC checks all inputs again for Continue. The console does not save Arm approval or start the loop automatically.
The transfer count stays in the form when you change pages. Check any station errors before you select the projects.

## AGV and robot Stop

Select **AGV and robot Stop (software)** or press Escape.
On all four tabs, each separate Escape press requests AGV and robot Stop through the priority IPC link.
Escape cancels the review of earlier AGV controls. It works during an active job and before the first status reply.
After login, Escape also requests Stop for each active station target and the configured transfer service.
The station Stop controls stay in the Stop panel when you change tabs.
Select the Stop button for an active job to send Stop for that job.

The Stop panel keeps the current request and its warning when you change tabs.
You can request priority Stop again while you wait for a reply.
Only confirmation for the current request ID can clear the warning. An earlier reply cannot confirm a new Stop request.

You can request AGV and robot Stop before browser enrollment and after enrollment expires.
If the Stop reply gives no confirmation, use the physical e-stops if necessary.
Check the AGV and the robot before further work.

The IPC panel can confirm only the AGV. Station 1 recovery cannot confirm a robot Stop.
For a staffed Stop, use **Operator check** on the AGV page of the enrolled Dev console.

In Dev mode, one press is sufficient:

1. Look at the AGV and the UR10e. Make sure that both are stationary.
2. Select **Unblock** in the Operator check card or below the Stop button. One press confirms the Stop and closes the Operator check and the old Stop records. The page tries again for some seconds if the IPC is busy. It does not Arm the system or move the AGV.
3. If the Stop has a confirmation already, select the button that shows the station of the AGV.
4. Arm the system. Then call the station again.

If you cannot see that both devices are stationary, do not press the button. Keep the system disarmed.
These steps are the same with Dev mode on and off.
The robot box starts empty. A new ticket or session cancels the review. Check both devices again.
A previous AGV confirmation cannot supply robot proof.

The console saves unconfirmed Stop receipts. It checks the original
request again after a restart. A later Stop can have a different ID.
The console can close an old receipt if the IPC has no record for its ID.
The receipt must come from an earlier executor start. The IPC must be disarmed with position confirmed.
No Stop can be pending or unconfirmed. Recovery must be complete.
This closes the warning. It does not prove the original Stop.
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
requires a compatible IPC operator snapshot. Dev mode enables
**Clear Stop** and **Reset AGV link**. The old environment flag cannot enable these actions.
If the console tells you to switch the AGV off and on, follow the site
procedure. The console shows that instruction while fresh feedback reports
the AGV Stop flag unless the IPC reports position loss.

The Dev console shows **Position lost** while the IPC reports the latch.
The banner includes the station if the Stop receipt gives one. Follow the
homing steps on the IPC status screen.

## Dev mode

Check **Dev mode** beside Stop. Use this mode only during supervised tests.
The IPC reads `dev_mode` from its full feedback profile. The default is off.
Stop and restart keep the setting. They cancel Arm and any move approval.

1. Read the PLC values beside Arm. **No signal** means that the IPC has no current PLC sample.
2. Check the tanks, equipment, doors and all other permits. The IPC ignores PLC signals in Dev mode.
3. Select **Arm** for AGV travel. For a loop, turn on **Arm** in Pick/place.
4. Keep the e-stop accessible. Without RTDE, the IPC cannot receive the upper e-stop signals.
5. Check the robot and the route before you select a station.
6. If the arm is outside the travel pose or no pose is saved, check the six joint angles in radians.
7. Select **Move anyway** to approve one station call or Resume. If in doubt, select **Cancel**.

If the IPC refuses, read the reason and check the new status before you make another request.

For the next hand remote trip, use **Hand remote · Move anyway** to review the angles.
Approval ends if the arm starts to move or a joint changes by more than 2 degrees.
If the IPC cannot record approval in time, check the angles again. Approve the move again only if safe.
After a UR10e safety fault or Stop, wait for a new NORMAL reading. A lost link cannot clear the fault.
Without a joint reading, a current disconnection report or a verified power state can permit a call without a prompt.
The hand remote reports its target at departure. Check the route before you use the remote.
The loop always requires fresh travel pose feedback. A pose failure stops the loop.
Keep the Stop procedure.

The tower buzzer is silent when you enter Dev mode. The lamps keep their usual patterns.
When **Beep muted** shows, select **Unmute** on **Stations & move** or the IPC screen.
Select **Mute beep** to silence the buzzer again. Neither control starts motion.
An executor restart keeps your choice in Dev mode. Normal mode restores the usual beeps.

**UR10e: no signal (Dev mode)** means that the IPC has no current RTDE data.
Without this signal, the IPC permits a search only if the reader reports that the travel pose file is absent.
If the file exists, the IPC requires current travel pose data. An invalid file blocks the search.
You can still use the station 1 shortcut when the AGV is stationary.
A reported UR10e safety fault still blocks homing. Loss of the signal does not clear the fault.
The usual Arm and travel pose checks still apply to moves.

### Confirm station 1 without a search

In Dev mode, the IPC can accept a known position when it shows **Position lost**.

1. Check that the AGV is at station 1.
2. Set Arm to OFF. Release control.
3. Wait for two current reports from the same AGV after the last halt.
4. Select **AGV is at station 1** in **AGV recovery** or hold that button for one second on the IPC.
5. If the button does not appear, read the reason. Follow the search instructions.

If Stop is latched, the IPC checks that Stop is confirmed.
It checks that no job, manual move or station call is active.
The laser must be clear. The UR10e must have no safety fault.
Both reports must show station 1, arrival, a stop, zero speed and no fault.
The IPC records the position without an AGV command. The next move still requires Arm and the usual travel pose checks.

### Review IPC holds

Use an enrolled browser with Dev mode on. Open **Stations & move**.
Read **IPC holds**. Each entry gives the cause, the first observation time and the usual remedy.
The first observation time can change after a restart or page reload.
Select **Copy details** to copy the list and up to 20 related IPC events.
After an IPC restart, check the saved result for homing, Stop confirmation or Clear Stop.
An attempt alone does not confirm a reset. Check the current status.
An active hand remote trip shows the target station until the trip ends.
If the browser blocks the clipboard, check clipboard access.

1. Wait for all jobs and robot steps to finish. Check that the robot program has stopped.
2. Check the AGV and the UR10e separately. Make sure that both devices are stationary.
3. Read the cause and the remedy of the entry. Then select its action. In Dev mode, the IPC does most resets immediately.
4. For an unconfirmed Stop, a dialog opens. Check both devices again. Confirm the action or select **Cancel**.
5. Check the current status. If the request fails, read the list again before another request.

A Stop confirmation records your observation of both devices. It does not release the Stop.
A homing reset discards the old arrival. Follow the IPC instructions for the next search.
An operator review aborts the specified work. Control takeback releases the module lease.

**Release Pause** can start motion. Keep a person at the e-stop.
Use the pendant for UR10e safety faults. A reset cannot remove an e-stop, obstacle or laser condition.

1. Claim control on the AGV page in Dev mode.
2. Select **Release Pause**. A dialog shows the target station from the AGV. It also warns you if the arm is not in the travel pose.
3. Check the path and the arm. Select **Release Pause** in the dialog to send one Resume, or select **Cancel**.
   In Dev mode, this also approves one Resume outside the saved pose.
4. Wait for the IPC to disarm. The IPC does not retry Resume.
   After a press of the green button or the e-stop on the AGV, the AGV can drive to station 1 first. The IPC lets it and then asks for station 1.
5. If position is unknown, follow the homing instructions. At station 1, follow the instructions under **AGV recovery**.

For old Stop receipts, wait for the current Stop to finish. Disarm the AGV.
Select **Mark reviewed** to record current evidence for each unmatched receipt.
The IPC keeps the history. The review does not prove the original Stop.
Both actions require fresh reports from the stopped AGV and the stationary or disconnected UR10e.

### Check saved role inputs

With a current Dev mode IPC Arm approval, select **Check saved role inputs** in Pick/place.
This read-only check uses the saved offset. It needs no separate setup confirmation or local Arm selection.
Motion still requires the usual checks and approvals.

In both modes, check the target before you select a station or **Resume**.
With current IPC data, either selection can start travel immediately.
Check the displayed location before you end a visit. With a known position, one selection ends the visit.
For other safe holds, check the location and select **Confirm safe hold**.
With current status, wired speed, control takeback and battery override also use one selection.
Takeback disarms the AGV. The battery floor still applies. Link reset stays specific to Dev mode.
The signed requests for speed, takeback and reset identify the action as `Dev console`.
The IPC still checks enrollment, control, equipment state and limits.
Use the existing AGV page key for Dev mode actions.

**New test session** immediately clears the checklist, settings and test record in Dev mode.
Download the record first if you need it.

Dev mode is the only Dev switch. The IPC ignores the old switch setting.
Neither `ANODIZING_DEV_SKIP_TRAVEL_POSE` nor `ANODIZING_DEV_ACK_RESET` enables Dev mode.
If **Dev mode** shows `unknown`, check the IPC link. Wait for a current reading.
Before production, set `dev_mode` to `false` in the IPC profile. Restart the executor.
Check that **Dev mode** shows `OFF` beside Stop.

## Station visits

After a successful visit, the console compares the saved result with the IPC evidence.
If they agree, the console automatically archives the result and shows **Last successful station visit**.
You can request another station when the other travel checks permit it.
If the visit fails or stops early, or the evidence is uncertain, complete the **Operator check**.
If the results differ, the console blocks the next call.

## Hand remote and station 1

Open **Stations & move**. Read **AGV recovery** before each move.
The IPC detects motion from AGV reports. It cannot prevent the first movement.

- **Hand remote: ready** applies to the next valid move only. Station calls from the console have separate limits.
- **Hand remote blocked** gives the reason. Wait for current IPC status if the link fails.
- During position recovery, **ready** applies only to the station 1 search.
- A saved Stop receipt can still block Arm. Read the current Stop status on the IPC.

Wait for each job, station call and Arm or Disarm operation to finish.
Keep the path clear. Keep the UR10e in the travel pose. Stop all UR10e programs.
The IPC requires fresh pose evidence unless a [Dev mode](#dev-mode) exception applies.
With Arm active, keep the control lease current.
For a remote station call, select a different learned station in mode 2. Do not select station 17.
Wait for **Hand remote: ready** again after arrival. You do not need to select Disarm between valid remote calls.

Stop confirmation does not clear Pause. Do not use Resume to enable the hand remote.
If Pause continues, follow the restart instructions on the IPC.
Complete any required job review in the console. Follow the numbered steps on the IPC.
After the search, use **Confirm station 1** on the IPC.
In Dev mode, you can [confirm station 1 without a search](#confirm-station-1-without-a-search) if the IPC permits it.

## AGV status and battery history

The AGV controls give a recovery instruction when fresh feedback shows that
the AGV needs to find the station 1 marker. A fresh report of an AGV Stop or
Pause takes priority. Stale feedback hides the recovery instruction.

**Last report** shows when the IPC received the last AGV status report.
Each client signal renews the **lease** (the time a client has control), and the IPC stops motion when it expires.
A dash means that the value is unavailable.

The battery charts cover 24 hours and ten days. The dashed line marks the
configured battery floor. A green line below each chart marks estimated
charging based on increases in battery percentage.

## Power

On the AGV page, **Overview** shows the **Power** card. It shows the state of
the UR10e and has these buttons:

- **Power on arm**
- **Release brakes**
- **Power off arm**
- **Shut down controller**
- **Shut down IPC**

A button is available only when the IPC can do the action. The text below the
buttons tells the reason. The IPC refuses all buttons during a job and while the
AGV or the UR10e moves. Arm blocks the UR10e buttons, but not **Shut down IPC**.
A Pause between two stations does not block the buttons.

If the arm has power in Local mode, only **Shut down IPC** is available. It cannot
shut down the UR10e. Use the pendant for this before you turn off the AGV.
Wait for the power command to finish before you select **Arm**.
If the last AGV report showed motion and is too old, only **Shut down IPC** can remain available.

The arm buttons need Remote control on the pendant. Only the pendant can reset
a safety Stop or start the controller. Keep clear of the arm when you release
the brakes.

**Shut down IPC** shuts down the UR10e first. Wait until the IPC power light
goes out. Then turn off the AGV. The IPC power button starts the IPC again.

The card reads `GET /api/ur-power` while **Overview** is open. A button sends
`POST /api/ur-power` with `action`. This route needs browser enrollment.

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

### Camera presets

For integrated Plan and collection, use the IPC settings in `calibration_stage`.
The default camera is in `camera`. The `cameras` object can also contain
`realsense`, `basler` and `hikrobot` settings. The IPC checks the provider,
serial number and capture settings. It rejects an unavailable camera.

For local console presets, add a `cameras` object to `calibration` in `site-profile.json`.
Use `basler` and `hikrobot` as the keys. Set `camera_provider` to the key in
each entry. Set `serial`, `intrinsics` and `camera_fps` for each camera.
Use a path relative to the data directory for `intrinsics`.
You can also set `camera_exposure_us` and `camera_gain_db`.
Keep the board, session and robot address in `calibration`.
Without `cameras`, the page uses the single camera settings in `calibration`.

In **Setup**, a saved camera sets the camera fields and the mount.
In **More settings**, a different **Camera** loads its preset. The preset changes only the camera fields.
**Load IPC calibration profile** restores all profile settings except the mount.
Check the mount, the serial number and the lens intrinsics before capture.
Direct gateway stages use the IPC defaults.

### Teaching

1. Select **New teaching**. The page selects the tank at the present AGV station. Change **Tank** if necessary.
2. Select the board, the calibration result and the tool at the top.
3. Stop the arm and the AGV. Select **Capture marker**. The page checks changed settings by itself.
4. Move the gripper to the pick position with the pendant. Select **Read TCP and save pick**.

To correct the tank of a saved teaching, open it in **Saved teaching**. Select the tank. Select **Save location**.
For a single ArUco marker, open **More settings**. Change **Marker type**.

Keep Teaching visible during a joint motion. If the console receives no
Teaching heartbeat for two seconds, it requests Stop.

To edit a box, open **Config**. Select **Boxes**. The editor uses the enrollment in the current browser tab.
A page change clears **Arm** and the TCP confirmation that **Arm** supplied.

The Teaching page checks the current IPC job and control status before it
enables motion review. For vertical descent, complete a new checked
alignment if the station, IPC boot, lease, or Stop generation changes.

Use the IPC executor repo for the gateway, wired AGV link, and device
configuration. Install `bleak==3.1.0` in the Katana environment for the
Bluetooth tools. The Bluetooth tools keep their wired-control interlocks.

## Station 3 tunnel on Katana

Schedule idle time with the service owner, the IPC maintainer and the line operator.
Save the current service files, SSH restrictions, forwards, release IDs and console settings.
Keep the backup outside Git. Record which services start at boot.

### Prepare the link

1. Use the existing Katana account that owns the only key that the IPC accepts.
   Replace `tunnel-user` with that account. Do not create a key or copy a private key.
   Replace `~/.ssh/site_identity` with the existing identity file. SSH expands `~` for the service account.
   Check that the account can use the key without a prompt.
2. Replace `ipc-user` with the approved IPC account. Replace `192.0.2.10` with the IPC address.
   Replace `console-group` with the private group of the Dev console service.
   Check group membership and primary group IDs. Only the console account and tunnel owner may have access.
3. Ask the IPC maintainer to check the existing key restrictions.
   Require `permitopen="127.0.0.1:18891"` on that key for local TCP forwarding.
   Keep all other key restrictions. Permit only local TCP forwarding in the applicable SSH server policy.
   Disable remote and stream-local forwarding on the server for this connection.
   If this affects another service, stop the installation. Do not relax the restrictions.
4. Obtain the IPC host public key from the maintainer through a separate trusted channel.
   Put one entry with the alias `station3-ipc` in `/etc/station3/known_hosts`.
   Use the format `station3-ipc KEY_TYPE PUBLIC_KEY`. Do not put the key in Git.
   Set the directory owner to root and the mode to 0755.
   Set the file owner to root and the mode to 0644.
   Compare the result of `ssh-keygen -lf /etc/station3/known_hosts` with the approved fingerprint.
   Stop if the fingerprints differ.
5. Install the compatible IPC executor first. Match the IPC page release to the console calibration pin.
   Check that only IPC loopback listens on port 18891. Keep the page service on loopback.

### Install the unit

Save this template as `/etc/systemd/system/station3-tunnel.service` after you replace the example values.
Use root ownership and mode 0644. Keep the socket directory exclusive to this service.

```ini
[Unit]
Description=Station 3 IPC page tunnel
Wants=network-online.target
After=network-online.target
StartLimitIntervalSec=0

[Service]
Type=simple
User=tunnel-user
Group=console-group
RuntimeDirectory=station3-link
RuntimeDirectoryMode=0710
UMask=0117
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=read-only
PrivateTmp=yes
ExecStart=/usr/bin/ssh -F /dev/null -N -T -a -x \
    -o BatchMode=yes -o IdentitiesOnly=yes -i ~/.ssh/site_identity \
    -o HostKeyAlias=station3-ipc -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile=/etc/station3/known_hosts -o GlobalKnownHostsFile=/dev/null \
    -o UpdateHostKeys=no -o ExitOnForwardFailure=yes -o ConnectTimeout=10 \
    -o ServerAliveInterval=15 -o ServerAliveCountMax=3 \
    -o StreamLocalBindMask=0117 -o StreamLocalBindUnlink=yes \
    -L /run/station3-link/page.sock:127.0.0.1:18891 ipc-user@192.0.2.10
Restart=always
RestartSec=5s

[Install]
WantedBy=multi-user.target
```

1. Run `systemd-analyze verify /etc/systemd/system/station3-tunnel.service`.
2. Run `systemctl daemon-reload`. Run `systemctl enable --now station3-tunnel.service`.
3. Check `systemctl status station3-tunnel.service` and `namei -l /run/station3-link/page.sock`.
   Check the tunnel owner and the console group on both objects.
   The directory must have mode 0710. The socket must have mode 0660.
   Check that an unrelated account cannot reach the socket.
4. Use the console account to check the link.
   Run `curl --fail --silent --show-error --unix-socket /run/station3-link/page.sock -o /dev/null http://127.0.0.1:18891/`.
   Do not print the page or its token. Check that a LAN client cannot reach IPC port 18891.
5. Retire the direct station forwards. Keep the console operator key requirement.
   Set `ANODIZING_STATION3_SOCKET=/run/station3-link/page.sock` in the Dev console service environment.
   Ask the owner to restart the console with this setting.
6. Check that station data requires login. Enroll once. Check read-only status and each station tab.
   Check the model, a saved image and a saved file. Do not request motion.
   If a check fails, use the rollback procedure.
   Before supervised operation, check that Stop works from each of the four tabs.

### Rollback

1. Keep the line idle. Ask the owner to stop the new console service.
2. Run `systemctl disable --now station3-tunnel.service`.
   Check that the socket is gone. Restore the previous unit files and host key configuration.
3. Restore the saved IPC restrictions, matched IPC services, console release, submodule and settings.
   Restore only the previous approved forwards. Remove the new socket setting if it was absent before installation.
4. Run `systemctl daemon-reload`. Restore the recorded service states.
   Check the previous login, status and network restrictions before use.
   If a check fails, keep the line idle and contact the service owner.

## Offline checks

Install the Python test requirements in an isolated environment.

```sh
git submodule update --init --checkout calibration
python -m pip install -r src/anodizing-modules/app/requirements-dev.txt
(cd calibration/src/anodizing-modules/operator-ui && npm ci && npm run build)
(cd src/anodizing-modules/operator-ui && npm ci && npm run build)
ANODIZING_PYTHON="$(command -v python)" ./src/anodizing-modules/tools/test-all.bash
```

The last command runs all tests of the console and the calibration submodule.

Use a separate port and data directory for each console instance. For managed
jobs, use a fake IPC executor. The calibration repository also has standalone
tests for its three pages.

### Offline executor compatibility check

Use the pinned Calibration checkout. Set `EXECUTOR` to the executor checkout.
Run this test from the console repository. It uses fake devices and a local HTTP listener.

```sh
app=src/anodizing-modules/app
PYTHONPATH="$app:$EXECUTOR/src" python3 -m pytest -q "$app/test/executor_pair.py"
```

The console keeps the original version 1 Stop warning after a restart.
An old AGV confirmation gives no version 3 robot proof.
The offline pair checks cover lease renewal, signed robot observations and Stop ID lookups.
The console uses `snapshot_seq` to order job data, control data and Stop ID lookups within one IPC boot.
It uses the request start time to order device data.
The device sample and the control data can come from different times.
A new device sample cannot extend the control lease.
After a link failure, a command reply cannot restore control.

## IPC Calibration stages

Use the shared `pickplace` client on the Dev server Python path.
Set `ANODIZING_STAGE_CLIENT` to a local JSON file outside Git.
Include `host`, `port`, `stop_port`, `key_file` and, if necessary, `ca_file`.
Use a separate module key with the `jobs` and `read` scopes.
Keep the existing station tunnel and priority Stop connection.
Check the selected IPC project and camera settings before you start.

Enroll the browser. Open **IPC Calibration stages** on Calibration or Teaching.
If the stage service is unavailable, you cannot start a stage. If a reply is missing, select **Check job**. The console keeps the request ID until it gets the result or a refusal before submission.
Keep Arm off. Select a stage and select **Start stage**.
Keep this browser open during the review.

1. Use **preview** to check the focus and markers.
2. Use **board** to check the pose and rejection reasons. Repeat a rejected capture.
3. For **reference**, check the active TCP. Keep the full marker in view.
   Check the reference image. A new reference requires a new pick.
4. Use the pendant for positioning. Stop at the lower endpoint.
   For **teach**, confirm that the marker and object stayed in position.
   Check the TCP before you select **Save pick**. Keep the arm stationary.
5. For **locate**, put the marker in view again. Check the image and the exported poses.
6. For **save_location**, check the project hash, station and tank tag before you save.

For hand-eye planning, select **plan** after the board check.
Stop the robot program first. RTDE control can interrupt a program.
Review and save the boxes on the Calibration page.
Check that the IPC profile uses this scene and the reviewed factory model.
Confirm the four setup checks. Select **Start stage**.
Check the image, collision scope, angles and planned views.
The `supervised_self` scope excludes external objects.
Select **Review complete** or **Cancel**. Review does not start collection.
Stop or loss of control cancels review. An active dry run can finish.

If a response is lost, select **Check job**. Do not start a second job.
Cancel cannot undo a native capture or an export. Only **collect** can move the robot.

## Drafts and holds in both modes

When you change pages, the console keeps projects A and B and the draft limits.
It reads the project list again and checks the selections and limits before use.
If the read fails, check the station link. Select **Retry**.
Check the transfer count again. The console does not keep the Arm approval for a new loop.

On **Overview**, select **Open Stations** to see the causes and the next checks.
**Console holds** counts only the holds that the console can identify.
In Dev mode, **Holds** also includes the IPC list when available.
On the IPC screen, open **Locks**. Each line gives the type of lock and the next check.
The Dev list gives the same instructions for IPC locks.
If the IPC cannot save a job, call a technician. Operator check cannot clear this fault.
**Hard** requires physical action, a restart or independent evidence.
**Soft** can require confirmation. A count of zero does not give permission to move.

Keep the console service connected. Keep Arm off. Check both devices at the AGV.
Anyone at the IPC screen can make the decisions below. Hold the applicable button for one second.

- In either mode, use **End visit** only at the station shown for the visit. This aborts the visit.
- In either mode, use **Confirm hold** after you check the station and the safe condition of the equipment.
- In Dev mode, check the job, item and location on the screen before you select **Abort job**.
- In Dev mode, select **Discard arrival** only for a failed home arrival. The position stays unknown.
  Start a separate supervised search at the console. Use **Confirm station 1** when instructed.

The IPC screen needs no Dev key. Normal mode keeps the normal operator checks.
The console service checks the journal and pending Stop records without a second click.
Wait for the status change. The first valid decision applies. The journal identifies the screen as `IPC panel`.
If the request expires after five seconds, check the hold and the console before you try again.
These buttons cannot start motion.

Check the final action before you confirm it. **Release Pause** can start travel.

The browser tab keeps the stage, station and tank tag for this session.
Check the values after a reload. Repeat the setup checks when you change pages or close the panel.
**Start stage** stays disabled until you complete all the Plan checks.

After a successful stage supplies a project path and SHA-256, the console checks that project again on reload.
If the version changed or the read fails, check the project before you enter its SHA-256.
The IPC still checks the version before use.

The console checks a running stage every 0.75 s after each response.
If a status read fails, it tries again after 1.5 s.
After a lost Start or reply response, select **Check job**.
The console does not repeat Start or a reply automatically.

## Camera mount

On the integrated Calibration page, select the camera and mount in **Setup**.
For **Arm camera**, keep the board fixed in the work area.
For **Body camera**, attach the board to the flange. Include the board and bracket in the tool boxes.
Use a new session. Check the camera serial number. Save a complete `cell` scene with external keep-out boxes.

See the [module guide](../calibration/src/anodizing-modules/README.md#automatic-capture-on-the-integrated-calibration-page)
for the views, the two stages and the target.

Check clearance. Make sure the base cannot move. Keep the full board in the camera image.
Set **Arm** to on. Press **Calibrate** once. Keep the page open.

For the body camera, the preview must show the full board. The distance is not important. If the board is too near, the
arm moves it back to the middle of the image for the views. At the end, the arm goes back to the start pose.
The IPC checks the plan, moves the arm through the views and calculates the result. Use **Stop** to end the movement.
If a step fails, the page shows the reason and the action. Do the action and press **Try again**.
**Plan and collect** has the single steps.
The direct gateway **collect** stage uses the IPC body profile.
Stop or loss of control cancels collection. Use standalone Calibration for manual capture.
Fit the session. Use new pendant views for verification.
Keep the IPC disarmed for the stage jobs. Enter the active gripper TCP in Teaching.
Use Reference, Teach and Locate for one stationary ChArUco pick target.
Save location changes the project only. Use the station builder to prepare a bundle.

### Cameras for Pick/place

Use Teaching to save the station and tank after you teach the pick target.
For a body camera only, keep **Use the arm camera after the body camera** clear.
The console shows the saved camera plan. Its IPC stage cannot save the arm reference.
For two cameras, select this check box and an arm reference without a station or tank.
Use the same board, manifest, robot and gripper TCP. Select **Save location** after each new capture.
Read the camera sequence for A and B in Pick/place and the loop. Keep the AGV parked for each capture.
Start at the source with the robot at the travel pose. Use the existing Arm control once.
An arm camera station keeps its saved observation pose. A body camera station reads the board first.
If the arm camera is also in use, the robot moves to the calculated view for one more capture.
A camera error stops the job. Check the item and the job error before recovery.
