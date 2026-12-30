// Shared by the read-only IPC screen and the Vue AGV page.
export function suspendAwareClock() {
  let monotonic = performance.now(), wall = Date.now(), elapsed = monotonic;
  return () => {
    const nextMonotonic = performance.now(), nextWall = Date.now();
    elapsed += Math.max(0, nextMonotonic - monotonic, nextWall - wall);
    monotonic = nextMonotonic;
    wall = nextWall;
    return elapsed;
  };
}

const sec = n => `${Math.max(0, Math.round(n))} s`;
const valid = n => Number.isFinite(n) && n >= 0;
const fraction = (n, max) => Math.min(1, Math.max(0, n / max));

const CLIENT = {
  'agv-page': 'AGV page', 'dev-console': 'Dev console', 'dev-console-robot': 'Robot control', calibration: 'Calibration',
  'taki-dev': 'On-site client', 'operator-ui': 'Operator UI', 'ipc-panel': 'IPC screen', 'ur10e-rtde': 'UR10e',
};
export const controllerName = owner => !owner ? 'No control' : Object.hasOwn(CLIENT, owner) ? CLIENT[owner] : owner;

export function leaseTime(remaining) {
  if (!Number.isFinite(remaining)) return '—';
  return remaining > 0 ? sec(Math.max(1, remaining)) + ' left' : 'Expired';
}

function timed(value, limit, late, label) {
  if (!valid(value) || !Number.isFinite(limit) || limit <= 0) return { label: label ?? '—', tone: 'unknown' };
  return {
    label, tone: value >= limit ? 'red' : value > late ? 'amber' : 'green',
    ratio: fraction(limit - value, limit),
  };
}

export function batteryMeter(state, report) {
  const battery = valid(report?.battery_percent) && report.battery_percent <= 100 ? report.battery_percent : null;
  const floor = state.battery_floor ?? 20;
  return battery === null ? { label: '—', tone: 'unknown' } : {
    label: battery + ' %', tone: battery < floor ? 'red' : 'green', ratio: battery / 100,
    floor: valid(floor) && floor <= 100 ? floor / 100 : null,
  };
}

export function indicatorModels(state, report, age, elapsed) {
  const active = state.armed || state.arming || state.activity || state.trip ||
    report?.stopped === false || Math.abs(report?.actual_speed_m_h) > 0;
  const dataLimit = active ? state.feedback_active_limit_s : state.feedback_idle_limit_s;
  const lease = valid(state.lease_remaining_s) ? Math.max(0, state.lease_remaining_s - elapsed) : null;
  const arm = valid(state.arm_confirmation_remaining_s) ? Math.max(0, state.arm_confirmation_remaining_s - elapsed) : null;
  const trip = state.trip;
  const meters = {
    data: timed(age, dataLimit, active ? 2 : 5, valid(age) ? sec(age) + ' ago' : '—'),
    lease: !state.owner ? null : timed(lease === null ? null : state.lease_limit_s - lease, state.lease_limit_s,
      state.lease_limit_s - 5, leaseTime(lease)),
    arm: arm === null ? null : timed(state.arm_confirmation_limit_s - arm, state.arm_confirmation_limit_s,
      state.arm_confirmation_limit_s * .8, state.transfer_progress && arm >= 120 ? Math.round(arm / 60) + ' min' : sec(arm) + ' left'),
    battery: batteryMeter(state, report),
  };
  if (trip && valid(trip.elapsed_s) && valid(trip.no_progress_s)) {
    const used = trip.elapsed_s + elapsed, waiting = trip.no_progress_s + elapsed;
    meters.trip = timed(used, trip.cap_s, trip.cap_s * .75,
      `${trip.crossed} / ${trip.total} stations · ${Math.round(used)} / ${sec(trip.cap_s)}`);
    meters.progress = timed(waiting, trip.watchdog_s, trip.watchdog_s * .7,
      `${Math.round(waiting)} / ${sec(trip.watchdog_s)} since marker`);
  }
  return meters;
}

