# Dev console manual

## Station 3 tabs

Set `ANODIZING_STATION3_SOCKET` to the private Unix socket for the IPC page service.
See [Station 3 tunnel on Katana](#station-3-tunnel-on-katana) for the installation.
Keep the operator key file outside the data directory.
Sign in for all station requests, including station Stop.
Select **Sign in** in the right column. Enter the **Operator key**. Press **Sign in**.
If the key is incorrect, the page clears the field. Enter the key again. Press **Sign in**.
The console sends these requests to `/station3/`. It does not retry them on the local adapter.
After login, the console waits for the IPC settings before it opens the station tabs.
If the settings are unavailable, the console tries again every 3 seconds.
A failed access check leaves the current page open. A refusal closes the station pages.
Tabs at the same console address share access for up to 12 hours.
The console keeps up to 256 station sessions. Reloading settings keeps other valid sessions active.
If all sessions are in use, a new browser receives HTTP 503 for station settings.
Try again after a session expires.
If access expires, sign in again. After an IPC restart, the console can get a new page token.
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
Wait for **Saved**. Check the name in the list. To change it, enter the new name. Press **Rename**.
If the list changed, select the saved name again.
To remove the saved box, press **Delete**. Check the name. Press **Delete now**. The IPC keeps the previous file in `collision/deleted`.
You cannot delete the IPC default. Wait for the active job to finish before you delete a file.

In **Config > Boxes > Tool box**, set the **Grip point** (TCP) from the arm flange.
Enter X, Y and Z in mm. Each can be from −500 to 500. Open **More** for roll, pitch and yaw in degrees.
**Read from the pendant** fills all six fields without moving the arm. The cross follows the point as you type.
Drag to rotate. Drag with the right button to move the view. Use the wheel to zoom.
**Save** only writes the boxes. It sends nothing to the arm. Item and Tank show the point for reference.

With no point in the tool file, each teaching supplies its own. The box view uses the selected teaching or the newest one.
With neither a teaching nor a saved point, the view shows an example pose.
**Read TCP and save PICK** uses the selected tool point and the current flange pose.
Changing the point later keeps the taught flange pose. It leaves saved teachings unchanged.

Check the grip point in the Arm review. The job sets the point on the still arm before the first move.
If two teachings need different points, the job switches at rest before the next end.
If the arm refuses the point or reports a different point after one second, the job ends before that move.
Check the tool values and the arm connection. The last point can stay active after the job.

Enter **Tool weight (kg)** beside the grip point. Use the weight of the empty gripper and everything fixed to it.
Open **More** to set the tool centre of mass. Enter X, Y and Z in mm from the flange.
Leave all three blank to use the tool box centre. The **UR10e** line shows the current weight and centre when the IPC has feedback.
**Read from the pendant** fills only the grip point. **Save** sends nothing to the arm.

In **Item box**, enter the rack **Weight (kg)**. Each weight can be 0 to 12.5 kg.
The tool plus the heaviest rack must be at most 12.5 kg. Zero is a weight.
Leave the tool weight blank to keep the current UR10e setting. This can be the last setting from another job.
With a tool weight and no rack weight, Pick/place shows **Tool only**.
With **All item boxes**, the job uses one rack, the heaviest with a saved weight.

Check the weights at Arm. The job sets the load on the still arm before motion.
It adds the rack after PICK closes and removes it after PLACE opens, before the first lift.
The rack centre follows the item box, including the grip point, offsets and job height.
If the first weight or centre check fails, the arm stays still.
If the check fails after the gripper step, the job continues the lift and reports a warning.

Select a saved **Tool box**. In **Item box**, select an item or **New item**.
Enter a name. Use letters, numbers and underscores. Measure the width along the gripper and the depth across it.
Use the outside of the rack. The gripper can go into it. The check skips pairs that move together.
Enter **Height** from the grip point to the bottom in mm. Use 0 to 1200.
The next three values start at 0. Measure them in mm at the grip pose.

- **Above the grip point** goes from the grip point to the top. Use 0 to 500.
- **Centre right** moves the centre to the right. Use a negative value for left.
- **Centre back** moves it towards the back of the tank. Use a negative value for nearer.

Use −500 to 500 mm for each centre value. Face the tank as for **Tank box**.
The path, lift and travel checks and both previews use the full rack. Only the part below sets the lift distance.

**Save** updates the tool file and its combinations with AGV boxes.
To rename the item, change the name and save. **Delete** removes the item.
If the selected name goes away, Pick/place uses **All item boxes**.
With a positive height and no item boxes, the job uses the width and depth of the tool.
Old jobs without a height use the saved approach and the old item boxes.

**Tank box** is optional. Select the tank number. Enter a name.
The walls and floor are for the drawing only by default.
In Dev mode, you can change **Use tank boxes in the path check** for all tanks.
When it is on, the IPC checks the walls, floor and rim. Other modes show the setting.
Use the smallest clear opening and the thickest wall or floor. Measure the inner height from the rim to the floor.
The box starts at the taught grip point, so you do not measure the board. The board must be on the front face of the tank.
If you grip in the middle of the opening, keep 0 for **Centre right** and **Centre back**.
Enter the rim height above the grip point. Use a negative height for a lower rim. All distances are in mm.
Check the four blue walls and the floor. Until you teach the tank, the view shows an example position.
Select **Save**. To rename the box, change the name and save it again.
**Copy** replaces the boxes in **Copy to**. The list starts with all empty tanks.
Use it only for tanks with the same dimensions and the same grip point in the opening. **Delete** removes one tank box.

The view shows your changes before you save. Correct the fields with a red border to use **Save**.
Read the lines below the view in Boxes, Pick/place and Loop. Each line names two parts and gives the space in mm.
Red marks a pair in the check. Orange means **Drawing only**. The tank cannot refuse a path in this mode.
**At the lift limit** gives the space at the end of the possible lift. The job can use a shorter lift.
**At the travel pose** gives the space there. Select **Show travel pose** to see it.

The Stop panel and receipt warnings stay visible.
Press **Escape** to request Stop, including when you edit a box.
The tool and cell boxes have transparent faces and solid edges. Save changes before you leave **Boxes**.
The console uses the same login for saved images and downloads.

1. Open `/dev/`.
2. Select **Calibration**, **Teaching** or **Pick/place**.
3. Select **Sign in** if the page asks for the operator key.
4. Check the selected tab after login.

Old page addresses and `#/tests/` bookmarks open the selected tab. For example, `/calibration#/teaching` opens Teaching.
The simulator cannot open these tabs. Use the standalone service for local simulation.
If access expires, the console closes the station workspace. The console Stop control stays available.

Check **Control and Arm** on **AGV** or **Pick/place**.
If the AGV page asks for control, press **Select AGV page**.
In Dev mode, one press on **Arm** can switch from idle robot control to the AGV page
even just after a console restart. The console uses the same module key.
Check that the AGV page has control and shows **Armed** before calling a station.
For a robot job, press **Select robot control** if the page shows it.
A late Release leaves the new owner and Arm in place. Check the current owner before you retry.
Check the operator name and the station before you select **Confirm and Arm**.
The browser shows the last name you used and the station from the AGV report.
If the AGV is stopped and disarmed, the form can stay open for the 10-second idle interval.
Wait for a fresh report before you confirm.

If **Operator check** blocks owner selection, complete the check on the AGV tab.

## Pick/place loop

Sign in. Open **Pick/place**. The loop uses the IPC job gateway.
The station proxy supplies project data only for this loop. It cannot start motion.

**Arm now** shows the last arm position from the IPC. Drag to turn the view.
If the data is old, the arm stays grey. If the grip is unknown, the view includes the item box if available.
The box does not prove that the gripper holds the item.

If a check supplies a blocked position, the view shows the two parts in red.
Read the gap and the necessary space above the view. Select **Show arm now** to see the arm again.
Select **Show blocked move** to see the same check. These buttons only change the view.

1. Check that both devices are idle. If the AGV must drive, check that the tanks are clear. Keep the equipment off for the trip.
   Work at the current station and a return to the travel pose need no tank travel check.
2. Select an **Action**. **Single PICK** or **Single PLACE** does one step at one tank. Use **Single PLACE** only if the item is in the gripper.
   In **Pick from** and **Place in**, select the tank. Each entry is a saved teaching. It sets the station and the camera.
   For **Loop**, select a teaching for A and B. For one tank, select the same teaching twice.
   Press **Add station** for each new row, up to eight rows. Use the cross to remove a row.
   Start with the item at A and all other slots empty. The IPC cannot detect an item in a slot.
   For a **full slot** message, check the row in the message and the row before it.
   Use different stations in adjacent rows, including the last row and A.
   You can use the same station again after a different station. Use the same teaching for that station.
   Under **Between PLACE and PICK**, keep **Stay at the station** or select a station for the drive away and back.
   Select a learned station outside the list. This station needs no teaching. The page saves the rows and the trip.
   If the AGV must move first, the button starts with **Go to station** and the station number.
   Two tanks must have different stations. The IPC checks its map.
   If a station is outside the learned range, open **AGV**. Select **Stations & move**.
   Compare the range with the station in **Teaching**.
   If the location is **Unknown**, open the teaching in **Teaching**.
   Select the tank. Check the camera selection. Select **Save location**.
3. In **Tool box**, select the gripper or the board on the arm.
   In **AGV boxes**, select the parts on the AGV that the arm must not touch.
   Select **Item in the gripper** if the tool has item boxes.
   A selection fills the saved height if the item has one. You can change it for this job.
   Enter **Item height (mm)** from the grip point to the bottom of the item. Use 0 to 1200. Zero leaves only the part above the grip point, if any.
   **Tank views** starts closed. Select it to see the tanks. The page saves your choice.
   The page checks the tanks when the views are closed. A lift or travel limit opens the views.
   Check the lift limit for each teaching. Select **Show travel pose** to see the item above the AGV.
   A message gives the minimum rise if the item is too low. The IPC does not change the travel pose.
   If you save a new travel pose, Pick/place shows the result for that pose.
   Teaching and Pick/place show the saved board position. With the tank check on, the camera gives the tank position for the job.
   **More settings** shows the workspace limits. The UR10e checks its own joint limits.
   The IPC switches on the 24 V of the gripper by itself. If the UR10e refuses, set it on the pendant.
   Enter 1 to 100 transfers. The maximum speeds are 100 mm/s (vertical) and 22 degrees/s (joints). In **More settings**, set **Final approach (mm)** to 20 to 100. The page saves the value. The default is 100.
   The arm uses the final speeds for this distance on the last descent and the first lift.
   Set one final speed with an item and one without an item. The arm uses the fast speeds above this part.
   Open **More settings**. Set **Vertical without item (mm)** to clear the parts at the side. Measure from the taught grip point.
   Use **Final approach** to 1300 mm. With an item, the arm adds **Item height**. The page shows the result.
   Leave the field empty to use **Item height** plus 100 mm with and without an item. The page saves the choice.
   With smooth moves off, the arm moves straight up or down below each height.
   Set **Fast speed with item** lower if the liquid can move parts on the rack.
   For PICK, the gripper closes fully after the first lift. For PLACE, it opens halfway before the final approach.
   In **More settings**, set **Smooth moves (mm)** to 0 to 50. The page saves it for Single PICK, Single PLACE and Loop.
   Zero keeps the stops between moves. Older jobs use zero. The Arm review shows the value only when it is above zero.
   If a swing bows more than 30 mm in the model, the arm can pass through one or two extra points without stopping.
   This also applies at zero and on **Back to travel pose** after the lift. If no nearby joint solution fits, the swing stays direct.
   With a positive value, the arm can turn straight into the fast descent on PICK and PLACE.
   After the camera look, the IPC checks the turn and the descent together with the swing. It waits at most 1 s for them.
   If a result is late, the path fails a check or space is short,
   the arm swings as usual and stops above the slot. The log shows the reason in a `join` step.
   On a joined path the IPC checks position and angle on the way down. It stops the arm if it is off line.
   PICK can slow down for the last part and PLACE can speed up during the lift without stopping.
   The arm can start turning towards travel before the top. Short moves and tank clearance can reduce the radius.
   The arm still stops for each camera look and gripper step. In force mode it stops 20 mm above the slot to zero the sensor.
   To find the slot by touch, open **More settings**. Select **Force mode on the last descent**.
   Set **Contact force (N)** to 10 to 60. The default is 20.
   Set **Extra depth (mm)** to 0 to 20 below the taught height. The default is 5.
   The page saves both numbers. Each time you load the page, force mode is off.
   In Dev mode, look next to **Arm** for **Force mode** and the two values.
   **Continue** uses the saved job settings, including force mode.
4. Go to the e-stop. In Dev mode, turn on **Arm**. With Dev mode off, press **Select robot control** if necessary.
5. Press **Start** for a loop. For a single job, press **PICK only if the gripper is empty** or **PLACE only if the gripper holds the item**.
   In Dev mode, motion starts now. With Dev mode off, enter your name. Press **Confirm and Arm** for each job.
   Your Arm approval covers all PLC permits for the job. After success the IPC disarms.
   In Dev mode the page switch stays on for its 10 minutes. While it is on, **Start** can run another job.
   A Stop or interruption clears the Arm switch. **Continue** needs a new approval.
   Before a force search, the IPC checks the path to the depth limit with and without the item.
   In force mode, the arm stops briefly 20 mm above the taught height. It then moves down at up to 10 mm/s.
   The result shows **contact** or **limit** and the height from the taught point.
   A minus sign means below the point. Both results start the usual gripper step.
   The first lift starts at the actual height. If the path below the point is too short, reduce **Extra depth**.

The AGV first goes to A if necessary. One transfer is a PICK at one row and a PLACE at the next row.
The next PICK starts at that row. The row after the last row is A.
One Arm covers all transfers and trips. With the extra trip, the empty arm stays in the travel pose.
The AGV stops at the selected station, then returns and stops at the last PLACE station.
PICK reads the tag again. After the final PLACE the AGV stays there. The IPC disarms and releases control.
After an interruption, **Continue** uses the saved row and trip direction, even if you change the setup.
Check the step and transfer count above the setup. Check the item.
The page gives the station of the last gripper reply when the job record has it.
Open **Job details** for the last gripper reply and the job number.
Tight and Open cannot prove grip or release.
Closing the browser does not stop the loop. After you sign in, you can open Pick/place to see the same job.
If a reply is missing, check the job ID. Do not repeat the request.
If the Arm reply is missing, the console requests priority Stop.
If the submission reply is missing, the console checks the job ID with the IPC.
If the console cannot verify job acceptance, it requests priority Stop.

Use **AGV and arm Stop (software)** or Escape. Check both device records. **IPC tried to stop motion** does not confirm Stop.
Press **Details** below Stop to see the AGV reports and the current job number.
Press **Details** again to close the reports. Stop stays in reach.
**Control and Arm** shows the client that has control. **Page approval on** means you switched on **Arm** for Pick/place.
The IPC can release control while this switch stays on.
Read the reply beside **Arm**. **Armed** gives approval. **Pause** can still prevent a move.
If control changes, check the new name in **Control and Arm**.
Use **Disarm** to remove approval. Use **Stop** to stop a job.
With Dev mode off, check the plan in the right column. Enter your name.
Press **Confirm and Arm** to start the work shown. Press **Cancel** to return to the setup.
Read the cause below **Stop**. **Operator Stop** means a person requested Stop.
If the console sends Stop by itself, it gives the reason.
For example, “No Arm reply from the IPC in 5 s. The Dev console sent Stop.”
The same reason appears in **Locks** on the IPC and in the IPC Stop log.
**Stop auto-confirm** shows the IPC setting. The last automatic confirmation can refer to an earlier Stop.
Wait for confirmation of the current Stop. Complete any check that the IPC requires.
To save the pose, open **Config**. Select **Travel pose** and **Overview**.
Select the saved teaching for this arm. Wait until all jobs end.
Set the pose on the pendant in Local mode. Set the pendant to Remote.
Press **Read joints**. Check the six angles in radians. Press **Save travel pose** to replace the saved pose.
Reading and saving the angles do not move the arm.

For PICK and PLACE, read the swing check beside the boxes. Arm checks the same swings at the taught grip point.
If a swing is blocked, read the tank, direction and part names. The message tells how far to lower the travel pose, if that helps.
The camera can shift the grip point. The job checks the path again.

If the way back fails after PICK, the arm holds the item above the tank.
Use the pendant to move to a place with more space. Read and save the new travel pose as above.
Select **Single PLACE** and the destination teaching. Check the item height and use **Arm** for the new job.
**Continue** would repeat the interrupted PICK. It also refuses a changed travel pose.

After an interruption, check the item. If necessary, set **Arm** and press **Move to travel pose**.
The arm can lift straight up first. This move does not need Release Pause.
The IPC uses the same saved travel pose for Pick/place and AGV travel. A failed save leaves the old pose in use.
The arm uses the saved height with the item after PICK or before PLACE releases the item.
After a PLACE Open reply it uses the empty height. If the state is unclear, it uses the height with the item.
Continue uses the saved heights even if you change the fields.
After a stopped PICK with a Loose reply, it closes Tight at the normal PICK closing height, then finishes the lift.
If already at or above that height, it closes first. A later gripper command by hand stays in effect.
To let the item go or to hold it, set **Arm** and press **Open gripper** or **Close gripper**. The arm does not move. Hold the item before you open the gripper.
The AGV must stand at a station. Travel uses the tank at this station if it has a teaching.
At a station without a tank, the selected teaching supplies the tool settings. No other tank appears in the path.
The displayed gripper reply comes from a completed step. A failed PICK can still have closed the gripper.
If the gripper may hold the item, check it. Hold the item and press **Open gripper** before **Continue**.
Or use **Single PLACE** to put the item down.
A successful return to the travel pose keeps **Continue** available. The gripper buttons also keep an interrupted PICK available.
If the IPC accepted any other later job, check the new setup. Press **Start** for a new loop.
For interrupted work, select the same tab. Check the saved step, station and boxes beside **Continue**.
**Continue** uses the saved job. Changes at the top of the page apply to a new job.
In Dev mode, turn on **Arm** and select **Continue**. With Dev mode off, select **Continue** and use **Confirm and Arm**.
The IPC starts the interrupted step again with the same inputs and a new job ID.
After a restart, the console checks the saved job ID, owner and transfer count against the IPC record.
The IPC checks all inputs again for Continue. The console does not save Arm approval or start the loop automatically.
The transfer count stays in the form when you change pages. Check any station errors before you select the projects.

## AGV and arm Stop

Select **AGV and arm Stop (software)** or press Escape.
On each page, each press of Escape requests AGV and arm Stop through the priority IPC link.
Escape cancels the review of earlier AGV controls. It works during an active job and before the first status reply.
After login, Escape also requests Stop for each active station target and the configured transfer service.
The station Stop controls stay in the Stop panel when you change tabs.
Select the Stop button for an active job to send Stop for that job.

The Stop panel keeps the current request and its warning when you change tabs.
You can request priority Stop again while you wait for a reply.
Only confirmation for the current request ID can clear the warning. An earlier reply cannot confirm a new Stop request.

You can request AGV and arm Stop before you sign in and after access ends.
If the Stop reply gives no confirmation, use the physical e-stops if necessary.
Check the AGV and the robot before further work.

The console accepts the screen's check for the same Stop.
Station 1 recovery cannot confirm a robot Stop. Look at the AGV and the UR10e separately.
If you cannot see that both are stationary, keep the system disarmed and leave the Stop open.

- On the enrolled console in either mode, select **Unblock** below Stop or in **Operator check**.
  One press can confirm the Stop and close the check and old records. The console retries if the IPC is busy. It does not Arm or move the AGV.
  If Unblock was refused, the refusal clears when the IPC confirms that Stop.
- On the IPC screen, read which devices to check. Hold **Unblock** for one second. The screen can ask about the arm when the IPC has idle feedback.

Check the reply. Follow the station instructions. A new Stop needs its own review.
A previous AGV confirmation cannot supply robot proof.

The console saves unconfirmed Stop receipts. It checks the original
request again after a restart. A later Stop can have a different ID.
The console can close an old receipt if the IPC has no record for its ID.
The receipt must come from an earlier executor start. The IPC must be disarmed with position confirmed.
No Stop can be pending or unconfirmed. Recovery must be complete.
This closes the warning. It does not prove the original Stop.
If **Stop unconfirmed** stays on the page, check the original request
and the IPC status. If the console reports a file error, check the storage on the laptop.
Do not change the saved receipts. Position loss can keep the warning active
after staff confirm Stop.

The AGV page shows the cause when the link is lost. The recovery notice
shows the recovery time for 30 seconds.

During supervised Dev testing, **Clear Stop** is available to a signed-in
browser after fresh AGV feedback confirms the current Stop. Use it while
the AGV is idle, disarmed, and stopped at zero speed. The IPC checks the
current Stop and clears its latch without sending an AGV command. The console
requires a compatible IPC operator snapshot. Dev mode enables
**Clear Stop** and **Reset AGV link**. The old environment flag cannot enable these actions.
When the AGV reports Stop, check its e-stop and rear bumper. The flag alone
does not identify which control stopped the AGV. Follow the IPC instructions.
If the console tells you to switch the AGV off and on, follow the site procedure.

The Dev console shows **Position lost** while the IPC reports the latch.
The banner includes the station if the Stop receipt gives one. Follow the
homing steps on the IPC status screen.

## Control during a list

Leave Arm off and finish any console job to let the on-site client take control.
Beside Stop, check the client name, transfer number and whether the client is waiting.
Arm time shows minutes for a list. It shows seconds for the last two minutes.
At zero the current transfer can finish. The client cannot start another one.
The client times each dip. **Stop** ends the list. Use **Unblock** after both devices stop.
The console gets its session back when the list ends.

With the IPC setting `production.tank_permit` set to `"arm"`, Arm for an AGV trip also confirms
**tanks clear, equipment off**. Check this for the whole run. Normal mode still needs
a fresh travel pose, enough battery and a safe robot.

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

In Dev mode, the IPC can accept a known position when it shows **Position lost**. **Reported station** gives the AGV reading.

1. Check that the AGV is at station 1.
2. Switch off **Arm**. If robot control is active, open **AGV**. Press **Release robot control**.
   The AGV page can keep control.
3. Wait for two current reports from the same AGV after the last Stop.
4. In the Dev console, open **AGV** and select **Overview**. Press **AGV is at station 1**. On the IPC screen, hold that button for 1 second instead.
5. If the button does not appear, read **Station 1 without a search**.
   This message applies only to the check at station 1. For a search, use the five steps on the IPC screen.

If Stop is latched, the IPC checks that Stop is confirmed.
It checks that no job, manual move or station call is active.
The laser must be clear. The UR10e must have no safety fault.
Both reports must show station 1, arrival, a stop, zero speed and no fault.
The IPC records the position without an AGV command. The next move still requires Arm and the usual travel pose checks.

### Review IPC locks

Sign in with Dev mode on. Open **Stations & move**.
Read the cause and the action beside each lock.
Open **Lock details** for the first observation time and the lock code.
The first observation time can change after a restart or page reload.
Select **Copy details** to copy the list and up to 20 related IPC events.
After an IPC restart, check the saved result for homing, Stop confirmation or Clear Stop.
An attempt alone does not confirm a reset. Check the current status.
An active hand remote trip shows the target station until the trip ends.
If the browser blocks the clipboard, check clipboard access.

1. Wait for all jobs and robot steps to finish. Check that the robot program has stopped.
2. Check the AGV and the UR10e separately. Make sure that both devices are stationary.
3. Read the cause and the remedy of the entry. Then select its action. In Dev mode, the IPC does most resets immediately.
4. For an unconfirmed Stop, press **Check Stop** in the list. Check both devices again.
   Press **Confirm both devices stopped** or **Cancel**.
5. Check the current status. If the request fails, read the list again before another request.

A Stop confirmation records your observation of both devices. It does not release the Stop.
A homing reset discards the old arrival. Follow the IPC instructions for the next search.
An operator review aborts the specified work. Control takeback releases the module lease.

**Release Pause** can start motion. Keep a person at the e-stop.
In Dev mode the right column can show **Release Pause** with the target station.
Check the target and the path. Check the arm. Press **Release Pause** once.
The button requests control if necessary. The AGV can drive to the target or return to station 1.
If the button is absent, open **AGV**. Select **Stations & move**. Check the target and the available controls.
The separate **Release Pause** in the list of checks uses the steps below.
On Pick/place, Teaching and Calibration, read the cause beside Stop while the Stop is unconfirmed.
For a UR10e protective or emergency stop, check the pendant. Unblock cannot clear a UR10e safety fault.
A reset cannot remove an e-stop, obstacle or laser condition.

After a Stop during PICK, use **Unblock** for any open records.
If the AGV is still at its target, check the station. In either mode, press
**Release Pause at station** followed by the station number beside Stop. The IPC sends Resume once,
checks that Pause cleared at the same marker and disarms. This keeps the interrupted
work available. No station call is needed.

In normal mode with the Arm tank check, read the target beside Stop. Check the path, travel pose,
tanks and equipment. Wait until the IPC finishes sending Pause.
Press **Release Pause** for the station shown. Wait for the IPC to disarm.

In Dev mode, check the target, path and arm. Release can allow one trip outside the travel pose. Use one of these controls.

- Below Stop, **Release Pause** claims control if needed, arms and sends Resume once.
- In the lock list on the AGV page, claim AGV control first. **Release Pause** opens a dialog. Select the move or **Cancel**.

Wait for the IPC to disarm. It does not retry Resume. After a green button press or e-stop, the AGV can drive to station 1 first.
If position is unknown, follow the homing instructions. At station 1, follow the instructions under **AGV recovery**.

For old Stop receipts, wait for the current Stop to finish. Disarm the AGV.
Select **Mark reviewed** to record current evidence for each unmatched receipt.
The IPC keeps the history. The review does not prove the original Stop.
Both actions require fresh reports from the stopped AGV and the stationary or disconnected UR10e.

### Check saved inputs

With a current Dev mode IPC Arm approval, open **Config**. Select **Travel pose**.
If the single jobs are available, select **Single PICK** or **Single PLACE**. Press **Check saved inputs**.
This check reads the saved offset. It needs no separate setup confirmation or local Arm. Motion still needs the usual checks and approvals.

In both modes, check the target before you select a station or **Resume**.
With current IPC data, either selection can start travel immediately.
Check the displayed location. Use **Unblock** on the Operator check card to close the records sent by the IPC.
With current status, wired speed, control takeback and battery override also use one selection.
Takeback disarms the AGV. The battery floor still applies. Link reset stays specific to Dev mode.
The signed requests for speed, takeback and reset identify the action as `Dev console`.
The IPC still checks access, control, equipment state and limits.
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

Open **Stations & move**. Read the instructions below the AGV status cards before each move.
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
After the search, hold **Confirm station 1** for 1 second on the IPC only if you saw the AGV stop there.
In Dev mode, you can [confirm station 1 without a search](#confirm-station-1-without-a-search) if the IPC permits it.

Station 17 on the double strip is a known AGV fault. It can occur after a search starts between stations 1 and 2.
Press the AGV e-stop. Push the AGV between stations 2 and 3. Clear the track. Release the e-stop.
The AGV drives to station 1. If it does not move, press the green button on the AGV.
If the AGV reports Pause or the fault occurs again, open **Power** on the IPC. Hold **Shut down IPC**.
When the IPC is off, switch the AGV off and on.
If the AGV is on the double strip after restart, you can confirm station 1 without a search.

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

### Check the AGV link

When **AGV link** shows **Late**, the IPC tries again. You do not need to press a button.
For a manual check, open **Connection** and press **Query status**.
On **Speed & settings**, use the range that the IPC shows. Check the current value with **Read speed**.
On **Bluetooth**, press **Connect**. Press **Read settings**.
Use the wired report for the station count. Open **More settings** for Bluetooth records and values.
Press **Disconnect** before you use the wired link.
On **Machine details & log**, open **More settings** under the checklist to record the initial AGV settings.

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

If you see **No power report**, check the IPC link.
Other AGV reports can still arrive. If a button gives no reply, check the UR10e and the IPC before you try again.

The card reads `GET /api/ur-power` while **Overview** is open. A button sends
`POST /api/ur-power` with `action`. Sign in before you use this route.

## Setup

1. Copy [the example profile](site-profile.example.json) to `site-profile.json`
   in the data directory.
2. Set the IPC address and the station and tank map for the installation.
3. Set the existing executor API port and the priority Stop port.
4. Keep the gateway key, operator key, and robot key in private files.
   Keep these files outside the data directory.
5. Use the pinned IPC certificate and the existing Dev console hostname.
6. Select **Sign in** before you send a control request.

Use `ANODIZING_EXECUTOR_PORT`, `ANODIZING_EXECUTOR_TOKEN_FILE`,
`ANODIZING_EXECUTOR_CERT_FILE`, and `ANODIZING_OPERATOR_KEY_FILE` with the
existing launch procedure. Use `ANODIZING_ROBOT_KEY_FILE` for managed robot
jobs. The gateway must accept that key for the `dev-console-robot` owner.

One month before the operator key expires for Arm, the console shows the
Hong Kong end time. Ask the administrator to renew the operator key on the IPC.
The installed date for this project should be 1 June 2027 at 00:00 Hong Kong time.
After the end time, you can still check status, Stop and Unblock. You need a
current Arm approval to move. Browser enrollment keeps its own session time.

On **Stations & move**, **No end date for wired travel** means the IPC has
no travel deadline. A timed setting shows its local end time. Check the IPC
service setting if the period has ended. The battery check still applies.

The AGV page shows who has control and the Arm state.
For a managed robot job, press **Select robot control** if the button is available.
Check the station. Press **Confirm and Arm**. The IPC checks the owner, lease, station and Stop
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
For a saved RealSense camera, select the saved frame rate. The IPC ignores
manual exposure and gain for this camera in Plan and collection.

For local console presets, add a `cameras` object to `calibration` in `site-profile.json`.
Use `basler` and `hikrobot` as the keys. Set `camera_provider` to the key in
each entry. Set `serial`, `intrinsics` and `camera_fps` for each camera.
Use a path relative to the data directory for `intrinsics`.
You can also set `camera_exposure_us` and `camera_gain_db`.
Keep the board, session and robot address in `calibration`.
Without `cameras`, the page uses the single camera settings in `calibration`.

In **Setup**, a saved camera sets the camera fields and the mount.
In **More settings**, a different **Camera type** loads its preset. The preset changes only the camera fields.
**Load IPC calibration profile** keeps the mount and camera type. It can change the camera, board and boxes.
Check the selections again. For RealSense, the IPC supplies the exposure and gain.
Check the mount, serial number and **Lens settings** before capture.
Direct gateway stages use the IPC defaults.
In **Results**, press **Continue to Teaching**. **Use result in Teaching** opens the same page.

### Teaching

1. Select **New teaching**. The page selects the tank at the present AGV station. Change **Tank** if necessary.
2. Select **Printed picking board**. Select **Calibration result**. Check the camera name.
3. Stop the arm and the AGV. Select **Capture marker**. The page checks changed settings by itself.
4. Use the pendant to put the gripper at the PICK position. Stop the arm. Press **Read TCP and save PICK**.
5. Press **Continue to Pick/place**. The top button and the button below the position do the same work.

Use **Evidence** for the job number. To check a missing reply, open **Teaching details**.
Press **Inspect without resuming**. Use **More settings** under an image for the camera number.

To correct the tank, select the name in **Saved teaching**.
If **Save location** needs the saved copy, open **More settings**. Press **Open saved project**.
Select the tank. Press **Save location**.
For a single ArUco marker, open **More settings**. Change **Marker type**.

Keep Teaching visible during a joint motion. If the console receives no
Teaching heartbeat for two seconds, it requests Stop.

To edit a box, open **Config**. Select **Boxes**. The editor uses your access in the current browser tab.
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
6. Check that station data requires login. Sign in once. Check read-only status and each station tab.
   Check the model, a saved image and a saved file. Do not request motion.
   If a check fails, use the rollback procedure.
   Before supervised operation, check that Stop works on each page.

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

## Config and Limits

Open **Config**. Select **Limits**. The IPC shows these settings in Dev mode only.
If the IPC is armed, press **Disarm** before you edit a limit.
Check the range beside the field. Change the value. Press **Save**.
**Use the defaults** saves all the default limits immediately.

During a trip the AGV waits for an obstacle. Stay clear.
The AGV can continue when the path is clear.
If the wait reaches the limit, the IPC sends Stop.
The physical e-stops and UR10e safety functions still apply.

## IPC Calibration stages

Use the shared `pickplace` client on the Dev server Python path.
Set `ANODIZING_STAGE_CLIENT` to a local JSON file outside Git.
Include `host`, `port`, `stop_port`, `key_file` and, if necessary, `ca_file`.
Use a separate module key with the `jobs` and `read` scopes.
Keep the existing station tunnel and priority Stop connection.
Check the selected IPC project and camera settings before you start.

Sign in. Open **IPC Calibration stages** on Calibration or Teaching.
If the stage service is unavailable, you cannot start a stage. If a reply is missing, select **Check job**. The console keeps the request ID until it gets the result or a refusal before submission.
Keep Arm off. Select a stage and select **Start stage**.
Keep this browser open during the review.

1. Use **Camera preview** to check the focus and markers.
2. Use **Check board** to check the pose and rejection reasons. Repeat a rejected capture.
3. For **Capture reference**, check the selected Tool box and the grip point. Keep the full marker in view.
   Check the reference image. A new reference requires a new pick.
4. Use the pendant for positioning. Stop at the lower endpoint.
   For **Teach PICK**, confirm that the marker and object stayed in position.
   Check the TCP before you select **Save PICK**. Keep the arm stationary.
5. For **Locate marker**, put the marker in view again. Check the image and the exported poses.
6. For **Save location**, check the station and tank. Check the project hash in **More settings**.

For hand-eye planning, select **Plan views** after the board check.
Stop the robot program first. RTDE control can interrupt a program.
Review and save the boxes on the Calibration page.
You can select **Rename** immediately after **Save**. The page gets the saved file version first.
Check that the IPC profile uses this scene and the reviewed factory model.
Confirm the four setup checks. Select **Start stage**.
Check the image and the angles. Open **More settings · Stage result**. Check the collision scope and the planned views.
The `supervised_self` scope excludes external objects.
Select **Review complete** or **Cancel**. Review does not start collection.
Stop or loss of control cancels review. An active dry run can finish.

If a response is lost, select **Check job**. Do not start a second job.
Cancel cannot undo a native capture or an export. Only **Collect views** can move the arm.
With the body camera, check the board on the flange. Check that the AGV cannot move.
Press **Start stage**. Press **Arm for this job** to start motion or **Cancel** to close the request.

## Drafts and holds in both modes

When you change pages, the console keeps the rows, the trip and the draft limits.
It reads the project list again and checks the selections and limits before use.
If the read fails, check the station link. Select **Retry**.
Check the transfer count. In Dev mode, the next **Start** can use the same page Arm for 10 minutes.
With Dev mode off, confirm Arm for each loop.

On **Overview**, check the number beside **Console locks** or **IPC locks**.
Press this button to open **Stations & move**. Read the cause and the action for each lock.
Open **Lock details** for the time and the technical report.
On the IPC screen, open **Locks**. Each line gives the type of lock and the next check.
The Dev list gives the same instructions for IPC locks.
If the IPC cannot save a job, check the IPC storage and the saved job records. Operator check cannot clear this fault.
**Hard** requires physical action, a restart or independent evidence.
**Soft** can require confirmation. A count of zero does not give permission to move.

Keep the console service connected. Keep Arm off. Check both devices at the AGV.
At the IPC screen, read the check beside **Unblock**. Hold **Unblock** for 1 second after the applicable checks.

- For a visit, check the station. **Unblock** ends the visit.
- For a hold, check the station and the equipment. Check that the AGV and the arm are still.
- For a job, check the item and its location. **Unblock** can end the job.
- If the console already closed the Stop, the screen can show “Stop confirmed. No action needed.”
- In Dev mode, select **Discard arrival** only for a failed home arrival. The position stays unknown.
  For a new supervised search, follow the steps on the IPC screen.
  Hold **Confirm station 1** for 1 second only if you saw the AGV stop there.

The IPC screen needs no Dev key. With Dev mode off, the usual operator checks apply.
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
For individual steps, open **Plan and collect**.
**Inspect automatic plan** checks the plan without a move. **Start automatic collection** moves the arm.
For manual views on the standalone page, press **Collect with pendant**.
On **Verify**, select a **Result** at the top. Open **More settings** to check the verification folder.
Press **Collect new views** for manual verification. **Replay views** moves the arm if available.
Press **Verify session** to check a separate set of views.
The direct gateway **collect** stage uses the IPC body profile.
Stop or loss of control cancels collection. Use standalone Calibration for manual capture.
Fit the session. Use new pendant views for verification.
Keep the IPC disarmed for the stage jobs. Enter the active gripper TCP in Teaching.
Use Reference, Teach and Locate for one stationary ChArUco pick target.
Save location changes the project only. Use the station builder to prepare a bundle.

### Cameras for Pick/place

Use Teaching to save the station and tank after you teach the pick target.
**Continue to Pick/place** selects that project for a single PICK. A page
reload keeps the project and PICK in this browser, even before the first edit.
For a body camera only, keep **Use the arm camera after the body camera** clear.
The console shows the saved camera plan. Its IPC stage cannot save the arm reference.
For two cameras, select this check box and an arm reference without a station or tank.
Use the same board, manifest and robot. Select **Save location** after each new capture.
Read the camera sequence for each teaching in Pick/place and the loop. Keep the AGV parked for each capture.
Start at the source with the robot at the travel pose. Use the existing Arm control once.
An arm camera station keeps its saved observation pose. A body camera station reads the board first.
If the arm camera is also in use, the robot moves to the calculated view for one more capture.
A camera error stops the job. Check the item and the job error before recovery.

### Camera checks after a failed job

Read the message for the job. Check the cable and the camera power if the page reports no image.
Open **More settings** below the message to read the full reply.
If more than one camera matches, select **Calibration**. Select **Setup**.
Select the saved camera. Open **More settings** in **Setup**.
Check **Camera serial number** against the number on the camera.
Check **Lens settings** for that camera.
