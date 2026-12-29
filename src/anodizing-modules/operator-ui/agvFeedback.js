import { localTime, stationLimit } from '../app/anodizing_web/web/agv-record.mjs';

const stationUnknown = 'Station count unknown. Select Connection. Select Wired. Press Connect. Press Query status.';
export const teachStations = 'Use the XBOT procedure to teach the missing stations. Select Connection. Press Query status.';

export function learnedRange(raw) {
  const maximum = stationLimit({ max_stations: raw });
  if (maximum === undefined) return '';
  return `The AGV reports ${raw} learned ${raw === 1 ? 'leg' : 'legs'}: ${maximum ? `stations 1 to ${maximum}` : 'no callable stations'}.`;
}

export function stationReport(report, unmanaged = false) {
  const range = learnedRange(report?.value);
  if (!range) return unmanaged ? stationUnknown : 'Station count unknown. Check the AGV cable. Wait for a new AGV report.';
  const position = report.current_station == null ? 'The current station is unknown' :
    `It ${report.stale ? 'was' : 'is'} at station ${report.current_station}`;
  const readTime = report.observed_at ? ` (read ${localTime(report.observed_at).split('.')[0]})` : '';
  const stale = report.stale ? ' Last known. Press Query status for a new reading.' : '';
  return `${range} ${position}${readTime}.${stale}`;
}

const reportHelp = 'Select Machine details & log. Check the last report.';
export function guidance(feedback, raw = '') {
  return feedback ? [feedback.message, feedback.hint].filter(Boolean).join(' ') : raw;
}

export function refused(action, error, fallback) {
  const reason = error.operatorMessage ?
    guidance({ message: error.operatorMessage, hint: error.hint }) :
    error.status ? guidance({ message: error.message || error.code, hint: reportHelp }) : fallback;
  return `${action} refused. ${reason}`;
}

export { controllerName as ownerLabel } from '../app/anodizing_web/agv_assets/indicators.mjs';

export const POSES = { travel: 'Travel pose', open: 'Open gripper', close: 'Close gripper' };

// Use the same IPC actions for the instructions and the buttons.
export const STEPS = ['staff_stop', 'review', 'receipts', 'execution', 'homing'];
export function holds({ state, serviceError }) {
  return state.executor_reachable && !serviceError && state.dev_holds?.nonce ? state.dev_holds.items || [] : [];
}

export function openSteps(agv) {
  const rows = holds(agv);
  return STEPS.map(id => rows.find(row => row.id === id))
    .filter(row => row && (row.id !== 'homing' || row.reset && agv.state.dev_mode === true));
}

// The AGV stands at its target. Release Pause does not start a trip there.
export function parkedPause(agv) {
  // The IPC decides: it also checks the travel pose.
  return Boolean(holds(agv).find(row => row.id === 'pause')?.cause?.startsWith('Pause at station'));
}

export function releaseTarget(agv) {
  return (parkedPause(agv) || agv.state.dev_mode === true || agv.state.tank_permit === 'arm') && !agv.state.halt_pending &&
    !openSteps(agv).length && holds(agv).find(row => row.id === 'pause')?.reset ? agv.freshReport?.target_station : null;
}

export function pauseAdvice(agv) {
  if (agv.state.executor_link && !agv.operatorReadOnly && releaseTarget(agv))
    return 'Pause. Check the target and the path. Press Release Pause.';
  if (agv.state.executor_link && !agv.operatorReadOnly && openSteps(agv).length)
    return 'Pause. Check Stop and Unblock first.';
  return 'Pause blocks the job. Open AGV. Select Stations & move. Check the target and the path.';
}
