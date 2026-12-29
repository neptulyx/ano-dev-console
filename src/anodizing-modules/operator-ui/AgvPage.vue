<script setup>
import Disclosure from './Disclosure.vue';
import { computed, nextTick, ref, watch } from 'vue';
import Accordion from 'openvue/accordion';
import AccordionContent from 'openvue/accordioncontent';
import AccordionHeader from 'openvue/accordionheader';
import AccordionPanel from 'openvue/accordionpanel';
import Button from 'openvue/button';
import Tabs from 'openvue/tabs';
import TabPanels from 'openvue/tabpanels';
import TabPanel from 'openvue/tabpanel';
import TabList from 'openvue/tablist';
import Tab from 'openvue/tab';
import Badge from 'openvue/badge';
import Card from 'openvue/card';
import InputText from 'openvue/inputtext';
import Message from 'openvue/message';
import ProgressSpinner from 'openvue/progressspinner';
import Select from 'openvue/select';
import ToggleSwitch from 'openvue/toggleswitch';
import OperatorButton from './OperatorButton.vue';
import StateIcon from './StateIcon.vue';
import AgvRecord from './AgvRecord.vue';
import AgvBluetooth from './AgvBluetooth.vue';
import AgvBatteryHistory from './AgvBatteryHistory.vue';
import PowerCard from './PowerCard.vue';
import Unblock from './Unblock.vue';
import { request, simulationEnabled } from './api';
import { commandNumber } from './commandNumber';
import { usePageTab } from './usePageTab';
import { batteryMeter, obstacleReported, pausedCallTarget } from '../app/anodizing_web/agv_assets/indicators.mjs';
import { learnedRange, openSteps, ownerLabel, pauseAdvice, stationReport, teachStations } from './agvFeedback';
import {
  faultText, fieldLabels, linkQualityText, localTime, modes, motionText, speedText, stationCallRequired,
  radioPlaceholder, stationLimit,
} from '../app/anodizing_web/web/agv-record.mjs';

const { agv, linkLost } = defineProps({
  agv: { type: Object, required: true },
  linkLost: Boolean,
});
const tab = usePageTab('agv', ['overview', 'stations', 'connection', 'speed', 'bluetooth', 'details']);
const bluetoothWarning = ref(false);
watch(tab, value => { if (value !== 'bluetooth') bluetoothWarning.value = false; });
const status = computed(() => agv.freshReport);
const standard = computed(() => status.value?.mode === 0);
const maximum = computed(() => agv.maximumStation);
const manualDeadline = computed(() => agv.manualTravel && !agv.state.executor_health.manual_travel_unlimited
  ? new Date(agv.state.executor_health.manual_travel_until * 1000).toLocaleString()
  : null);
const zero = computed(() => maximum.value === 0);
const stationMode = computed(() => status.value?.mode === 2 && maximum.value > 0);
const parking = computed(() => agv.state.station_profile?.parking_station ?? 17);
const latestStation = computed(() => {
  const last = agv.state.status;
  if (stationLimit(last) !== undefined) {
    return { value: last.max_stations, current_station: last.current_station, observed_at: agv.state.status_time,
      stale: !agv.state.connected || agv.stale };
  }
  return agv.state.wired_station;
});
const learnedMaximum = computed(() => stationLimit({ max_stations: latestStation.value?.value }));
const stations = computed(() => Array.from({ length: Math.max(17, learnedMaximum.value ?? 0) }, (_, i) => i + 1)
  .filter(station => station !== parking.value));
const rangeReason = computed(() => {
  const limit = learnedMaximum.value;
  if (limit === undefined || limit >= Math.max(17, parking.value)) return '';
  const which = limit === 0 ? 'All station calls' : `Calls above station ${limit}`;
  return `${which} blocked. ${learnedRange(latestStation.value.value)} ${teachStations}`;
});
const callReason = computed(() => agv.commandReason('call_station', agv.state.manual_visit?.station ?? agv.pausedTarget ?? 1));
const manualVisit = computed(() => agv.state.manual_visit);
const activeJob = computed(() => ['waiting', 'accepted', 'running'].includes(agv.state.executor_job?.state)
  ? agv.state.executor_job : null);
const confirmation = ref(null);
const confirmationHeading = ref(null);
const typedStation = () => commandNumber(agv.form.station, 1, maximum.value);
const confirmedStationReason = computed(() => {
  const request = confirmation.value;
  if (!request) return '';
  if (request.control === 'call_station' && typedStation() !== request.station) {
    return 'Cancel and review the current station number.';
  }
  return agv.commandReason('call_station', request.station);
});
watch(tab, value => { if (value !== 'stations') confirmation.value = null; }, { flush: 'sync' });
watch([() => agv.haltRevision, () => agv.state.executor_boot, () => agv.state.executor_session,
  () => agv.state.stop_generation, () => agv.state.connection_id, () => agv.state.stop_unconfirmed,
  () => agv.armed, () => Boolean(agv.state.executor_link && agv.serviceError),
  () => agv.manualTravel, () => agv.isolatedTrack, () => Boolean(agv.state.motion_block)], () => {
  confirmation.value = null;
}, { flush: 'sync' });
watch(() => agv.pausedTarget, () => { confirmation.value = null; }, { flush: 'sync' });

function requestStation(station, control = 'call_station') {
  if (control === 'call_station') {
    station = typedStation();
    if (!Number.isFinite(station)) return;
  }
  if (!agv.manualTravel) return agv.send('call_station', control, station);
  if (agv.commandReason('call_station', station)) return;
  confirmation.value = { station, control };
  if (agv.state.dev_mode === true && agv.state.dev_review) confirmation.value.review = agv.state.dev_review;
  else if (typeof agv.state.dev_mode === 'boolean' && agv.state.executor_reachable && agv.state.ipc_status_age_s + agv.sampleElapsed < 3) return confirmStation();
  nextTick(() => confirmationHeading.value?.focus());
}

function stepEntry(field, direction) {
  const raw = agv.form[field];
  const value = raw === '' ? 0 : commandNumber(raw, 0, Number.MAX_SAFE_INTEGER);
  if (Number.isFinite(value)) agv.form[field] = String(Math.max(0, value + direction));
}

const moveError = ref('');
async function approveMove({ review, station, control }) {
  confirmation.value = null;
  moveError.value = '';
  const reply = await request('/api/dev-pose-bypass', { ...review, station }).catch(error => ({ message: error.operatorMessage || error.message }));
  if (reply?.approved === true && station && agv.manualTravel && agv.state.dev_mode === true) return agv.send('call_station', control, station, false, { id: review.nonce, station, confirmed_at: Date.now() / 1000 });
  if (reply?.approved !== true) moveError.value = reply?.reason || reply?.message || reply?.error || 'The IPC did not confirm the move. Check the status.';
  return agv.refreshPorts();
}
function confirmStation() {
  const request = confirmation.value;
  if (!request || !agv.manualTravel || confirmedStationReason.value) return;
  confirmation.value = null;
  const { station, control } = request;
  return agv.send('call_station', control, station, false, {
    id: crypto.randomUUID().replaceAll('-', ''), station, confirmed_at: Date.now() / 1000,
  });
}