export function paintMeter(root, model) {
  model ??= { label: '—', tone: 'unknown' };
  if (!root.firstElementChild) {
    const mark = root.ownerDocument.createElement('span');
    mark.className = 'agv-meter-mark';
    mark.setAttribute('aria-hidden', 'true');
    const number = root.ownerDocument.createElement('span');
    root.replaceChildren(mark, number);
  }
  const mark = root.firstElementChild;
  const number = root.lastElementChild;
  if (number.textContent !== model.label) number.textContent = model.label;
  if (mark.dataset.tone !== model.tone) mark.dataset.tone = model.tone;
  mark.style.setProperty('--fill', `${(model.ratio ?? 0) * 100}%`);
  if (model.floor != null) {
    mark.style.setProperty('--floor', `${model.floor * 100}%`);
    mark.dataset.floor = 'true';
    root.title = `Battery floor ${Math.round(model.floor * 100)}%`;
    return;
  }
  delete mark.dataset.floor;
  root.removeAttribute('title');
}

const station = n => Number.isInteger(n) && n > 0 && n <= 255;
export const stationLimit = legs => station(legs) ? Math.min(255, legs + 1) : 0;
export function stationStrip(report, turns) {
  const current = report?.current_station, target = report?.target_station;
  // XBOT counts learned legs. The start marker is callable too.
  const max = stationLimit(report?.max_stations);
  if (!station(current) || !station(target) || !station(max) || current > max || target > max) return null;
  const moving = report.stopped === false && report.station_arrival === false;
  const low = Math.min(current, target);
  let stations = Array.from({ length: Math.min(17, max) }, (_, i) => Math.min(low - 1, Math.max(0, max - 17)) + i + 1);
  if (!stations.includes(target)) stations = [...stations.slice(0, -2), '…', target];
  if (!stations.includes(current)) stations = [...stations.slice(0, -2), '…', current];
  const segments = Array.isArray(turns) ? turns.filter(pair => Array.isArray(pair) && pair.length === 2 &&
    pair.every(n => stations.includes(n)) && Math.abs(pair[0] - pair[1]) === 1) : [];
  const next = current + Math.sign(target - current);
  const turn = moving && segments.some(pair => pair.includes(current) && pair.includes(next) && current !== next)
    ? [current, next] : null;
  const speed = Math.abs(report.actual_speed_m_h);
  return {
    current, target, turn, stations, segments,
    slowing: moving && speed > 0 && speed < .75 * report.set_speed_m_h,
  };
}

export function paintStations(root, model) {
  const key = JSON.stringify(model);
  if (root.dataset.strip === key) return;
  root.dataset.strip = key;
  if (!model) {
    for (const mark of root.children) {
      delete mark.dataset.current;
      delete mark.dataset.target;
      delete mark.dataset.activeTurn;
      mark.removeAttribute('title');
    }
    return;
  }
  root.style.setProperty('--station-count', model.stations.length);
  root.replaceChildren();
  for (const station of model.stations) {
    const mark = root.ownerDocument.createElement('span');
    mark.textContent = station;
    if (station === model.target) mark.dataset.target = 'true';
    if (station === model.current) mark.dataset.current = 'true';
    if (station === model.current || station === model.target) {
      const role = station === model.current && station === model.target ? 'Current and target' :
        station === model.current ? 'Current' : 'Target';
      mark.title = `${role} station ${station}`;
    }
    const turn = model.segments.find(pair => station === Math.max(...pair));
    if (turn) {
      const symbol = root.ownerDocument.createElement('span');
      symbol.className = 'agv-turn';
      symbol.title = `Track turn between stations ${Math.min(...turn)} and ${Math.max(...turn)}`;
      symbol.setAttribute('role', 'img');
      symbol.setAttribute('aria-label', symbol.title);
      if (model.turn && station === Math.max(...model.turn)) mark.dataset.activeTurn = 'true';
      mark.append(symbol);
    }
    root.append(mark);
  }
}

export function obstacleReported(report) {
  // The packed roller inputs describe an attachment. The AGV laser uses 0 or 1.
  return report?.obstacle_stop === true || report?.obstacle_input === 1 || report?.laser_blocked === true;
}

