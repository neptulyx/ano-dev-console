# Anodizing Dev console

Use the Dev console to check AGV status, view battery history, and use the AGV
Bluetooth tools. The AGV page sends station calls and software Stop to the IPC.
The IPC executes the hardware jobs.

The calibration submodule supplies the Calibration, Teaching, and Pick/place
pages. The Dev console serves these pages on the same port as the AGV page.

## Start the console

1. Initialize the pinned submodule.

   ```sh
   git submodule update --init calibration
   ```

2. Start the console with Python 3.11 or later.

   ```sh
   ./start-ui.sh --no-browser
   ```

3. On the local computer, open port 8870 at `/dev/`. Select a page.

Without a gateway, the console shows the IPC as unavailable. You can still use
the calibration pages for local simulation.

See the [Dev console manual](docs/MANUAL.md) for setup and tests.
See the [split record](docs/SPLIT.md) for the file destinations and the Katana
deployment requirements.

The other repositories are ur10e-vision-calibration-full and the IPC executor
repo.