const evidenceFaults = computed(() => Object.values(agv.state.evidence_faults ?? {}));
const ipc = computed(() => {
  const s = agv.state, h = s.homing, r = agv.recoveryReport, p = s.display_pattern, remote = s.hand_remote;
  const pending = s.stop_latched && s.executor_stop?.confirmed !== true, check = s.recovery_required || s.operator_check;
  const online = s.executor_reachable === true && s.executor_control_compatible === true && !agv.serviceError && !s.error;
  const fresh = online && !s.wired_link_down && r && agv.age < (s.feedback_active_limit_s ?? 3) && s.ipc_status_age_s + agv.sampleElapsed < 3;
  const still = fresh && r.stopped === true && r.actual_speed_m_h === 0 && !s.manual_move?.active;
  const technician = s.operator_check?.technician || evidenceFaults.value.length, urStop = s.executor_stop?.trigger?.client === 'ur10e-rtde';
  const obstacle = obstacleReported(r), fault = !!r?.fault_code, local = r?.command_stop;
  const safe = still && s.armed === false && !fault && !obstacle && !technician && !s.quality_alarm && !check && !s.executor_job;
  const atStation = still && r.station_arrival === true && r.current_station === r.target_station && r.current_station <= maximum.value;
  const paused = still && r.paused, target = paused && pausedCallTarget(r), resume = s.panel?.action === 'resume';
  const charge = !(r?.battery_percent >= (agv.lowBatteryRemaining ? 5 : Math.max(5, s.battery_floor ?? 20)) && r.battery_percent <= 100);
  const ready = still && p && remote?.ready === true && remote.reason === null && !paused && !local && !fault && !obstacle &&
    !agv.stopStarting && !agv.unconfirmedStopId && !s.executor_stop_delivery && !pending && !technician && !s.executor_job &&
    (s.position_lost ? h?.step === 'search' && (!s.stop_unconfirmed || s.stop_latched && s.executor_stop?.confirmed) : !stopUnconfirmed.value);
  const stay = 'Stay clear.', call = 'Look at the AGV and the arm.';
  const locks = s.dev_mode === true && s.dev_holds ? 'IPC locks' : 'Console locks';
  const review = 'Look at the AGV, the arm and the item. ' +
    (!agv.operatorReadOnly && openSteps(agv).some(row => row.reset) ? 'Then press Unblock.' :
      s.operator_check ? 'See Operator check.' : 'Select Stations & move. Check ' + locks + '.');
  const panel = fresh && !h && !local && !s.panel?.action && s.panel?.reason !== 'Arm the AGV.' && s.panel?.reason;
  if (pending && (!h || urStop)) return { title: urStop ? 'UR10e Stop' : 'Stop', instruction: stay, panel, line: 'Hand remote blocked: ' + stay };
  const reason = fresh && typeof remote?.reason === 'string' && remote.reason || 'Wait for a new IPC report.';
  const [title, instruction, home] = (h && !fresh ? ['AGV link lost', 'Raise your hand to tell the spotter to stop.'] :
    !online || !s.connected || s.wired_link_down ? ['Offline', stay] : !fresh ? ['AGV report late', 'Stay clear. Wait for a new AGV report.'] :
    p === 'obstacle' && obstacle && !s.stop_latched && !local && !technician && !fault ? ['Obstacle', 'Stay clear. The AGV can move.'] :
    h && (still || h.step === 'watch') ? [h.title, h.instruction, h] :
    !still && !s.position_lost && !local && s.manual_move?.active && r.paused === true &&
      r.stopped === true && r.actual_speed_m_h === 0 ? ['Pause reported', stay] :
    !still ? [s.position_lost || local ? 'Stop' : r.stopped === false || r.actual_speed_m_h || s.manual_move?.active || p === 'moving' ? 'Moving' : 'Waiting', stay] :
    technician ? ['Fault', 'Open Machine details & log. Check the saved records.'] : local ? ['Stop', call] :
    (s.stop_latched ? check : p === 'recovery' || check && !fault && !obstacle && !s.quality_alarm) ? [s.stop_latched ? 'Stop' : 'Held', review] :
    s.stop_latched && safe && paused && !atStation && !(target && r.current_station !== r.target_station) ? ['Stop', 'Check the target.'] :
    s.stop_latched && !(safe && s.executor_stop?.confirmed) || s.position_lost ? ['Stop', call] :
    fault || obstacle || s.quality_alarm || p === 'alarm' ? ['Fault', call] :
    paused && !atStation && resume && s.lease_remaining_s > agv.sampleElapsed ? ['Paused', 'On the IPC screen, hold Resume to continue.'] :
    paused && !atStation ? ['Paused', target && r.current_station !== target ? charge ? 'Charge the AGV.' : `The AGV waits on the way to station ${target}.` : call] :
    paused ? ['Paused', pauseAdvice(agv)] :
    p === 'paused' ? ['Job failed', 'Check the arm and the item. Read the result on the page that started the job.'] :
    p === 'moving' ? [still ? 'Starting' : 'Moving', still ? 'Stay clear. The AGV can move.' : stay] : p === 'armed' ? ['Armed', stay] :
    p === 'ready' ? ['Ready', safe && batteryMeter(s, r).tone === 'red' ? 'Charge the AGV.' : 'Keep the track clear.'] : ['Waiting', 'Wait for status.']);
  return { title, instruction, home, panel: title === 'Paused' && !atStation && (resume && s.lease_remaining_s <= agv.sampleElapsed ? 'Lease expired.' : panel),
    line: ready ? 'Hand remote: ready' : 'Hand remote blocked: ' + (fresh && h && !home ? stay : reason) };
});
const homePending = ref(false), homeError = ref('');
const devHome = computed(() => {
  const s = agv.state;
  if (s.dev_mode === true && s.position_lost && s.executor_reachable && !agv.serviceError &&
      s.ipc_status_age_s + agv.sampleElapsed < 3) return s.homing?.dev_home;
});
const homeOffer = computed(() => ipc.value.home && !agv.stopStarting && !agv.unconfirmedStopId &&
  !agv.state.executor_stop_delivery && !agv.operatorReadOnly && devHome.value?.offer);
const showBeep = computed(() => agv.state.dev_mode === true && typeof agv.state.beep_muted === 'boolean' &&
  agv.state.executor_reachable && !agv.serviceError && agv.state.ipc_status_age_s + agv.sampleElapsed < 3);
