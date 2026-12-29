# Operator UI IDs

Generated from `ui-ids.json` with `node generate-ui-ids.mjs`.

Open `/dev/?ui=ids` to label the visible controls and panels. Put the query before the route hash, for example `/dev/?ui=ids#/agv`.
Use the ID when requesting a UI change, for example “make `agv.stop` bigger”.
Select one item in a repeated control by its key, for example `[data-ui="agv.call.station"][data-ui-key="2"]`.
Some keys identify records or choices from the current data. OpenVue select options use `select.option` and the option value.

238 registered IDs.

| ID | Description | Source |
| --- | --- | --- |
| `agv.ackreset.cancel` | Cancel the AGV link reset review | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.ackreset.confirm` | Confirm the supervised AGV link reset | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.ackreset.operator` | Enter the operator name for the link reset audit | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.ackreset.panel` | Supervised AGV link reset and risk note | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.ackreset.review` | Review the dev-only AGV link reset | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.arm.attestation` | Review Arm confirmation for the current module | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.arm.cancel` | Cancel the reviewed Arm confirmation | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.arm.confirm` | Confirm and Arm the reviewed module | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.arm.enroll` | Open Sign in for Arm | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.arm.operator` | Enter the operator name for the Arm record | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.arm.station` | Enter the station number for Arm. | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.battery.history` | AGV battery history and estimated runtime | [AgvPage.vue](AgvPage.vue) |
| `agv.beep` | Mute or unmute the tower beep | [AgvPage.vue](AgvPage.vue) |
| `agv.bluetooth.cancel` | Cancel the reviewed change | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.clearresult` | Show the before and after route counts | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.confirm` | Confirm a reviewed setting write, undo or route clear | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.connect` | Scan for and connect to the configured AGV | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.disconnect` | Disconnect the Bluetooth maintenance session | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.field` | Choose a supported setting | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.page` | Bluetooth maintenance page | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.read` | Read Bluetooth controller words, route counts and station records | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.record` | A raw station record from the controller | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.records` | Read-only station records by direction | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.recordstoggle` | Show or hide the station records | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.recover` | Confirm at the e-stop and verify the Bluetooth speed against wired readings | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.recovery` | Verify the retained Bluetooth speed maintenance result | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.recovery.operator` | Enter the operator name for the Bluetooth recovery audit | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.review` | Show the settings values or route counts for confirmation | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.reviewclear` | Review the current route before clearing | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.reviewundo` | Review restoring the previous setting value | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.reviewwrite` | Review the old and new values before writing | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.route.table` | Stored Bluetooth route table | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.row` | A field in the Bluetooth settings map | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.settings.table` | Bluetooth settings and controller words table | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.stored.route` | Station records on the Bluetooth link | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.tab` | Open the Bluetooth maintenance tab | [AgvPage.vue](AgvPage.vue) |
| `agv.bluetooth.tabs` | AGV control and Bluetooth tab navigation | [AgvPage.vue](AgvPage.vue) |
| `agv.bluetooth.value` | Enter the new setting value | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.values` | Show the Bluetooth records and values | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.wired.route` | Station numbers on the wired link | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.bluetooth.wiredtab` | Open the RS485 control tab | [AgvPage.vue](AgvPage.vue) |
| `agv.bluetooth.write` | Review changes to one Bluetooth setting | [AgvBluetooth.vue](AgvBluetooth.vue) |
| `agv.call.attestation` | Review the station and confirm e-stop, folded arm, clear path and clear tank equipment | [AgvPage.vue](AgvPage.vue) |
| `agv.call.cancel` | Close the station confirmation without calling | [AgvPage.vue](AgvPage.vue) |
| `agv.call.confirm` | Confirm the attestation and call the selected station | [AgvPage.vue](AgvPage.vue) |
| `agv.call.grid` | Station call grid | [AgvPage.vue](AgvPage.vue) |
| `agv.call.number` | Manual station number | [AgvPage.vue](AgvPage.vue) |
| `agv.call.panel` | Station and parking calls | [AgvPage.vue](AgvPage.vue) |
| `agv.call.parking` | Call the configured parking station | [AgvPage.vue](AgvPage.vue) |
| `agv.call.range.warning` | Route learning guidance | [AgvPage.vue](AgvPage.vue) |
| `agv.call.reason` | Shared reason station calls are disabled | [AgvPage.vue](AgvPage.vue) |
| `agv.call.remote` | Review one hand remote trip | [AgvPage.vue](AgvPage.vue) |
| `agv.call.resume` | Resume to the saved target | [AgvPage.vue](AgvPage.vue) |
| `agv.call.station` | Station call button keyed by station number | [AgvPage.vue](AgvPage.vue) |
| `agv.call.submit` | Call station | [AgvPage.vue](AgvPage.vue) |
| `agv.call.window` | Supervised travel deadline and draft battery floor | [AgvPage.vue](AgvPage.vue) |
| `agv.check.abort` | End the station visit or confirm a safe hold after physically checking | [AgvPage.vue](AgvPage.vue) |
| `agv.check.back` | Return to the location choices without ending the visit | [AgvPage.vue](AgvPage.vue) |
| `agv.check.location` | Review the location supported by the fresh AGV feedback | [AgvPage.vue](AgvPage.vue) |
| `agv.check.panel` | Review an uncertain station visit | [AgvPage.vue](AgvPage.vue) |
| `agv.check.review` | Review the physical observation before ending the visit | [AgvPage.vue](AgvPage.vue) |
| `agv.check.success` | Completed physical check and pause guidance | [AgvPage.vue](AgvPage.vue) |
| `agv.controls.panel` | Connection and commands | [AgvPage.vue](AgvPage.vue) |
| `agv.holds.cancel` | Cancel the reset | [AgvPage.vue](AgvPage.vue) |
| `agv.holds.confirm` | Confirm the reset | [AgvPage.vue](AgvPage.vue) |
| `agv.holds.copy` | Copy IPC details | [AgvPage.vue](AgvPage.vue) |
| `agv.holds.open` | Show holds on Stations | [AgvPage.vue](AgvPage.vue) |
| `agv.holds.reset` | Review the reset | [AgvPage.vue](AgvPage.vue) |
| `agv.job.info` | Show the current job number | [AgvPage.vue](AgvPage.vue) |
| `agv.jobs.item` | Origin, job ID and status for one IPC job | [AgvPage.vue](AgvPage.vue) |
| `agv.jobs.recent` | Recent IPC client jobs | [AgvPage.vue](AgvPage.vue) |
| `agv.jobs.toggle` | Show recent IPC client jobs | [AgvPage.vue](AgvPage.vue) |
| `agv.limits.default` | Use the default limits | [StopLimits.vue](StopLimits.vue) |
| `agv.limits.panel` | Stop limits that a person can change in Dev mode | [StopLimits.vue](StopLimits.vue) |
| `agv.limits.save` | Save the changed Stop limits | [StopLimits.vue](StopLimits.vue) |
| `agv.limits.value` | One Stop limit | [StopLimits.vue](StopLimits.vue) |
| `agv.link.address` | Link address | [AgvPage.vue](AgvPage.vue) |
| `agv.link.channel` | Link channel | [AgvPage.vue](AgvPage.vue) |
| `agv.link.connect` | Connect | [StopBar.vue](StopBar.vue) |
| `agv.link.disconnect` | Disconnect | [StopBar.vue](StopBar.vue) |
| `agv.link.info` | Show the AGV link readings | [AgvPage.vue](AgvPage.vue) |
| `agv.link.panel` | Link panel | [AgvPage.vue](AgvPage.vue) |
| `agv.link.port` | Link port | [AgvPage.vue](AgvPage.vue) |
| `agv.link.ports.refresh` | Refresh ports | [AgvPage.vue](AgvPage.vue) |
| `agv.link.settings` | Link settings | [AgvPage.vue](AgvPage.vue) |
| `agv.link.settings.toggle` | Link settings | [AgvPage.vue](AgvPage.vue) |
| `agv.link.silence` | Link silence | [AgvPage.vue](AgvPage.vue) |
| `agv.link.simulator.stations` | Simulator learned-station count | [AgvPage.vue](AgvPage.vue) |
| `agv.link.sound` | Link sound | [AgvPage.vue](AgvPage.vue) |
| `agv.link.transport` | Link transport | [AgvPage.vue](AgvPage.vue) |
| `agv.lock.info` | Show technical details for each lock | [AgvPage.vue](AgvPage.vue) |
| `agv.lowbattery.cancel` | Cancel the active low-battery override | [StopBar.vue](StopBar.vue) |
| `agv.lowbattery.confirm` | Enable the reviewed low-battery override | [StopBar.vue](StopBar.vue) |
| `agv.lowbattery.confirmation` | Show battery, floor, and override duration | [StopBar.vue](StopBar.vue) |
| `agv.lowbattery.dismiss` | Close the low-battery override confirmation | [StopBar.vue](StopBar.vue) |
| `agv.lowbattery.enable` | Review a low-battery override | [StopBar.vue](StopBar.vue) |
| `agv.lowbattery.tag` | Show the remaining low-battery override time | [StopBar.vue](StopBar.vue) |
| `agv.movement.arm` | Switch between Arm and Disarm for manual AGV moves | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.movement.command` | Movement command | [AgvPage.vue](AgvPage.vue) |
| `agv.movement.extra` | Additional AGV movement commands | [AgvPage.vue](AgvPage.vue) |
| `agv.movement.extra.command` | One additional AGV command | [AgvPage.vue](AgvPage.vue) |
| `agv.movement.extra.toggle` | More commands | [AgvPage.vue](AgvPage.vue) |
| `agv.movement.panel` | Movement panel | [AgvPage.vue](AgvPage.vue) |
| `agv.owner.manual` | Select AGV page | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.owner.panel` | Show which client has control and which client has Arm | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.owner.release` | Release control of the AGV | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.owner.robot` | Select robot control. | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.owner.robot.release` | Release robot control. | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.owner.takeback` | Review taking control back from the current module | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.owner.takebackcancel` | Cancel the module takeback | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.owner.takebackconfirm` | Confirm taking back control and disarming | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.owner.takebackoperator` | Enter the operator name for the takeback record | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.page` | AGV commissioning workspace | [AgvPage.vue](AgvPage.vue) |
| `agv.pause` | AGV Pause (station-call mode) | [StopBar.vue](StopBar.vue) |
| `agv.power` | UR10e and IPC power | [PowerCard.vue](PowerCard.vue) |
| `agv.power.cancel` | Cancel the power review | [PowerCard.vue](PowerCard.vue) |
| `agv.power.confirm` | Confirm the power command | [PowerCard.vue](PowerCard.vue) |
| `agv.power.ipc` | Shut down the IPC | [PowerCard.vue](PowerCard.vue) |
| `agv.power.review` | Power command review | [PowerCard.vue](PowerCard.vue) |
| `agv.power.robot` | Change the UR10e power | [PowerCard.vue](PowerCard.vue) |
| `agv.raw.activity` | Recent developer commands | [AgvPage.vue](AgvPage.vue) |
| `agv.raw.activity.item` | A raw command result | [AgvPage.vue](AgvPage.vue) |
| `agv.raw.activity.toggle` | Expand recent developer commands | [AgvPage.vue](AgvPage.vue) |
| `agv.raw.settings` | Developer speed changes | [AgvPage.vue](AgvPage.vue) |
| `agv.raw.settings.item` | An IPC speed snapshot | [AgvPage.vue](AgvPage.vue) |
| `agv.raw.settings.toggle` | Expand developer speed changes | [AgvPage.vue](AgvPage.vue) |
| `agv.read.command` | Status or speed inquiry keyed by command | [AgvPage.vue](AgvPage.vue) |
| `agv.record.checklist` | Record checklist | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.checklist.notes` | Record checklist notes | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.checklist.result` | Record checklist result | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.checklist.row` | Record checklist row | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.checklist.toggle` | Record checklist toggle | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.commands` | Record commands | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.commands.row` | One command result | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.commands.table` | Record commands table | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.commands.toggle` | Recent command results | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.event.add` | Mark event | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.event.form` | Record event form | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.event.row` | Record event row | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.event.text` | Operator observation to add to the record | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.events` | Record events | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.export.json` | Download JSON record | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.export.markdown` | Download readable report | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.exports` | Record exports | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.frames` | Record frames | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.frames.row` | One transmitted or received frame | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.frames.table` | Record frames table | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.frames.toggle` | Raw TX/RX log | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.reset` | New test session | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.reset.accept` | Confirm a new test session | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.reset.cancel` | Cancel the new test session | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.reset.close` | Close the new-session dialog | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.reset.dialog` | Record reset dialog | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.settings` | Record settings | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.settings.field` | One confirmed as-found setting | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.settings.toggle` | Settings as found | [AgvRecord.vue](AgvRecord.vue) |
| `agv.record.workspace` | Record workspace | [AgvRecord.vue](AgvRecord.vue) |
| `agv.recovery` | IPC recovery and hand remote status | [AgvPage.vue](AgvPage.vue) |
| `agv.recovery.home` | Confirm that the AGV is at station 1 | [AgvPage.vue](AgvPage.vue) |
| `agv.recovery.step` | Station 1 recovery step | [AgvPage.vue](AgvPage.vue) |
| `agv.speed.cancel` | Cancel the reviewed wired speed change | [AgvPage.vue](AgvPage.vue) |
| `agv.speed.confirm` | Confirm the wired speed change at the e-stop | [AgvPage.vue](AgvPage.vue) |
| `agv.speed.input` | Speed input | [AgvPage.vue](AgvPage.vue) |
| `agv.speed.operator` | Enter the operator name for the speed confirmation | [AgvPage.vue](AgvPage.vue) |
| `agv.speed.preset` | Speed preset | [AgvPage.vue](AgvPage.vue) |
| `agv.speed.read` | Read the current wired speed register | [AgvPage.vue](AgvPage.vue) |
| `agv.speed.review` | Review the new wired speed setpoint | [AgvPage.vue](AgvPage.vue) |
| `agv.speed.set` | Set speed | [AgvPage.vue](AgvPage.vue) |
| `agv.status.detail.row` | Status detail row | [AgvPage.vue](AgvPage.vue) |
| `agv.status.details` | Status details | [AgvPage.vue](AgvPage.vue) |
| `agv.status.details.toggle` | Machine details | [AgvPage.vue](AgvPage.vue) |
| `agv.status.metric` | One glanceable AGV status metric | [AgvPage.vue](AgvPage.vue) |
| `agv.status.panel` | Reported AGV status | [AgvPage.vue](AgvPage.vue) |
| `agv.stop` | AGV Stop (software) | [StopBar.vue](StopBar.vue) |
| `agv.stop.clear` | Clear a confirmed IPC Stop in dev mode | [AgvOwnership.vue](AgvOwnership.vue) |
| `agv.stop.staff` | Review a visually observed AGV Stop | [AgvPage.vue](AgvPage.vue) |
| `agv.tabs.connection` | Connection tab | [AgvPage.vue](AgvPage.vue) |
| `agv.tabs.details` | Machine details and log tab | [AgvPage.vue](AgvPage.vue) |
| `agv.tabs.speed` | Speed and settings tab | [AgvPage.vue](AgvPage.vue) |
| `agv.tabs.stations` | Stations and move tab | [AgvPage.vue](AgvPage.vue) |
| `agv.visit.info` | Show the last station visit number | [AgvPage.vue](AgvPage.vue) |
| `config.tabs.boxes` | Open the Boxes tab | [App.vue](App.vue) |
| `config.tabs.limits` | Open the Limits tab | [App.vue](App.vue) |
| `config.tabs.list` | Select a Config tab | [App.vue](App.vue) |
| `config.tabs.pose` | Open the Travel pose tab | [App.vue](App.vue) |
| `layout.header` | Header | [layout/AppTopbar.vue](layout/AppTopbar.vue) |
| `layout.home` | Dev console | [layout/AppTopbar.vue](layout/AppTopbar.vue) |
| `layout.main` | Main | [layout/AppLayout.vue](layout/AppLayout.vue) |
| `layout.navigation.dismiss` | Dismiss a topbar navigation menu | [layout/AppTopbar.vue](layout/AppTopbar.vue) |
| `layout.navigation.toggle` | Toggle the narrow topbar menu | [layout/AppTopbar.vue](layout/AppTopbar.vue) |
| `layout.sidebar` | Topbar navigation links | [layout/AppTopbar.vue](layout/AppTopbar.vue) |
| `loop.action` | Select PICK and PLACE or a single step | [PickLoop.vue](PickLoop.vue) |
| `loop.arm` | Approves loop movement for this page in Dev mode. | [AgvOwnership.vue](AgvOwnership.vue) |
| `loop.contact` | Use force mode on the last descent | [PickLoop.vue](PickLoop.vue) |
| `loop.contact.input` | Force mode setting | [PickLoop.vue](PickLoop.vue) |
| `loop.continue` | Review the interrupted step | [AgvOwnership.vue](AgvOwnership.vue) |
| `loop.force` | Show the force at the tool | [PickLoop.vue](PickLoop.vue) |
| `loop.gripper` | Open or close the gripper. The arm does not move | [AgvOwnership.vue](AgvOwnership.vue) |
| `loop.height` | Set the distance from the grip point to the bottom of the item | [PickLoop.vue](PickLoop.vue) |
| `loop.input` | Loop setting | [PickLoop.vue](PickLoop.vue) |
| `loop.item` | Select the item box in the gripper | [PickLoop.vue](PickLoop.vue) |
| `loop.more` | Show the motion limits of the loop | [PickLoop.vue](PickLoop.vue) |
| `loop.panel` | Pick/place loop | [PickLoop.vue](PickLoop.vue) |
| `loop.retry` | Read the projects again | [PickLoop.vue](PickLoop.vue) |
| `loop.start` | Review the new loop | [AgvOwnership.vue](AgvOwnership.vue) |
| `loop.transfers` | Number of transfers | [PickLoop.vue](PickLoop.vue) |
| `loop.travel` | Move to travel pose | [AgvOwnership.vue](AgvOwnership.vue) |
| `nav.agv` | Open AGV commissioning | [layout/AppTopbar.vue](layout/AppTopbar.vue) |
| `nav.calibration` | Open Calibration | [layout/AppTopbar.vue](layout/AppTopbar.vue) |
| `nav.config` | Open the Config page | [layout/AppTopbar.vue](layout/AppTopbar.vue) |
| `nav.panel` | Modules | [layout/AppTopbar.vue](layout/AppTopbar.vue) |
| `nav.pick.place` | Open Pick/place | [layout/AppTopbar.vue](layout/AppTopbar.vue) |
| `nav.teaching` | Open Teaching | [layout/AppTopbar.vue](layout/AppTopbar.vue) |
| `operator.enroll` | Open browser key enrollment | [StopBar.vue](StopBar.vue) |
| `operator.readonly` | Read-only operator mode notice | [StopBar.vue](StopBar.vue) |
| `power.ur.info` | Show the UR10e mode and program state | [PowerCard.vue](PowerCard.vue) |
| `safety.controls.open` | Open AGV controls on a narrow screen | [StopBar.vue](StopBar.vue) |
| `safety.panel` | Urgent controls | [StopBar.vue](StopBar.vue) |
| `safety.pause.release` | Release Pause: the AGV drives on | [Unblock.vue](Unblock.vue) |
| `safety.status.toggle` | Show or hide the status details | [StopBar.vue](StopBar.vue) |
| `safety.unblock` | Close every record that needs no motion | [Unblock.vue](Unblock.vue) |
| `safety.unblock.panel` | Records that block the AGV | [Unblock.vue](Unblock.vue) |
| `select.option` | One option in an open OpenVue selection list | [main.js](main.js) |
| `stage.accept` | Accept the review | [Stage.vue](Stage.vue) |
| `stage.cancel` | Cancel the stage | [Stage.vue](Stage.vue) |
| `stage.check` | Check the job | [Stage.vue](Stage.vue) |
| `stage.fixed` | Confirm the marker and object positions | [Stage.vue](Stage.vue) |
| `stage.hash` | Enter the project hash | [Stage.vue](Stage.vue) |
| `stage.name` | Select a stage | [Stage.vue](Stage.vue) |
| `stage.panel` | Show the IPC stages | [Stage.vue](Stage.vue) |
| `stage.report` | Show the full job report | [Stage.vue](Stage.vue) |
| `stage.result` | Show the stage result | [Stage.vue](Stage.vue) |
| `stage.settings` | Show the saved project check value | [Stage.vue](Stage.vue) |
| `stage.setup` | Confirm a Plan setup check | [Stage.vue](Stage.vue) |
| `stage.start` | Start the stage | [Stage.vue](Stage.vue) |
| `stage.station` | Select the station | [Stage.vue](Stage.vue) |
| `stage.tank` | Select the tank tag | [Stage.vue](Stage.vue) |
| `stage.tcp` | Confirm the active TCP | [Stage.vue](Stage.vue) |
