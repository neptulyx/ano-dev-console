# Dev console split

This split starts at commit `2ca27b5`. The Dev console keeps the AGV page,
Katana Bluetooth tools, AGV status and battery history, and the IPC client.
It also keeps the station and tank map and the site profile.

| Part | Destination |
| --- | --- |
| Native calibration, camera, Teaching, and Pick/place code in `src/anodizing-modules/app` | Calibration repo. The pinned submodule supplies the native code and tests. |
| Calibration, Teaching, and Pick/place Vue pages and tests | Calibration repo. The console loads its built pages. |
| Old calibration HTML and JavaScript in `app/anodizing_web/web` | Deleted as unused. The three page URLs open the pages from the submodule. |
| Camera boards, geometry, model assets, data, and vendor packages in `src/anodizing-modules/{data,vendor}` | Calibration repo. |
| Camera tools in `tools/`, Basler checks in `review/`, and vendor records in `provenance/` | Calibration repo. |
| Robot step tests in `review/` | Deleted as unused. These tests checked robot step controls. |
| Station-visit example in `examples/` | Deleted as unused. The example used a fake IPC executor. |
| Executor service, wired AGV and RTDE execution, job gateway, module keys, and priority Stop listener | IPC executor repo. The Dev console keeps the client and its reply checks. |
| IPC kiosk, tower light, battery collector, IPC startup tools, systemd files, and IPC tests | IPC executor repo. The AGV page keeps the charts and reads the history from the IPC. |
| IPC network setup, deployment guidance, job gateway reference, admin example, and `state/` instructions | IPC executor repo. |
| Anodizing programme, Line, Scene, robot step controls, and Recorder views | Deleted as unused in the Dev console. The station and tank map and the AGV page record remain. |
| Integrated builds, package metadata, old test runners, review notes, and verification skill | Deleted as unused. This repository has its own console tests and file manifest. |
| Global process stop script and old tunnel and probe tools | Deleted as unused. Use Ctrl-C to stop a local console. |

## Load the submodule

Git pins `calibration/` to `5564a75cdbbd471b77534ac4de90c999fc9d25cd`.
The console uses the submodule server and its `ModuleAdapter` interface.
The submodule serves `/calibration`, `/teaching`, and `/pick-place`.
Both bundles use the existing `/dev/assets/` path and their own asset lists.
The launcher uses the submodule packages and copies its boards if needed.
This pin includes boards for tanks 01 to 16.

The gateway adapter uses the existing IPC job routes for managed requests.
It uses the priority IPC Stop client for all three module Stop routes.
The AGV page uses the same priority path. The console checks the Stop
receipt before it reports confirmation.

Escape uses the gateway Stop control on all three module pages. The Stop
request cancels the review of earlier AGV controls. The Stop button for an
active job still uses the job Stop route. Only the latest gateway Stop reply
can change the gateway Stop message. An unconfirmed reply shows a warning.
The gateway adapter uses browser heartbeats to supervise Teaching joint motion.
After two seconds without a heartbeat, the console requests priority Stop.
It stops renewal of the IPC lease for that motion.
The console applies installation defaults for Calibration and Teaching. It
adds the tank controls to the Teaching capture. It checks IPC job evidence
against the current station, boot, lease, and Stop generation for descent.

The console permits local simulation. Managed jobs and their authority
remain on the IPC. Make the IPC job artifacts available in the console data
directory when a page needs to read a result file. The calibration server
checks the file paths and saved hashes.

## Later Katana deployment

Use the existing Katana console port 8880, hostname, and deployment procedure.
Initialize the pinned submodule before you start the console.
Use the existing site profile, private keys, and pinned IPC certificate.
Deploy the gateway and its priority Stop listener from the IPC executor repo.
Check Stop on the AGV page and the three calibration pages before supervised
operation.

## Verification

The console tests use fake clients or an offline service. The UI tests cover
the AGV controls and the Stop request. The integration tests load the pinned
pages and check Stop before enrollment. Physical operation requires separate
verification.

In round 1, the console passed 60 Python tests and 168 UI tests. The pinned
calibration adapter passed 10 tests. The AGV bundle built. The launcher
opened the AGV page and all three module pages on a separate local port.

Round 2 checks cover Escape before status, unconfirmed Stop replies,
AGV link notices, simulated browser enrollment, and managed job replies.
They also check installation defaults and reject a Teaching path outside
the data directory.
The console passed 65 Python tests and 173 UI tests. The AGV bundle built.

Round 3 checks cover Escape during an active job, robot owner selection and
release, and Teaching tank selection. They also check that a new Stop or lease
prevents reuse of a saved alignment. The console passed 71 Python tests and
177 UI tests. Calibration passed 1,171 Python tests and 33 UI tests. The
calibration Python suites skipped 37 tests. Both UI bundles built. Headless
Firefox checked the tank controls and Escape with a fake IPC client. These
checks used no hardware.

Round 4 tests cover both Stop reply orders and loss of the Teaching heartbeat.
They also cover the tank selector and collision editor enrollment. The console
passed 73 Python tests and 183 UI tests. Calibration passed 1,171 Python tests
and 33 UI tests. The calibration Python suites skipped 37 tests. Both UI
bundles built. Headless Firefox checked navigation from Calibration to
Teaching and read a scene in the enrolled browser tab. All checks ran offline.

The root manifest covers the files tracked in this repository. Git checks
the submodule commit. The calibration repository has its own file manifest.