const beepPending = ref(false), beepError = ref('');
async function toggleBeep() {
  if (beepPending.value || !showBeep.value) return;
  beepPending.value = true;
  beepError.value = '';
  try {
    await request('/api/dev-pose-bypass', { beep_muted: !agv.state.beep_muted });
    await agv.refreshPorts();
  } catch (error) {
    beepError.value = error.status ? error.message : 'Check the IPC status.';
  } finally {
    beepPending.value = false;
  }
}
async function confirmDevHome() {
  if (!homeOffer.value || homePending.value || agv.busy) return;
  homePending.value = true;
  homeError.value = '';
  try {
    const reply = await request('/api/dev-pose-bypass', { dev_home: homeOffer.value });
    if (reply?.approved !== true) homeError.value = 'Check the station on the IPC.';
  } catch (error) {
    homeError.value = error.status ? error.message : 'Check the station on the IPC.';
  } finally {
    homePending.value = false;
  }
}
const operatorCheck = computed(() => {
  if (agv.managedLink && agv.state.position_lost && ipc.value.home?.step !== 'review_job') return null;
  const check = agv.state.operator_check;
  return check && (check.technician || (!agv.state.programme_motion_block && check.run_id == null)) ? check : null;
});
const checkReview = ref(null);
const checkHeading = ref(null);
const checkSuccess = ref('');
const robotRequired = computed(() => agv.state.executor_stop?.devices?.robot?.required === true);
const holdReview = ref(null), holdResult = ref(''), holds = computed(previous => {
  const s = agv.state, list = s.dev_mode === true && s.dev_holds ? s.dev_holds : { items: [], events: [] };
  const technician = s.operator_check?.technician;
  const items = [...list.items], local = (id, cause, remedy) => cause && items.push(
    { id, cause, remedy, path: { console_stop: 'Soft · Unconfirmed Stop', console_visit: 'Soft · Manual visit',
      console_check: technician ? 'Hard · Check the records' : 'Operator check · See IPC locks for severity', console_bluetooth: 'Hard · Bluetooth blocked',
      console_link: 'Hard · IPC link lost' }[id], reset: null,
      since: previous?.items.find(i => i.id === id && i.cause === cause)?.since ?? 'First seen ' + new Date().toISOString() });
  local('console_stop', s.stop_unconfirmed && 'Stop unconfirmed', 'Check the Stop record.');
  local('console_visit', s.manual_visit?.id, technician ? 'Check the saved records.' : 'Complete the visit or use Operator check.');
  local('console_check', s.operator_check?.reason, technician ? 'Check the saved records.' : 'Use Operator check. Repair storage faults first.');
  local('console_bluetooth', s.bluetooth_block, 'Complete the Bluetooth review.');
  local('console_link', (s.executor_link || list.nonce) && !s.executor_reachable && 'IPC link lost', 'Restore the link. Check the current readings.');
  return items.length || list.nonce ? { ...list, items } : undefined;
});
function lockCause(item) {
  if (item.id === 'console_visit') return 'A station visit is open.';
  if (item.id === 'console_check') return agv.blockText('operator_check', item.cause);
  return item.cause?.replace(/^(dev-console-robot|dev-console|agv-page|taki-dev|operator-ui) has control/,
    (_, name) => name === 'dev-console-robot' ? 'Robot control is active' : ownerLabel(name) + ' has control');
}
function resetLabel(item) {
  const target = item.cause?.match(/station (\d+)/i)?.[1];
  return ({
    pause: target ? 'Release Pause · Move to station ' + target : 'Release Pause · The AGV can move',
    receipts: 'Mark Stop records reviewed', homing: 'Discard the old report for station 1',
    staff_stop: 'Confirm both devices stopped', clear_stop: 'Clear Stop · Keep the AGV disarmed',
    take_back_control: 'Disarm and release module control', review: item.reset,
  })[item.id] || item.reset;
}
function nextCheck(item) {
  if (item.id === 'review' && agv.state.operator_check?.technician) return item.remedy;
  if (item.id === 'pause' && stopUnconfirmed.value) return 'The Stop is unconfirmed. Check both devices.';
  return ({
    pause: 'Check the Stop records and the target station. Check that the AGV is stationary.',
    receipts: 'Check that the AGV is stationary and disarmed. Check the Stop record.',
    laser_blocked: 'Check the laser signal.', clear_stop: 'Check the Stop record from AGV feedback.',
    homing: 'Check the Stop confirmation.', review: 'Check the item location and the saved records.',
    robot_stop: 'Check the arm Stop record.',
  })[item.id] || item.remedy;
}
watch([() => holds.value?.nonce, () => agv.haltRevision, () => !!agv.state.stop_unconfirmed && holdReview.value?.id === 'pause'], () => { holdReview.value = null; }, { flush: 'sync' });
async function copyHolds({ items, events }) {
  try { await navigator.clipboard.writeText(JSON.stringify({ items, events: events.slice(-20) }, null, 2)); holdResult.value = 'Details copied.'; }
  catch { holdResult.value = 'Cannot copy the details. Check clipboard access.'; }
}
function reviewHold(item) {
  holdReview.value = item;
  if (agv.state.dev_mode === true && !agv.stale && !['staff_stop', 'pause'].includes(item.id)) void resetHold(); // Release Pause can move the AGV.
}
async function resetHold() {
  const action = holdReview.value?.id, nonce = holds.value?.nonce, ticket = staffTicket.value, s = agv.state;
  holdReview.value = null; holdResult.value = '';
  if (!action || !nonce || agv.stopStarting || agv.busy || !s.executor_reachable || !(s.ipc_status_age_s + agv.sampleElapsed < 3))
    return holdResult.value = 'Wait for a new IPC report.';
  if (action === 'staff_stop' && !ticket) return holdResult.value = 'Check the latest Stop record.';
  if (['staff_stop', 'clear_stop', 'take_back_control'].includes(action)) return agv.post({
    action, dev_reset: nonce, confirmed: true, operator: 'Dev console', ...(action === 'take_back_control' && { module_lease_id: s.module_lease_id }),
    ...(action === 'staff_stop' && { stop_id: ticket.stop_id, ticket_generation: ticket.generation, robot_observed_stopped: true }) }, 'hold-reset');
  const reply = await request('/api/dev-pose-bypass', { reset: action, nonce }).catch(error => ({ error: error.status && error.message }));
  holdResult.value = reply?.approved === true ? 'The IPC accepted the reset.'
    : reply?.error ? `Reset refused. ${reply.error}` : 'Reset unconfirmed. Check the IPC status.';
}
const stopUnconfirmed = computed(() => agv.stopStarting || agv.state.stop_unconfirmed || agv.state.executor_stop?.confirmed === false);
const staffTicket = computed(() => {
  const { state } = agv;
  return !agv.operatorReadOnly && state.staff_stop_available && state.executor_reachable &&
    (!agv.managedLink || !agv.serviceError && state.ipc_status_age_s + agv.sampleElapsed < 3 && state.executor_stop?.confirmed === false) &&
    state.executor_session && state.armed === false && !state.arming && !state.executor_job &&
    !agv.stopStarting && stopUnconfirmed.value ? state.staff_stop_ticket : null;
});
// One press: confirm the Stop that the person sees, then end the check at the reported location. It does not Arm or move.
async function unblock() {
  const ticket = staffTicket.value, { state, haltRevision: halt } = agv;
  if (!ticket || agv.busy) return;
  if (!await agv.post({ action: 'staff_stop', confirmed: true, ...(robotRequired.value ? { robot_observed_stopped: true } : {}),
    stop_id: ticket.stop_id, ticket_generation: ticket.generation, connection_id: state.connection_id, executor_boot: state.executor_boot,
    executor_session: state.executor_session, stop_generation: state.stop_generation }, 'staff-stop')) return;
  for (let i = 0; i < 25 && !(checkLocation.value && !checkBlocked.value); i++) await new Promise(done => setTimeout(done, 200));
  if (agv.haltRevision === halt) reviewLocation();
}
const checkLocation = computed(() => {
  const check = operatorCheck.value;
  const report = status.value;
  if (!check || check.technician || (manualVisit.value && check.manual !== true) ||
      evidenceFaults.value.length || agv.state.executor_reachable === false ||
      !report || !Number.isFinite(agv.age) || agv.age < 0 || agv.age >= 3 || report.mode !== 2 ||
      report.stopped !== true || report.actual_speed_m_h !== 0 || report.fault_code !== 0 || report.obstacle_stop !== false) return null;
  const inRange = station => Number.isInteger(station) && station >= 1 && station <= maximum.value;
  const { current_station: current, target_station: target, station_arrival: arrived } = report;
  if (!agv.managedLink && agv.state.position_lost && (current !== 1 || arrived !== true)) return null;
  let location, description;
  if (arrived === true && inRange(current)) {
    location = `station ${current}`;
    description = `at ${location}`;
  } else if (check.manual && arrived === false) {
    const between = inRange(current) && inRange(target) && current !== target;
    location = between ? `between stations ${current} and ${target}` : 'between stations';
    description = between ? `between station ${current} and station ${target}` : location;
  } else return null;
  if (agv.state.dev_mode === true && (agv.managedLink || !agv.state.position_lost)) description += ' · Unblock';
  else if (typeof agv.state.dev_mode === 'boolean' && visitCheck.value && !agv.state.position_lost) description += ' · End visit';
  return !agv.managedLink && agv.state.position_lost || check.location === location ? { location, description, arrived } : null;
});
const checkWait = computed(() => status.value?.obstacle_stop === true
  ? 'The AGV laser sees an obstacle. Clear the area.' : 'Wait for an AGV report that shows a stop at a station.');
const checkBlocked = computed(() => agv.operatorKeyReason ||
  (agv.state.stop_unconfirmed || agv.state.executor_stop?.confirmed === false ? 'Wait for Stop confirmation.' : '') ||
  (agv.busy ? 'Wait for the current request.' : '') ||
  (!agv.state.executor_session ? 'Check the IPC link.' : '') ||
  (['accepted', 'running', 'waiting'].includes(agv.state.executor_job?.state) ? 'Wait for the previous job to finish.' : '') ||
  (manualVisit.value && operatorCheck.value?.job_id != null && manualVisit.value.id !== operatorCheck.value.job_id
    ? 'Wait for the matching station visit.' : ''));
const visitCheck = computed(() => manualVisit.value && manualVisit.value.id === operatorCheck.value?.job_id);
const checkSummary = computed(() => {
  if (!visitCheck.value) return agv.blockText('operator_check', operatorCheck.value?.reason);
  return checkLocation.value?.arrived === false
    ? `The AGV stopped before reaching station ${manualVisit.value.station}.`
    : `The visit to station ${manualVisit.value.station} stopped.`;
});
watch(() => JSON.stringify([operatorCheck.value, agv.state.review_cursor, agv.state.executor_boot,
  agv.state.executor_session, agv.state.stop_generation, agv.state.connection_id, agv.state.stop_unconfirmed,
  agv.state.executor_stop?.confirmed, agv.haltRevision, manualVisit.value?.id, checkLocation.value?.location]), () => {
  checkReview.value = null;
  checkSuccess.value = '';
}, { flush: 'sync' });

function reviewLocation() {
  if (!checkLocation.value || checkBlocked.value) return;
  checkReview.value = checkLocation.value;
  if (agv.state.dev_mode === true && agv.managedLink || (agv.state.dev_mode === true || typeof agv.state.dev_mode === 'boolean' && visitCheck.value) && !agv.state.position_lost) { void abortVisit(); checkReview.value = null; return; }
  nextTick(() => checkHeading.value?.focus());
}

function backToLocation() {
  checkReview.value = null;
  nextTick(() => document.getElementById('agv-check-location')?.focus());
}

async function abortVisit() {
  if (!checkReview.value || checkReview.value.location !== checkLocation.value?.location || checkBlocked.value) return;
  const wasVisit = visitCheck.value;
  if (await agv.post({ action: 'operator_check', choice: 'abort', job_id: operatorCheck.value.job_id,
    basket: null, operator: 'Dev console', location: checkReview.value.location, confirmed: true }, 'abort-station') &&
    !stopUnconfirmed.value && !operatorCheck.value && !manualVisit.value) {
    checkReview.value = null;
    checkSuccess.value = wasVisit ? 'Station visit ended.' : 'Safe hold confirmed.';
  }
}

