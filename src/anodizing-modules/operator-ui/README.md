# AGV Dev console UI

Run `npm ci` to install the pinned packages. Run `npm test` for the UI tests.
Run `npm run build` to rebuild the bundle in
`../app/anodizing_web/operator_dist`.

The AGV console uses OpenVue and its theme package at version 1.2.0.
Enter station numbers, speed and Bluetooth settings as digits within
the range shown. Do not add a sign, leading zero or decimal point.
If you change a value after review, review the value again.

The AGV page reads `/api/agv?cached=1` and `/api/state`.
The page accepts new sequence numbers after the Dev console service restarts.
It uses `console_instance` to discard late replies from the previous service.
This ID gives no control authority.

The console checks `enabled`, `revision` and `reason` in `dev_pose_bypass`.
The page adds the time since the browser request to `dev_pose_bypass_age_s`.
The [Dev bypass status](../../../docs/MANUAL.md#dev-bypass) expires after three seconds.
AGV feedback has a separate age.

See the [Dev console manual](../../../docs/MANUAL.md).