const DEV_REASON = {
  dev_arm_timeout: 'No Arm reply from the IPC in 5 s.',
  dev_arm_reply: 'The Dev console could not verify the Arm reply.',
  dev_job_save: 'The Dev console could not save the job.',
  dev_job_reply: 'The Dev console could not verify the job reply.',
  dev_teaching_lost: 'Teaching supervision ended.',
  evidence_failure: 'The Dev console could not verify the records.',
  operator_check: 'The IPC did not confirm the hold.',
};
const STOP_REASON = {
  ur_emergency_stop: 'UR10e emergency stop', ur_protective_stop: 'UR10e protective stop',
  ur_feedback_lost: 'UR10e safety feedback lost',
  operator_stop: 'Operator Stop', raw_stop: 'Stop from direct AGV control', controller_lease_expired: 'Lease expired',
  module_heartbeat_expired: 'No signal from the module', raw_grant_expired: 'Direct AGV control expired',
  link_gap: 'AGV report late', agv_obstacle: 'AGV obstacle', agv_fault: 'AGV fault',
  no_arrival: 'No arrival in time', no_acknowledgement: 'AGV did not acknowledge the call',
  travel_gate: 'Travel safety check', low_battery: 'AGV battery too low for travel',
  wire_write_failed: 'The IPC could not send the AGV command', evidence_failure: 'Record error. Check the saved records.',
  operator_check: 'Operator check requested', executor_restart: 'The IPC restarted',
  travel_window_expired: 'The travel period has ended', pose_evidence_lost: 'Travel pose check expired',
  tank_evidence_lost: 'Tank-clear check expired',
  programme_stop: 'Program Stop',
  position_lost: 'Position lost', agv_external_stop: 'AGV e-stop or bumper', agv_did_not_start: 'AGV did not start',
};

export const DEVICE_STOP = 'The AGV reports Stop. Check the AGV e-stop and rear bumper.';
export const REHOME = 'Position lost. Re-home the AGV at station 1 and complete the staffed Stop and Operator check.';

export function recoveryText(report, canHome, floor) {
  if (report?.command_stop === true) return 'Switch the AGV off. Switch the AGV on.';
  return canHome && report?.command_stop === false && report.paused === false && report.mode === 2 &&
    stationLimit(report.max_stations) > 0 && report.station_arrival === false && !obstacleReported(report) &&
    batteryMeter({ battery_floor: Math.max(5, floor ?? 20) }, report).tone === 'green'
    ? 'Press the green button about 1 m before the station 1 double strip.' : '';
}

export function pausedCallTarget(report) {
  const target = report.target_station;
  return report.mode === 2 && station(target) && target <= stationLimit(report.max_stations) &&
    report.paused === true && report.stopped === true && report.actual_speed_m_h === 0 ? target : null;
}

export function pausedCallHint(report) {
  if (report.station_arrival !== true && report.current_station === report.target_station) {
    return 'AGV paused off a marker. Re-home the AGV before calling the remembered station.';
  }
  const target = pausedCallTarget(report);
  const hint = target ? `Arm, then call station ${target}.` : 'Verify the remembered target before calling a station.';
  return (report.station_arrival === true ? 'AGV pause is active. ' : 'AGV paused off a marker. ') + hint;
}

export function manualMoveText(move) {
  if (move?.active !== true && !station(move?.station)) return '';
  const detail = move.active ? '' : move.interrupted
    ? ` · Station visit interrupted, now at station ${move.station}` : ` · Arrived at station ${move.station}`;
  return 'Manual move (not from IPC)' + detail;
}

export function stopReason(trigger) {
  if (Object.hasOwn(DEV_REASON, trigger?.code) && (trigger.client === 'agv-page' || trigger.code.startsWith('dev_')))
    return DEV_REASON[trigger.code] + ' The Dev console sent Stop.';
  const reason = Object.hasOwn(STOP_REASON, trigger?.code) ? STOP_REASON[trigger.code] : null;
  if (!reason) return '';
  const client = typeof trigger.client === 'string' ? ' · ' + controllerName(trigger.client) : '';
  return reason + (station(trigger.station) ? ` at station ${trigger.station}` : '') + client;
}