const visitSummary = computed(() => {
  const visit = manualVisit.value;
  if (!visit) return '';
  const state = visit.result?.outcome ?? (visit.result ? 'in progress' : 'awaiting executor evidence');
  return `Station ${visit.station} visit ${state}`;
});
const age = computed(() => agv.age == null ? 'No status report yet.' : `Last report ${agv.age.toFixed(1)} s ago.`);
const sharedLinkReason = computed(() => agv.operatorReadOnly ? 'link-lock' : undefined);
const portsBusy = ref(false);
const transports = computed(() => {
  if (agv.capability?.executor_link) return [{ label: 'IPC', value: 'wired' }];
  const available = [{ label: 'Serial port', value: 'serial' }];
  if (agv.capability?.wired_port || agv.state.wired_port) available.unshift({ label: 'Wired RS-485', value: 'wired' });
  if (simulationEnabled()) available.unshift({ label: 'Simulator', value: 'simulator' });
  return available;
});
const portOptions = computed(() => agv.ports.map(({ device, description }) => ({
  value: device, label: description && description !== 'n/a' ? `${device} · ${description}` : device,
})));
const movement = ['forward', 'reverse'];
const inquiry = ['query_status', 'read_speed'];
const speedCap = computed(() => agv.state.executor_link && agv.state.executor_health?.wired_speed_cap_m_h);
const typedSpeed = () => commandNumber(agv.form.speed, 500, speedCap.value);
const speedReview = ref(null);
const speedOperator = ref('');
const speedHeading = ref(null);
const confirmSpeedReason = computed(() => {
  const review = speedReview.value;
  if (!review) return '';
  if (review.id === 'set_speed' && typedSpeed() !== review.value) return 'Cancel and review the current speed.';
  return agv.commandReason('set_speed', review.value);
});
const speedContext = computed(() => [
  agv.state.executor_boot, agv.state.executor_session, agv.state.stop_generation,
  agv.state.connection_id, agv.state.owner, agv.haltRevision,
]);
watch(speedContext, (next, previous) => {
  if (next.some((value, index) => value !== previous[index])) cancelSpeed();
}, { flush: 'sync' });
watch(tab, value => { if (value !== 'speed') cancelSpeed(); });
function cancelSpeed() {
  speedReview.value = null;
  speedOperator.value = '';
}
function reviewSpeed(value, id = 'set_speed') {
  if (id === 'set_speed') {
    value = typedSpeed();
    if (!Number.isFinite(value)) return;
  }
  if (agv.commandReason('set_speed', value)) return;
  speedReview.value = { value, id, executor_boot: agv.state.executor_boot,
    executor_session: agv.state.executor_session, stop_generation: agv.state.stop_generation,
    connection_id: agv.state.connection_id, executor_owner: agv.state.owner };
  if (typeof agv.state.dev_mode === 'boolean' && !agv.stale) { speedOperator.value = "Dev console"; return confirmSpeed(); }
  nextTick(() => speedHeading.value?.focus());
}
function confirmSpeed() {
  if (!speedReview.value || !speedOperator.value.trim() || confirmSpeedReason.value) return;
  const { id, ...review } = speedReview.value;
  const operator = speedOperator.value.trim();
  cancelSpeed();
  void agv.post({ ...review, action: 'wired_speed', command: 'set_speed', operator, confirmed: true,
    confirmed_at: Date.now() / 1000 }, id);
}
const extra = computed(() => [...agv.commands.values()].filter(({ name, motion }) =>
  motion && ![...movement, 'resume', 'set_speed', 'call_station'].includes(name)));
const details = computed(() => Object.entries(fieldLabels).filter(([field]) => field in (agv.state.status ?? {})));
const bool = value => value === true ? 'On' : value === false ? 'Off' : 'Unknown';
const stats = computed(() => {
  const report = status.value;
  const faultReport = agv.displayReport;
  const battery = batteryMeter(agv.state, report);
  const speed = report?.actual_speed_m_h;
  const motion = motionText(report);
  const idle = motion === 'Stopped' && report.paused !== true && !linkLost && !agv.state.armed &&
    !agv.state.arming && !activeJob.value && !agv.state.trip && !agv.state.manual_move?.active;
  const actual = speed == null ? 'Unknown' : speedText(speed);
  const counter = standard.value || zero.value;
  const arrived = report?.station_arrival && report.current_station != null && report.current_station === report.target_station;
  return [
    { icon: 'car', label: 'Motion', metrics: [
      { key: 'motion', value: motion, id: 'agv-motion', tone: motion === 'Running' ? 'running' : undefined },
      { key: 'speed', label: 'Actual speed', value: actual, direction: speed ? speed < 0 ? 'Reverse' : 'Forward' : null },
    ] },
    { icon: counter ? 'hashtag' : 'map-marker', label: counter ? 'Stop counter' : agv.state.position_lost ? 'Reported station' : 'Station', metrics: counter
      ? [{ key: 'counter', value: report?.current_station ?? 'Unknown' }]
      : [{ key: 'current', value: stationLabel(report?.current_station, true) },
        { key: 'target', value: arrived ? (agv.state.position_lost ? 'Check position' : 'Arrived') : stationLabel(report?.target_station, true), target: !arrived, note: arrived }],
        note: counter || arrived ? null : 'Current → target' },
    { icon: 'bolt', label: 'Battery', metrics: [
      { key: 'battery', value: battery.ratio == null ? 'Unknown' : report.battery_percent + '%',
        tone: battery.tone === 'red' ? 'failed' : battery.tone === 'green' ? 'done' : undefined },
    ],
    warning: battery.tone === 'red' ? (idle ? 'Low battery. Charge the AGV.' : 'Low battery.') : null },
    { icon: 'exclamation-circle', label: 'Fault', metrics: [
      { key: 'fault', value: faultReport ? faultText(faultReport) : 'Unknown', tone: faultReport?.fault_code ? 'failed' : undefined },
    ] },
  ];
});

function stationLabel(station, showNumber = false) {
  if (station == null) return 'Unknown';
  const name = agv.state.station_profile?.station_labels?.[station];
  const local = station === parking.value ? name ? `Parking · ${name}` : 'Parking' : name;
  return local ? local + (showNumber ? ` (${station})` : '') : `Station ${station}`;
}

function callLabel(station) {
  if (agv.state.dev_mode === true && agv.state.dev_review && station !== status.value?.current_station) return `Station ${station} · Move anyway`;
  const name = stationLabel(station);
  const action = name === `Station ${station}` ? `Call station ${station}` : `Call station ${station} · ${name}`;
  return action + (station === status.value?.current_station && stationMode.value ? ' · Current' : '');
}

function stationReason(station) {
  if (rangeReason.value && station > learnedMaximum.value) return rangeReason.value;
  return agv.commandReason('call_station', station);
}

function stationReasonId(station) {
  const reason = stationReason(station);
  if (reason && reason === rangeReason.value) return 'agv-range-warning';
  if (reason && reason === callReason.value) return 'agv-station-call-reason';
}

function label(name) {
  return agv.commands.get(name)?.label ?? name;
}

async function refreshPorts() {
  if (portsBusy.value) return;
  portsBusy.value = true;
  try { await agv.refreshPorts(); }
  finally { portsBusy.value = false; }
}

function changeTransport(mode) {
  agv.changeTransport(mode);
  if (mode === 'serial') void refreshPorts();
}

function requestSilence(event) {
  event.preventDefault();
  if (!agv.busy && !agv.operatorReadOnly) void agv.post({ action: 'silence', silent: !agv.state.silent }, 'silence');
}

</script>

