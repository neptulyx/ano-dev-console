# Anodizing Dev console

Use the Dev console to check AGV status, view battery history, and use the AGV
Bluetooth tools. The AGV page sends station calls and software Stop to the IPC.
The IPC executes the hardware jobs.

The calibration submodule supplies the Calibration, Teaching, and Pick/place
pages. The console builds these pages as tabs. Enroll the browser to open them.
The station proxy sends their requests to the IPC through `ANODIZING_STATION3_SOCKET`.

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

Without a gateway, the console shows the IPC as unavailable. For local simulation,
use the standalone calibration service.

See the [Dev console manual](docs/MANUAL.md) for setup and tests.

The other repositories are ur10e-vision-calibration-full and the IPC executor
repo.