<template>
  <div data-ui="agv.page" class="agv-page min-w-0">
    <Tabs v-model:value="tab" :show-navigators="false" class="page-tabs">
      <TabList data-ui="agv.bluetooth.tabs" :pt="{ tabList: { 'aria-label': 'AGV panels' } }">
        <Tab data-ui="agv.bluetooth.wiredtab" value="overview">Overview</Tab>
        <Tab data-ui="agv.tabs.stations" value="stations">Stations &amp; move
          <Badge v-if="(!standard && rangeReason) || operatorCheck || agv.state.quality_alarm" value="Warning" severity="warn" />
        </Tab>
        <Tab data-ui="agv.tabs.connection" value="connection">Connection
          <Badge v-if="linkLost || agv.stale || agv.serviceError || agv.state.error || agv.frameError || agv.portError" value="Warning" severity="warn" />
        </Tab>
        <Tab data-ui="agv.tabs.speed" value="speed">Speed &amp; settings
          <Badge v-if="agv.state.stop_unconfirmed || (agv.state.connected && (agv.state.status?.fault_code || agv.state.status?.obstacle_stop))" value="Warning" severity="warn" />
        </Tab>
        <Tab data-ui="agv.bluetooth.tab" value="bluetooth">Bluetooth
          <Badge v-if="agv.state.bluetooth_block || bluetoothWarning" value="Warning" severity="warn" />
        </Tab>
        <Tab data-ui="agv.tabs.details" value="details">Machine details &amp; log
          <Badge v-if="agv.journal.log_gap || evidenceFaults.length" value="Warning" severity="warn" />
        </Tab>
      </TabList>
      <section data-ui="agv.status.panel" class="my-2 grid grid-cols-[repeat(auto-fit,minmax(min(100%,11.5rem),1fr))] gap-[.65rem]" aria-label="AGV readouts">
        <Card v-for="tile in stats" :key="tile.label" class="min-w-0 [--p-card-background:var(--p-operator-canvas)] [--p-card-body-padding:.7rem]" role="presentation">
          <template #content>
            <div class="flex items-center justify-between gap-[.4rem] text-[.8125rem] font-bold tracking-[.04em] text-muted-color uppercase">
              {{ tile.label }}
              <span class="shrink-0" aria-hidden="true"><i :class="'pi pi-' + tile.icon" /></span>
            </div>
            <div v-for="metric in tile.metrics" :key="metric.key" data-ui="agv.status.metric" :data-ui-key="metric.key"
              :id="metric.id" class="stats-value" :class="{ 'stats-secondary': metric.label || metric.note, 'stats-target': metric.target }" :data-state="metric.tone">
              <template v-if="metric.target">→ </template><template v-else-if="metric.label">{{ metric.label }} · </template>
              <span v-if="metric.key === 'speed'" class="whitespace-nowrap">{{ metric.value }}</span><template v-else>{{ metric.value }}</template>
              <template v-if="metric.direction"> · {{ metric.direction }}</template>
            </div>
            <small v-if="tile.note">{{ tile.note }}</small>
            <Message v-if="tile.warning" severity="error" variant="simple">{{ tile.warning }}</Message>
          </template>
        </Card>
      </section>
      <div class="tab-workspace">
        <div class="agv-main">
          <Message v-if="agv.state.bluetooth_block" severity="warn">{{ agv.blockText('bluetooth_block') }}</Message>
          <Message v-if="checkSuccess" data-ui="agv.check.success" severity="success" role="status" :pt="{ transition: { css: false } }">
            {{ checkSuccess }}
            <template v-if="status?.paused === true"> {{ pauseAdvice(agv) }}</template>
          </Message>
          <Card v-if="agv.state.executor_link || operatorCheck || staffTicket || manualVisit || activeJob || evidenceFaults.length || agv.state.quality_alarm"
            class="agv-surface recovery" role="presentation">
            <template v-if="!agv.state.executor_link" #title><h2>AGV recovery</h2></template>
            <template #content>
              <section v-if="agv.state.executor_link" data-ui="agv.recovery" aria-label="AGV recovery" role="status" :class="{ 'recovery-line': !ipc.home }">
                <h3>{{ ipc.title }}</h3><p>{{ ipc.instruction }}</p>
                <ol v-if="ipc.home" class="list-decimal pl-5"><li v-for="(step, i) in ipc.home?.steps" :key="i" data-ui="agv.recovery.step" :data-ui-key="i + 1"
                  :aria-current="i + 1 === ipc.home.step_number ? 'step' : null" class="aria-[current=step]:font-bold">{{ step }}</li></ol>
                <Button v-if="homeOffer" data-ui="agv.recovery.home" label="AGV is at station 1"
                  :disabled="homePending || agv.busy" @click="confirmDevHome" />
                <p v-else-if="ipc.home?.step === 'confirm_home'">On the IPC screen, hold {{ ipc.home.dev_home?.offer ? 'AGV is at station 1' : 'Confirm station 1' }} for 1 second.</p>
                <p v-if="devHome?.reason"><strong>Station 1 without a search</strong> · {{ devHome.reason }}</p>
                <p v-if="devHome && homeError">{{ homeError }}</p>
                <p v-if="ipc.panel">{{ ipc.panel }}</p><strong>{{ ipc.line }}</strong></section>
              <Message v-if="agv.state.quality_alarm" severity="warn">{{ agv.state.quality_alarm.reason }}</Message>
              <Message v-for="fault in evidenceFaults" :key="fault" severity="error">{{ fault }}</Message>
              <section v-if="operatorCheck || staffTicket" data-ui="agv.check.panel" aria-labelledby="agv-operator-check">
                <h3 id="agv-operator-check">Operator check</h3>
                <Message v-if="operatorCheck" severity="warn" :pt="{ transition: { css: false } }">{{ checkSummary }}</Message>
                <!-- The IPC gives the records to close. Then one press closes all of them. -->
                <Unblock v-if="agv.state.executor_link && !agv.operatorReadOnly && agv.state.dev_holds?.nonce" :agv="agv" card />
                <template v-else-if="staffTicket || !operatorCheck?.technician && !evidenceFaults.length">
                  <section v-if="checkReview" data-ui="agv.check.review" aria-labelledby="agv-check-heading" class="my-3">
                    <p id="agv-check-heading" ref="checkHeading" tabindex="-1">
                      <template v-if="!agv.managedLink && agv.state.position_lost">I have re-homed the AGV and verified it is stopped at station 1.</template>
                      <template v-else>I looked at the AGV and it is {{ checkReview.description }}.</template>
                      {{ visitCheck ? 'End this station visit?' : 'Confirm this safe hold?' }}</p>
                    <div class="controls mt-2">
                      <OperatorButton primary data-ui="agv.check.abort" id="abort-station"
                        :label="!agv.managedLink && agv.state.position_lost ? 'Confirm re-home' : visitCheck ? 'End visit' : 'Confirm safe hold'"
                        :why="checkBlocked" :outcome="agv.feedback('abort-station')" @press="abortVisit" />
                      <OperatorButton outlined data-ui="agv.check.back" id="check-back" label="Back" @press="backToLocation" />
                    </div>
                  </section>
                  <template v-else>
                    <p v-if="agv.state.dev_mode !== true && (!agv.managedLink || !staffTicket)" class="my-2">Walk over and look where the AGV is.</p>
                    <p v-if="!checkLocation && !checkBlocked">{{ checkWait }}</p>
                    <p v-if="checkBlocked && !staffTicket">{{ checkBlocked }}</p>
                    <div class="controls my-2">
                      <OperatorButton v-if="staffTicket" :key="agv.stopKey" outlined id="observe-staff-stop" data-ui="agv.stop.staff"
                        :label="robotRequired ? 'I see that the AGV and the UR10e have stopped · Unblock' : 'I see that the AGV has stopped · Unblock'"
                        :why="agv.busy ? 'Wait for the current request.' : ''"
                        :outcome="agv.feedback('staff-stop')" @press="unblock" />
                      <OperatorButton v-if="checkLocation && !checkBlocked" primary urgent data-ui="agv.check.location"
                        id="check-location" :label="'It\'s ' + checkLocation.description" @press="reviewLocation" />
                    </div>
                  </template>
                </template>
                <p v-if="operatorCheck?.earlier_location" class="text-sm text-muted-color">
                  Last observed location {{ operatorCheck.location ?? 'unknown' }} · Earlier observed location {{ operatorCheck.earlier_location }}
                </p>
              </section>
              <div v-if="manualVisit && !visitCheck">
                <Message severity="info" variant="simple" role="status">{{ visitSummary }} {{ agv.blockText('visit', manualVisit.result?.error || manualVisit.doubt) }}</Message>
              </div>
              <Disclosure v-else-if="activeJob && !manualVisit" toggle-id="agv.job.info"><template #heading>Current job · {{ activeJob.state }}</template>{{ activeJob.job_id }}</Disclosure>
            </template>
          </Card>
          <TabPanels data-ui="agv.controls.panel">
            <TabPanel value="overview" class="grid items-start gap-4 min-[80rem]:grid-cols-2">
              <Card class="agv-surface" role="presentation">
                <template #title><h2>AGV status</h2></template>
                <template #content>
                  <OperatorButton id="show-holds" data-ui="agv.holds.open" :label="(agv.state.dev_mode === true && agv.state.dev_holds ? 'IPC locks' : 'Console locks') + ' · ' + (holds?.items.length || 0) + ' · Stations & move'" @press="tab = 'stations'" />
                  <p v-if="status">AGV mode · {{ modes[status.mode] ?? 'unknown' }} · {{ standard ? 'Stop line' : 'Station' }} arrival {{ bool(status.station_arrival) }}</p>
                  <p v-else>{{ age }}</p>
                  <p v-if="status">Obstacle {{ bool(status.obstacle_stop) }} · AGV Stop {{ bool(status.command_stop) }} · Pause {{ bool(status.paused) }}</p>
                  <Disclosure v-if="agv.state.connected && agv.state.link_quality" toggle-id="agv.link.info"><template #heading>AGV link details</template>{{ linkQualityText(agv.state.link_quality) }}</Disclosure>
                </template>
              </Card>
              <PowerCard v-if="agv.state.executor_link && tab === 'overview'" :read-only="agv.operatorReadOnly" />
              <Card v-if="agv.state.executor_link && tab === 'overview'" data-ui="agv.battery.history" class="agv-surface col-span-full" role="presentation">
                <template #title><h2>Battery history</h2></template>
                <template #content><AgvBatteryHistory :level="status?.battery_percent" :bms="agv.state.battery_bms"
                  :floor="agv.state.battery_floor ?? undefined" /></template>
              </Card>
            </TabPanel>
            <TabPanel value="stations" class="agv-main">
              <Card data-ui="agv.call.panel" class="panel agv-surface" aria-labelledby="stations-title">
                <template #title>
                  <div class="flex flex-wrap items-center justify-between gap-2">
                    <h2 id="stations-title">Stations</h2>
                    <div v-if="showBeep" class="text-base font-normal">
                  <Button data-ui="agv.beep" :label="agv.state.beep_muted ? 'Unmute' : 'Mute beep'"
                    :disabled="beepPending" @click="toggleBeep" />
                  <span role="status">{{ agv.state.beep_muted ? 'Beep muted' : '' }} {{ beepError }}</span>
                    </div>
                  </div>
                </template>
                <template #content>
                <div v-if="holds">
                  <div v-for="item in holds.items" :key="item.id" class="lock-row">
                    <div><strong>{{ lockCause(item) }}</strong> {{ item.remedy }}
                      <span v-if="(!item.reset || item.id === 'pause' && stopUnconfirmed) && nextCheck(item) !== item.remedy"> {{ nextCheck(item) }}</span>
                    </div>
                    <OperatorButton v-if="item.reset && (item.id !== 'pause' || !stopUnconfirmed)" :id="'reset-' + item.id" data-ui="agv.holds.reset" :data-ui-key="item.id"
                      :label="({pause:'Release Pause', receipts:'Mark reviewed', take_back_control:'Disarm and release control', staff_stop:'Check Stop'})[item.id] || 'Reset'" @press="reviewHold(item)" />
                  </div>
                  <Disclosure class="text-sm" toggle-id="agv.lock.info"><template #heading>Lock details · {{ holds.items.length }}</template>
                    <p v-for="item in holds.items" :key="item.id">{{ item.id }} · {{ item.cause }} · {{ item.since }} · {{ item.path }} · {{ item.remedy }}</p>
                    <OperatorButton id="hold-copy" data-ui="agv.holds.copy" label="Copy details" @press="copyHolds(holds)" />
                  </Disclosure>
                  <div v-if="holdReview" role="dialog" class="absolute z-10 rounded-lg border bg-surface-0 p-3 shadow-xl dark:bg-surface-900">
                    <p>{{ holdReview.cause }} · {{ holdReview.reset }}</p>
                    <p v-if="holdReview.id === 'staff_stop'">Confirm only if you see that the AGV and the UR10e have stopped.</p>
                    <OperatorButton :motion="holdReview.id === 'pause'" id="hold-confirm" data-ui="agv.holds.confirm" :label="resetLabel(holdReview)" @press="resetHold" />
                    <OperatorButton id="hold-cancel" data-ui="agv.holds.cancel" label="Cancel" @press="holdReview = null" /></div>
                  <p role="status">{{ holdResult || agv.feedback('hold-reset')?.text }}</p></div>
                <p v-if="standard">{{ stationCallRequired }}</p>
                <p v-if="!standard">{{ stationReport(latestStation, agv.unmanagedLink) }}</p>
                <p v-if="agv.manualTravel" data-ui="agv.call.window">
                  <template v-if="agv.isolatedTrack">
                    The IPC has no tank or equipment signals. Before each call on the line tape, check that the arm is folded. Look at the path and the tank equipment. The IPC uses the last AGV report for the battery check.
                  </template>
                  <template v-if="manualDeadline">Manual travel ends at {{ manualDeadline }} (local time).</template>
                  <template v-else>No end date for wired travel.</template>
                  Draft battery minimum {{ agv.state.executor_health.manual_travel_min_battery }}%.
                </p>
                <Message v-if="!standard && rangeReason" id="agv-range-warning" data-ui="agv.call.range.warning" severity="warn">
                  {{ rangeReason }}
                </Message>
                <Message v-if="!standard && callReason" id="agv-station-call-reason" data-ui="agv.call.reason" severity="info">Station calls blocked. {{ callReason }}</Message>
                <div v-if="!manualVisit && !activeJob && !agv.stationStarting && status?.stopped !== false && agv.state.manual_visit_history">
                  {{ agv.state.manual_visit_history.refused ? 'Last station visit refused' :
                    agv.state.manual_visit_history.operator_check ? 'Station visit aborted' : 'Last successful station visit' }}
                  <Disclosure class="text-sm" toggle-id="agv.visit.info"><template #heading>Visit details</template>{{ agv.state.manual_visit_history.id }}</Disclosure>
                  <p v-if="agv.state.manual_visit_history.refused">Call to station {{ agv.state.manual_visit_history.station }} refused.
                    {{ agv.blockText('refused', agv.state.manual_visit_history.refused) }}</p>
                </div>
                <OperatorButton v-if="agv.manualTravel && agv.pausedTarget != null && !callReason"
                  motion id="resume" data-ui="agv.call.resume" label="Resume" :outcome="agv.feedback('resume')"
                  @press="requestStation(agv.pausedTarget, 'resume')" />
                <OperatorButton v-if="agv.state.dev_mode === true && agv.state.dev_review" data-ui="agv.call.remote" id="remote-review" label="Hand remote · Move anyway" @press="confirmation = { review: agv.state.dev_review, station: 0 }" />
                <section v-if="confirmation" :role="confirmation.review ? 'dialog' : undefined" :class="confirmation.review && 'absolute z-10 rounded-lg border bg-surface-0 p-3 shadow-xl dark:bg-surface-900'" data-ui="agv.call.attestation" aria-labelledby="station-confirmation-heading">
                  <h3 v-if="confirmation.review" id="station-confirmation-heading" ref="confirmationHeading" tabindex="-1">{{ confirmation.station ? 'Station ' + confirmation.station : 'One hand remote trip' }} · Joints (rad): {{ confirmation.review.joints.map(angle => Number(angle.toFixed(4))).join(', ') }}</h3>
                  <template v-else>
                  <h3 id="station-confirmation-heading" ref="confirmationHeading" tabindex="-1">
                    {{ confirmation.control === 'resume' ? 'Confirm Resume to station' : 'Confirm station' }} {{ confirmation.station }}
                  </h3>
                  <p>I am at the e-stop, the arm is folded, and the path and tank equipment are clear.</p>
                  <p v-if="agv.isolatedTrack">My observation of the folded arm applies to this station call only.</p>
                  </template>
                  <div class="field-row">
                    <OperatorButton explain motion id="confirm-station" data-ui="agv.call.confirm"
                      :label="confirmation.review ? 'Move anyway' : confirmation.control === 'resume' ? 'Confirm and resume' : 'Confirm and call'"
                      :why="confirmation.station ? confirmedStationReason : ''" @press="confirmation.review ? (!confirmation.station || agv.manualTravel && !confirmedStationReason) && approveMove(confirmation) : confirmStation()" />
                    <OperatorButton explain id="cancel-station" data-ui="agv.call.cancel" label="Cancel" @press="confirmation = null" />
                  </div>
                </section>
                <Message v-if="moveError" severity="error">{{ moveError }}</Message>
                <div v-if="!standard" data-ui="agv.call.grid" class="station-grid my-[.65rem] grid grid-cols-[repeat(auto-fit,minmax(min(100%,7rem),1fr))] gap-[.45rem]">
                  <OperatorButton explain :motion="!agv.manualTravel" data-ui="agv.call.station" :data-ui-key="station" v-for="station in stations" :id="'station-' + station" :key="station"
                    :label="callLabel(station)"
                    :current="station === status?.current_station && stationMode"
                    :why="stationReason(station)" :why-id="stationReasonId(station)"
                    :outcome="agv.feedback('station-' + station)"
                    @press="requestStation(station, 'station-' + station)" />
                </div>
                <OperatorButton explain :motion="!agv.manualTravel" v-if="!standard" data-ui="agv.call.parking" :id="'station-' + parking" class="parking-call mt-[.65rem] border-t border-section pt-[.65rem]"
                  :label="callLabel(parking)"
                  :current="parking === status?.current_station && stationMode"
                  :why="stationReason(parking)" :why-id="stationReasonId(parking)"
                  :outcome="agv.feedback('station-' + parking)"
                  @press="requestStation(parking, 'station-' + parking)" />
                <div v-if="agv.commands.has('call_station') && !standard && !zero" class="field-row">
                  <label for="agv-manual-station">Manual station number{{ maximum ? ` (1–${maximum})` : '' }}
                    <InputText data-ui="agv.call.number" id="agv-manual-station" v-model="agv.form.station" inputmode="numeric" fluid
                      @keydown.up.prevent="stepEntry('station', 1)" @keydown.down.prevent="stepEntry('station', -1)" />
                    <small>Enter the target station or select it above.</small>
                  </label>
                  <OperatorButton explain motion data-ui="agv.call.submit" id="call_station" label="Call station" :why="agv.commandReason('call_station', typedStation())"
                    :outcome="agv.feedback('call_station')" @press="requestStation()" />
                </div>
              </template>
              </Card>
            </TabPanel>
            <TabPanel value="connection">
              <Card data-ui="agv.link.panel" class="panel agv-surface">
                <template #title><h2>Connection</h2></template>
                <template #content>
                  <p v-if="!agv.unmanagedLink" role="status">
                    {{ agv.managedLink ? agv.connectionLabel : 'Wait for the IPC to report its AGV link.' }}
                  </p>
                  <template v-else>
                  <Message v-if="agv.connectionLocked" severity="info" :pt="{ root: { id: 'link-lock', class: 'link-lock', role: 'note', 'aria-live': 'off' } }">{{ agv.connectionLocked }}</Message>
                  <p v-if="agv.form.mode !== 'wired'">{{ agv.connectionState }}<template v-if="agv.state.connected"> · {{ agv.state.settings?.mode === 'simulator' ? 'Simulator' : 'Serial AGV' }}</template></p>
                  <label id="agv-mode-label" for="agv-mode">AGV link · Select the connection to use.</label>
                  <Select input-id="agv-mode" aria-labelledby="agv-mode-label" :pt="{ label: { 'data-ui': 'agv.link.transport', 'aria-describedby': 'link-lock' } }"
                    :model-value="agv.form.mode" :options="transports" option-label="label" option-value="value" fluid
                    :disabled="Boolean(agv.connectionLocked)" @update:model-value="changeTransport" />
                  <div v-if="agv.form.mode === 'serial'" class="port-picker">
                    <div class="port-field">
                      <label id="agv-port-label" for="agv-port">Port · Select the AGV adapter.</label>
                      <Select input-id="agv-port" v-model="agv.form.port" aria-labelledby="agv-port-label"
                        :pt="{ label: { 'data-ui': 'agv.link.port', 'aria-describedby': 'link-lock port-error' } }"
                        :options="portOptions" option-label="label" option-value="value" placeholder="Select a port" fluid
                        :disabled="Boolean(agv.connectionLocked) || !agv.capability?.serial_available" />
                    </div>
                    <div class="control">
                      <Button data-ui="agv.link.ports.refresh" id="agv-refresh-ports" type="button" severity="secondary" label="Refresh ports"
                        :disabled="portsBusy" :aria-busy="portsBusy" aria-describedby="port-refresh-status" @click="refreshPorts" />
                      <span v-if="portsBusy" id="port-refresh-status" class="outcome" data-state="running" role="status">
                        <ProgressSpinner class="field-spinner" aria-hidden="true" />Refreshing ports…
                      </span>
                    </div>
                    <Message v-if="agv.portError" severity="error" :pt="{ root: { id: 'port-error' } }">{{ agv.portError }}</Message>
                  </div>
                  <p v-if="agv.form.mode === 'wired'">{{ agv.isolatedTrack ? 'Supervised wired link' : 'Status only on this link' }}</p>
                  <Accordion class="agv-disclosure">
                    <AccordionPanel data-ui="agv.link.settings" value="settings">
                      <AccordionHeader data-ui="agv.link.settings.toggle">More settings</AccordionHeader>
                      <AccordionContent>
                        <p v-if="agv.form.mode === 'wired'">Port · {{ agv.capability?.wired_port ?? agv.state.wired_port }}</p>
                        <div class="field-row">
                          <label for="agv-address">Address · Use the AGV radio address in hex.
                            <InputText data-ui="agv.link.address" id="agv-address" v-model="agv.form.address" autocomplete="off" spellcheck="false"
                              :placeholder="radioPlaceholder(agv.form.mode, agv.capability?.radio_profile, 'address')"
                              :disabled="Boolean(agv.connectionLocked)" aria-describedby="link-lock" />
                          </label>
                          <label for="agv-channel">Channel · Use the AGV radio channel in hex.
                            <InputText data-ui="agv.link.channel" id="agv-channel" v-model="agv.form.channel" autocomplete="off" spellcheck="false"
                              :placeholder="radioPlaceholder(agv.form.mode, agv.capability?.radio_profile, 'channel')"
                              :disabled="Boolean(agv.connectionLocked)" aria-describedby="link-lock" />
                          </label>
                          <label v-if="agv.form.mode === 'simulator'" for="agv-stations-config">Simulator stations · Enter 0 to 255.
                            <InputText data-ui="agv.link.simulator.stations" id="agv-stations-config" v-model="agv.form.stations" inputmode="numeric" fluid
                              :disabled="Boolean(agv.connectionLocked)" aria-describedby="link-lock"
                              @keydown.up.prevent="stepEntry('stations', 1)" @keydown.down.prevent="stepEntry('stations', -1)" />
                          </label>
                        </div>
                      </AccordionContent>
                    </AccordionPanel>
                  </Accordion>
                  </template>
                  <Message v-if="agv.frameError" severity="warn" :pt="{ root: { role: 'status', 'aria-live': 'polite' } }">{{ agv.frameError }}</Message>
                  <template v-if="agv.state.connected && agv.state.settings.mode === 'simulator'">
                    <label class="check" for="agv-silence">
                      <ToggleSwitch input-id="agv-silence" :model-value="Boolean(agv.state.silent)" :disabled="agv.operatorReadOnly || agv.busy"
                        :pt="{ input: { 'data-ui': 'agv.link.silence', 'aria-describedby': (sharedLinkReason || 'agv-silence-why') + ' agv-silence-outcome', onClick: requestSilence } }" />
                      Simulate a silent link
                    </label>
                    <small v-if="!sharedLinkReason" id="agv-silence-why" class="outcome">{{ agv.busy ? 'Wait for the current request.' : '' }}</small>
                    <p id="agv-silence-outcome" class="outcome" :data-state="agv.feedback('silence')?.tone">
                      <ProgressSpinner v-if="agv.feedback('silence')?.pending" class="field-spinner" aria-hidden="true" />
                      <StateIcon v-else :tone="agv.feedback('silence')?.tone" />{{ agv.feedback('silence')?.text }}
                    </p>
                </template>
                <label for="agv-sound" class="check">
                  <ToggleSwitch :pt="{ input: { 'data-ui': 'agv.link.sound' } }" input-id="agv-sound" :model-value="agv.sound" @update:model-value="agv.setSound" />
                  Sound an alert for a late AGV report or a new fault
                </label>
                <div class="controls">
                  <OperatorButton explain data-ui="agv.read.command" :data-ui-key="name" v-for="name in inquiry" :id="name" :key="name" :label="name === 'query_status' ? 'Query status' : 'Read speed'" :primary="name === 'query_status'"
                    :why="agv.commandReason(name)" :why-id="sharedLinkReason" :outcome="agv.feedback(name)" @press="agv.send(name)" />
                </div>
                </template>
              </Card>
            </TabPanel>
            <TabPanel value="speed" class="agv-main">
              <Card data-ui="agv.movement.panel" class="panel agv-surface movement" :data-armed="Boolean(agv.armed)">
                <template #title><h2>Movement and speed</h2></template>
                <template #content>
                  <p v-if="agv.isolatedTrack">The UR10e is disconnected. Check the folded arm at the e-stop before each station call.</p>
                  <p v-else-if="agv.state.executor_link">The IPC checks travel. Open Config. Select Travel pose to check the arm position.</p>
                  <p v-else-if="agv.state.robot_interlock">The arm must be in the travel pose. Open Config. Select Travel pose.</p>
                  <p v-else-if="agv.state.robot_interlock === false">This link does not check the arm position. Check it before a trip.</p>
                  <p v-if="!speedCap">You cannot set the speed on this link. Check the IPC link in Connection.</p>
                  <div v-if="speedCap && agv.commands.has('set_speed')" class="field-row">
                    <label for="agv-speed">Set speed (500–{{ speedCap }} m/h)
                      <InputText data-ui="agv.speed.input" id="agv-speed" v-model="agv.form.speed" inputmode="numeric" fluid
                        @keydown.up.prevent="stepEntry('speed', 1)" @keydown.down.prevent="stepEntry('speed', -1)" />
                      <small>Enter a whole number or select a speed below.</small>
                    </label>
                    <OperatorButton explain data-ui="agv.speed.set" id="set_speed" label="Set speed" :why="agv.commandReason('set_speed', typedSpeed())"
                      :outcome="agv.feedback('set_speed')" @press="reviewSpeed()" />
                  </div>
                  <div v-if="speedCap && agv.commands.has('set_speed')" class="controls">
                    <OperatorButton explain data-ui="agv.speed.preset" :data-ui-key="speed" v-for="speed in [500, 1000, 1500]" :id="'speed-' + speed" :key="speed" :label="speedText(speed)"
                      :why="agv.commandReason('set_speed', speed)" :outcome="agv.feedback('speed-' + speed)"
                      @press="reviewSpeed(speed, 'speed-' + speed)" />
                  </div>
                  <div v-if="speedCap" class="controls">
                    <OperatorButton explain data-ui="agv.speed.read" id="wired-read-speed" label="Read speed"
                      :why="agv.commandReason('read_speed')" :outcome="agv.feedback('wired-read-speed')"
                      @press="agv.send('read_speed', 'wired-read-speed')" />
                  </div>
                  <section v-if="speedReview" id="wired-speed-review" data-ui="agv.speed.review" aria-labelledby="wired-speed-heading">
                    <h3 id="wired-speed-heading" ref="speedHeading" tabindex="-1">Set AGV speed to {{ speedText(speedReview.value) }}</h3>
                    <p>I am at the physical e-stop. The AGV is stopped and disarmed. The arm, path and equipment are clear.</p>
                    <label for="wired-speed-operator">Operator name · Enter your name for the speed record.</label>
                    <InputText id="wired-speed-operator" v-model="speedOperator" data-ui="agv.speed.operator" maxlength="80" autocomplete="off" />
                    <div class="controls">
                      <OperatorButton explain id="wired-speed-confirm" data-ui="agv.speed.confirm" label="Confirm and set speed"
                        :why="confirmSpeedReason || (!speedOperator.trim() ? 'Enter the operator name.' : '')"
                        @press="confirmSpeed" />
                      <OperatorButton explain id="wired-speed-cancel" data-ui="agv.speed.cancel" label="Cancel" @press="cancelSpeed" />
                    </div>
                  </section>
                  <div class="controls">
                    <template v-for="name in movement" :key="name">
                      <OperatorButton explain motion data-ui="agv.movement.command" :data-ui-key="name" v-if="agv.commands.has(name)" :id="name" :label="label(name)"
                        :why="agv.commandReason(name)" :outcome="agv.feedback(name)" @press="agv.send(name)" />
                    </template>
                  </div>
                  <Accordion v-if="extra.length" class="agv-disclosure">
                    <AccordionPanel data-ui="agv.movement.extra" value="more">
                      <AccordionHeader data-ui="agv.movement.extra.toggle">More commands</AccordionHeader>
                      <AccordionContent>
                        <div class="controls">
                          <OperatorButton explain motion data-ui="agv.movement.extra.command" :data-ui-key="command.name" v-for="command in extra" :id="command.name" :key="command.name" :label="command.label"
                            :why="agv.commandReason(command.name)" :outcome="agv.feedback(command.name)" @press="agv.send(command.name)" />
                        </div>
                      </AccordionContent>
                    </AccordionPanel>
                  </Accordion>
                </template>
              </Card>
            </TabPanel>
            <TabPanel value="bluetooth">
              <AgvBluetooth v-if="tab === 'bluetooth'" :read-only="agv.operatorReadOnly" wired-only
                :dev-mode="agv.state.dev_mode === true && !agv.stale"
                @warning="bluetoothWarning = $event" />
            </TabPanel>
            <TabPanel value="details" class="agv-main">
              <Accordion class="agv-disclosure">
                <AccordionPanel data-ui="agv.status.details" value="details">
                  <AccordionHeader data-ui="agv.status.details.toggle">Machine details</AccordionHeader>
                  <AccordionContent>
                    <p v-if="agv.state.status_time">{{ agv.stale || !agv.state.connected ? 'Last read' : 'Reported' }} {{ localTime(agv.state.status_time) }}</p>
                    <dl class="capabilities">
                      <template v-for="[field, caption] in details" :key="field">
                        <dt data-ui="agv.status.detail.row" :data-ui-key="field">{{ (agv.state.status.mode === 0 && field === 'position_units') ? 'Distance to the stop line (units)' : caption }}</dt>
                        <dd>{{ field === 'set_speed_m_h' ? speedText(agv.state.status[field]) : typeof agv.state.status[field] === 'boolean' ? bool(agv.state.status[field]) : agv.state.status[field] }}</dd>
                      </template>
                    </dl>
                  </AccordionContent>
                </AccordionPanel>
              </Accordion>
              <Disclosure data-ui="agv.jobs.recent" v-if="agv.state.recent_jobs?.length" toggle-id="agv.jobs.toggle">
                <template #heading>Recent client jobs</template>
                <ul>
                  <li data-ui="agv.jobs.item" :data-ui-key="job.job_id" v-for="job in agv.state.recent_jobs" :key="job.job_id">
                    {{ ownerLabel(job.client_name) }} · {{ job.job_id }} · {{ job.state }}
                  </li>
                </ul>
              </Disclosure>
              <Disclosure data-ui="agv.raw.activity" v-if="agv.state.recent_raw?.length" toggle-id="agv.raw.activity.toggle">
                <template #heading>Recent developer commands</template>
                <ul>
                  <li data-ui="agv.raw.activity.item" :data-ui-key="entry.id" v-for="entry in agv.state.recent_raw" :key="entry.id">
                    {{ localTime(entry.utc) }} · {{ entry.client_name }} · {{ entry.command }} · {{ entry.outcome }}
                  </li>
                </ul>
              </Disclosure>
              <Disclosure data-ui="agv.raw.settings" v-if="agv.state.raw_settings?.length" toggle-id="agv.raw.settings.toggle">
                <template #heading>Developer speed changes</template>
                <ul>
                  <li data-ui="agv.raw.settings.item" :data-ui-key="setting.id" v-for="setting in agv.state.raw_settings" :key="setting.id">
                    {{ setting.before }} → {{ setting.after }} m/h · {{ setting.undone ? 'Restored' : (setting.outcome ?? 'Pending verification') }}
                    · Snapshot {{ setting.id }}
                  </li>
                </ul>
              </Disclosure>
              <AgvRecord :agv="agv" />
            </TabPanel>
          </TabPanels>
        </div>
      </div>
    </Tabs>
  </div>
</template>

<style scoped>
.agv-surface { padding: 0; }
.agv-surface h2 { margin: 0; }
.station-grid :deep(button), .parking-call :deep(button) { min-height: 44px; overflow-wrap: anywhere; }
.station-grid :deep(button) { width: 100%; }
.recovery { --p-card-body-padding: .7rem 1rem; }
.recovery-line, .lock-row { display: flex; align-items: center; flex-wrap: wrap; gap: .25rem .75rem; }
.recovery-line > * { margin: 0; }
.recovery-line strong { margin-inline-start: auto; font-size: .9375rem; }
.lock-row { margin-block-end: .3rem; }
.lock-row > div:first-child { flex: 1 1 26rem; }
details { margin-block: .35rem; overflow-wrap: anywhere; }
summary { cursor: pointer; color: var(--p-operator-muted); font-weight: 600; }
.stats-value { font-size: 1.4rem; line-height: 1.22; font-weight: 700; overflow-wrap: anywhere; }
.stats-target { display: inline; }
.stats-value:has(+ .stats-target) { display: inline; margin-inline-end: .25em; }
.stats-secondary { font-size: .95rem; font-weight: 600; color: var(--p-operator-muted); }
.link-lock { margin-block-end: .5rem; }
.agv-disclosure { margin-top: .65rem; }
.port-field { flex: 1 1 12rem; }
.outcome:empty { display: none; }
.field-spinner { width: 1em; height: 1em; margin: 0 .4em 0 0; vertical-align: -.14em; }
</style>
