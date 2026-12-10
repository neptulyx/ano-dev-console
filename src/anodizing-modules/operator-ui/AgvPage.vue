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
import Tag from 'openvue/tag';
import ToggleSwitch from 'openvue/toggleswitch';
import OperatorButton from './OperatorButton.vue';
import StateIcon from './StateIcon.vue';
import AgvRecord from './AgvRecord.vue';
import AgvBluetooth from './AgvBluetooth.vue';
import AgvBatteryHistory from './AgvBatteryHistory.vue';
import { request, simulationEnabled } from './api';
import { commandNumber } from './commandNumber';
import { usePageTab } from './usePageTab';
import { batteryMeter } from '../app/anodizing_web/agv_assets/indicators.mjs';
import { learnedRange, ownerLabel, stationReport, teachStations } from './agvFeedback';
import {
  faultText, fieldLabels, linkQualityText, localTime, modes, motionText, speedText, stationCallRequired,
  radioPlaceholder, stationLimit,
} from '../app/anodizing_web/web/agv-record.mjs';

const { agv, linkLost } = defineProps({
  agv: { type: Object, required: true },
  linkLost: Boolean,
});
const tab = usePageTab('agv', ['overview', 'stations', 'connection', 'speed', 'bluetooth', 'details']);
const urState = ref(null);
watch(tab, (value, _, onCleanup) => {
  if (value !== 'details') return;
  let active = true;
  let timer;
  async function refreshUrStatus() {
    const state = await request('/api/ur-power', null, 3000).catch(() => null);
    if (!active) return;
    urState.value = state;
    timer = setTimeout(refreshUrStatus, 1500);
  }
  onCleanup(() => {
    active = false;
    clearTimeout(timer);
    urState.value = null;
  });
  void refreshUrStatus();
}, { immediate: true });
const bluetoothWarning = ref(false);
watch(tab, value => { if (value !== 'bluetooth') bluetoothWarning.value = false; });
const status = computed(() => agv.freshReport);
const standard = computed(() => status.value?.mode === 0);
const maximum = computed(() => agv.maximumStation);
const manualDeadline = computed(() => agv.manualTravel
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
  nextTick(() => confirmationHeading.value?.focus());
}

function stepEntry(field, direction) {
  const raw = agv.form[field];
  const value = raw === '' ? 0 : commandNumber(raw, 0, Number.MAX_SAFE_INTEGER);
  if (Number.isFinite(value)) agv.form[field] = String(Math.max(0, value + direction));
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
const operatorCheck = computed(() => {
  const check = agv.state.operator_check;
  return check && (check.technician || (!agv.state.programme_motion_block && check.run_id == null)) ? check : null;
});
const checkReview = ref(null);
const checkHeading = ref(null);
const unsure = ref(false);
const checkSuccess = ref('');
const staffReview = ref(null);
const staffHeading = ref(null);
const stopUnconfirmed = computed(() => agv.stopStarting || agv.state.stop_unconfirmed || agv.state.executor_stop?.confirmed === false);
const staffTicket = computed(() => {
  const { state } = agv;
  return !agv.operatorReadOnly && state.staff_stop_available && state.executor_reachable &&
    state.executor_session && state.armed === false && !state.arming && !state.executor_job &&
    !agv.stopStarting && stopUnconfirmed.value ? state.staff_stop_ticket : null;
});
watch([() => agv.haltRevision, () => agv.state.executor_boot, () => agv.state.executor_session,
  () => agv.state.stop_generation, () => agv.state.connection_id, () => staffTicket.value?.stop_id,
  () => staffTicket.value?.generation], () => { staffReview.value = null; }, { flush: 'sync' });

function reviewStaffStop() {
  if (!staffTicket.value || agv.busy) return;
  const { state } = agv;
  staffReview.value = {
    stop_id: staffTicket.value.stop_id, ticket_generation: staffTicket.value.generation,
    connection_id: state.connection_id, executor_boot: state.executor_boot,
    executor_session: state.executor_session, stop_generation: state.stop_generation,
  };
  nextTick(() => staffHeading.value?.focus());
}

function confirmStaffStop() {
  const review = staffReview.value;
  staffReview.value = null;
  if (!review || !staffTicket.value || agv.busy) return;
  void agv.post({ ...review, action: 'staff_stop', confirmed: true }, 'staff-stop');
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
  if (agv.state.position_lost && (current !== 1 || arrived !== true)) return null;
  let location, description;
  if (arrived === true && inRange(current)) {
    location = `station ${current}`;
    description = `at ${location}`;
  } else if (check.manual && arrived === false) {
    const between = inRange(current) && inRange(target) && current !== target;
    location = between ? `between stations ${current} and ${target}` : 'between stations';
    description = between ? `between station ${current} and station ${target}` : location;
  } else return null;
  return agv.state.position_lost || check.location === location ? { location, description, arrived } : null;
});
const checkBlocked = computed(() => agv.operatorKeyReason ||
  (agv.state.stop_unconfirmed || agv.state.executor_stop?.confirmed === false ? 'Wait for Stop confirmation.' : '') ||
  (agv.busy ? 'Wait for the current request.' : '') ||
  (!agv.state.executor_session ? 'Waiting for the executor control link.' : '') ||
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
  unsure.value = false;
  checkSuccess.value = '';
}, { flush: 'sync' });

function reviewLocation() {
  if (!checkLocation.value || checkBlocked.value) return;
  unsure.value = false;
  checkReview.value = checkLocation.value;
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

const visitOutcome = computed(() => manualVisit.value?.result?.outcome);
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
  if (agv.capability?.executor_link) return [{ label: 'IPC executor', value: 'wired' }];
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
  return [
    { icon: 'car', label: 'Motion', metrics: [
      { key: 'motion', value: motion, id: 'agv-motion', tone: motion === 'Running' ? 'running' : undefined },
      { key: 'speed', label: 'Actual speed', value: actual, direction: speed ? speed < 0 ? 'Reverse' : 'Forward' : null },
    ] },
    { icon: counter ? 'hashtag' : 'map-marker', label: counter ? 'Stop counter' : 'Station', metrics: counter
      ? [{ key: 'counter', value: report?.current_station ?? 'Unknown' }]
      : [{ key: 'current', value: stationLabel(report?.current_station, true) },
        { key: 'target', value: stationLabel(report?.target_station, true), target: true }], note: counter ? null : 'Current → target' },
    { icon: 'bolt', label: 'Battery', metrics: [
      { key: 'battery', value: battery.ratio == null ? 'Unknown' : report.battery_percent + '%',
        tone: battery.tone === 'red' ? 'failed' : battery.tone === 'green' ? 'done' : undefined },
    ],
    warning: battery.tone === 'red' ? (idle ? 'Low battery. Charge the AGV.' : 'Low battery.') : null },
    { icon: 'exclamation-circle', label: 'Fault', metrics: [
      { key: 'fault', value: faultReport ? faultText(faultReport) : 'Unknown', tone: faultReport?.fault_code ? 'failed' : undefined },
    ], note: 'Controller report' },
  ];
});

function stationLabel(station, showNumber = false) {
  if (station == null) return 'Unknown';
  const name = agv.state.station_profile?.station_labels?.[station];
  const local = station === parking.value ? name ? `Parking · ${name}` : 'Parking' : name;
  return local ? local + (showNumber ? ` (${station})` : '') : `Station ${station}`;
}

function callLabel(station) {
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
      <section data-ui="agv.status.panel" class="my-4 grid grid-cols-[repeat(auto-fit,minmax(min(100%,11.5rem),1fr))] gap-[.65rem]" aria-label="AGV readouts">
        <Card v-for="tile in stats" :key="tile.label" class="min-w-0 [--p-card-background:var(--p-operator-canvas)] [--p-card-body-padding:.7rem]" role="presentation">
          <template #content>
            <div class="flex items-center justify-between gap-[.4rem] text-[.8125rem] font-bold tracking-[.04em] text-muted-color uppercase">
              {{ tile.label }}
              <span class="shrink-0" aria-hidden="true"><i :class="'pi pi-' + tile.icon" /></span>
            </div>
            <div v-for="metric in tile.metrics" :key="metric.key" data-ui="agv.status.metric" :data-ui-key="metric.key"
              :id="metric.id" class="stats-value" :class="{ 'stats-secondary': metric.label, 'stats-target': metric.target }" :data-state="metric.tone">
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
            <template v-if="status?.paused === true"> The AGV is still paused.
              Arm the AGV. Then select Resume or call the saved target.
            </template>
          </Message>
          <Card v-if="operatorCheck || staffTicket || manualVisit || activeJob || evidenceFaults.length || agv.state.quality_alarm"
            class="agv-surface" role="presentation">
            <template #title><h2>Station visit status</h2></template>
            <template #content>
              <Message v-if="agv.state.quality_alarm" severity="warn">{{ agv.state.quality_alarm.reason }}</Message>
              <Message v-for="fault in evidenceFaults" :key="fault" severity="error">{{ fault }}</Message>
              <section v-if="operatorCheck || staffTicket" data-ui="agv.check.panel" aria-labelledby="agv-operator-check">
                <h3 id="agv-operator-check">Operator check</h3>
                <Message v-if="operatorCheck" severity="warn" :pt="{ transition: { css: false } }">{{ checkSummary }}</Message>
                <template v-if="staffTicket || !operatorCheck?.technician && !evidenceFaults.length">
                  <section v-if="checkReview" data-ui="agv.check.review" aria-labelledby="agv-check-heading" class="my-3">
                    <p id="agv-check-heading" ref="checkHeading" tabindex="-1">
                      <template v-if="agv.state.position_lost">I have re-homed the AGV and verified it is stopped at station 1.</template>
                      <template v-else>I looked at the AGV and it is {{ checkReview.description }}.</template>
                      {{ visitCheck ? 'End this station visit?' : 'Confirm this safe hold?' }}</p>
                    <div class="controls mt-2">
                      <OperatorButton primary data-ui="agv.check.abort" id="abort-station"
                        :label="agv.state.position_lost ? 'Confirm re-home' : visitCheck ? 'End visit' : 'Confirm safe hold'"
                        :why="checkBlocked" :outcome="agv.feedback('abort-station')" @press="abortVisit" />
                      <OperatorButton outlined data-ui="agv.check.back" id="check-back" label="Back" @press="backToLocation" />
                    </div>
                  </section>
                  <template v-else>
                    <p class="my-2">Walk over and look where the AGV is.</p>
                    <p v-if="!checkLocation && !checkBlocked">Waiting for fresh stopped station feedback.</p>
                    <p v-if="checkBlocked && !staffTicket">{{ checkBlocked }}</p>
                    <div class="controls my-2">
                      <OperatorButton v-if="staffTicket && !staffReview" outlined id="observe-staff-stop" data-ui="agv.stop.staff"
                        label="I see the AGV is stopped" :why="agv.busy ? 'Wait for the current request.' : ''"
                        :outcome="agv.feedback('staff-stop')" @press="reviewStaffStop" />
                      <OperatorButton v-if="checkLocation && !checkBlocked" primary urgent data-ui="agv.check.location"
                        id="check-location" :label="'It\'s ' + checkLocation.description" @press="reviewLocation" />
                      <OperatorButton outlined data-ui="agv.check.unsure" id="check-unsure"
                        label="It's somewhere else / I'm not sure" @press="unsure = true" />
                    </div>
                    <section v-if="staffTicket && staffReview" data-ui="agv.stop.staff.review" aria-labelledby="staff-stop-heading">
                      <h3 ref="staffHeading" id="staff-stop-heading" tabindex="-1">Confirm observed Stop</h3>
                      <p>Confirm only if you can see the AGV and it is stopped. Complete any separate location check afterward.</p>
                      <div class="controls my-2">
                        <OperatorButton id="confirm-staff-stop" data-ui="agv.stop.staff.confirm" label="Confirm Stop"
                          :why="agv.busy ? 'Wait for the current request.' : ''" @press="confirmStaffStop" />
                        <OperatorButton outlined id="cancel-staff-stop" data-ui="agv.stop.staff.cancel" label="Cancel" @press="staffReview = null" />
                      </div>
                    </section>
                    <Message v-if="unsure" severity="warn" :pt="{ transition: { css: false } }">
                      Don't move it. Press AGV Stop and ask a technician.
                    </Message>
                  </template>
                </template>
                <p v-if="operatorCheck?.earlier_location" class="text-sm text-muted-color">
                  Last observed location {{ operatorCheck.location ?? 'unknown' }} · Earlier observed location {{ operatorCheck.earlier_location }}
                </p>
              </section>
              <div v-if="manualVisit && !visitCheck">
                <Message severity="info" variant="simple" role="status">{{ visitSummary }} {{ agv.blockText('visit', manualVisit.result?.error || manualVisit.doubt) }}</Message>
                <OperatorButton explain v-if="visitOutcome === 'succeeded' && !operatorCheck && !evidenceFaults.length" data-ui="agv.call.acknowledge"
                  id="acknowledge-station" label="Acknowledge result" :why="agv.busy ? 'Wait for the current request.' : ''"
                  :outcome="agv.feedback('acknowledge-station')"
                  @press="agv.post({ action: 'acknowledge_station', job_id: manualVisit.id }, 'acknowledge-station')" />
              </div>
              <p v-else-if="activeJob && !manualVisit" role="status">Current job {{ activeJob.job_id }} · {{ activeJob.state }}</p>
            </template>
          </Card>
          <TabPanels data-ui="agv.controls.panel">
            <TabPanel value="overview">
              <Card class="agv-surface" role="presentation">
                <template #title><h2>AGV status</h2></template>
                <template #content>
                  <p v-if="status">Mode {{ status.mode }} · {{ modes[status.mode] ?? 'unknown' }} · {{ standard ? 'Stop line' : 'Station' }} arrival {{ bool(status.station_arrival) }} ·
                    Obstacle stop {{ bool(status.obstacle_stop) }} · AGV stop flag {{ bool(status.command_stop) }} · Pause {{ bool(status.paused) }}</p>
                  <p v-else>{{ age }}</p>
                  <p v-if="agv.state.connected && agv.state.link_quality">{{ linkQualityText(agv.state.link_quality) }}</p>
                </template>
              </Card>
              <Card v-if="agv.state.executor_link && tab === 'overview'" data-ui="agv.battery.history" class="agv-surface mt-3" role="presentation">
                <template #title><h2>Battery history</h2></template>
                <template #content><AgvBatteryHistory :level="status?.battery_percent" :bms="agv.state.battery_bms"
                  :floor="agv.state.battery_floor ?? undefined" /></template>
              </Card>
            </TabPanel>
            <TabPanel value="stations" class="agv-main">
              <Card data-ui="agv.call.panel" class="panel agv-surface" aria-labelledby="stations-title">
                <template #title><h2 id="stations-title">Stations</h2></template>
                <template #content>
                <p v-if="standard">{{ stationCallRequired }}</p>
                <p v-if="!standard">{{ stationReport(latestStation, agv.unmanagedLink) }}</p>
                <p v-if="manualDeadline" data-ui="agv.call.window">
                  <template v-if="agv.isolatedTrack">
                    Supervised folded-arm travel on the line tape. Tank-clear and equipment-off signals are not connected yet: check the path and the tank equipment by eye before each call.
                    The AGV’s fresh battery percentage supplies the reserve check.
                  </template>
                  Manual travel deadline {{ manualDeadline }} (local time). DRAFT battery floor {{ agv.state.executor_health.manual_travel_min_battery }}%.
                </p>
                <Message v-if="!standard && rangeReason" id="agv-range-warning" data-ui="agv.call.range.warning" severity="warn">
                  {{ rangeReason }}
                </Message>
                <Message v-if="!standard && callReason" id="agv-station-call-reason" data-ui="agv.call.reason" severity="info">Station calls blocked. {{ callReason }}</Message>
                <div v-if="!manualVisit && !activeJob && !agv.stationStarting && status?.stopped !== false && agv.state.manual_visit_history">
                  {{ agv.state.manual_visit_history.refused ? 'Last station visit refused' :
                    agv.state.manual_visit_history.operator_check ? 'Station visit aborted' : 'Last acknowledged station visit' }}
                  {{ agv.state.manual_visit_history.id }}
                  <p v-if="agv.state.manual_visit_history.refused">Call to station {{ agv.state.manual_visit_history.station }} refused.
                    {{ agv.blockText('refused', agv.state.manual_visit_history.refused) }}</p>
                </div>
                <OperatorButton v-if="agv.manualTravel && agv.pausedTarget != null && !callReason"
                  id="resume" data-ui="agv.call.resume" label="Resume" :outcome="agv.feedback('resume')"
                  @press="requestStation(agv.pausedTarget, 'resume')" />
                <section v-if="confirmation" data-ui="agv.call.attestation" aria-labelledby="station-confirmation-heading">
                  <h3 id="station-confirmation-heading" ref="confirmationHeading" tabindex="-1">
                    {{ confirmation.control === 'resume' ? 'Confirm Resume to station' : 'Confirm station' }} {{ confirmation.station }}
                  </h3>
                  <p>I am at the e-stop, the arm is folded, and the path and tank equipment are clear.</p>
                  <p v-if="agv.isolatedTrack">My observation of the folded arm applies to this station call only.</p>
                  <div class="field-row">
                    <OperatorButton explain id="confirm-station" data-ui="agv.call.confirm"
                      :label="confirmation.control === 'resume' ? 'Confirm and resume' : 'Confirm and call'"
                      :why="confirmedStationReason" @press="confirmStation" />
                    <OperatorButton explain id="cancel-station" data-ui="agv.call.cancel" label="Cancel" @press="confirmation = null" />
                  </div>
                </section>
                <div v-if="!standard" data-ui="agv.call.grid" class="station-grid my-[.65rem] grid grid-cols-[repeat(auto-fit,minmax(min(100%,7rem),1fr))] gap-[.45rem]">
                  <OperatorButton explain data-ui="agv.call.station" :data-ui-key="station" v-for="station in stations" :id="'station-' + station" :key="station"
                    :label="callLabel(station)"
                    :current="station === status?.current_station && stationMode"
                    :why="stationReason(station)" :why-id="stationReasonId(station)"
                    :outcome="agv.feedback('station-' + station)"
                    @press="requestStation(station, 'station-' + station)" />
                </div>
                <OperatorButton explain v-if="!standard" data-ui="agv.call.parking" :id="'station-' + parking" class="parking-call mt-[.65rem] border-t border-section pt-[.65rem]"
                  :label="callLabel(parking)"
                  :current="parking === status?.current_station && stationMode"
                  :why="stationReason(parking)" :why-id="stationReasonId(parking)"
                  :outcome="agv.feedback('station-' + parking)"
                  @press="requestStation(parking, 'station-' + parking)" />
                <div v-if="agv.commands.has('call_station') && !standard && !zero" class="field-row">
                  <label for="agv-manual-station">Manual station number{{ maximum ? ` (1–${maximum})` : '' }}
                    <InputText data-ui="agv.call.number" id="agv-manual-station" v-model="agv.form.station" inputmode="numeric" fluid
                      @keydown.up.prevent="stepEntry('station', 1)" @keydown.down.prevent="stepEntry('station', -1)" />
                  </label>
                  <OperatorButton explain data-ui="agv.call.submit" id="call_station" label="Call station" :why="agv.commandReason('call_station', typedStation())"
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
                    {{ agv.managedLink ? agv.connectionLabel : 'Waiting for IPC link capability.' }}
                  </p>
                  <template v-else>
                  <Message v-if="agv.connectionLocked" severity="info" :pt="{ root: { id: 'link-lock', class: 'link-lock', role: 'note', 'aria-live': 'off' } }">{{ agv.connectionLocked }}</Message>
                  <p v-if="agv.form.mode !== 'wired'">{{ agv.connectionState }}<template v-if="agv.state.connected"> · {{ agv.state.settings?.mode === 'simulator' ? 'Simulator' : 'Serial AGV' }}</template></p>
                  <label id="agv-mode-label" for="agv-mode">Transport</label>
                  <Select input-id="agv-mode" aria-labelledby="agv-mode-label" :pt="{ label: { 'data-ui': 'agv.link.transport', 'aria-describedby': 'link-lock' } }"
                    :model-value="agv.form.mode" :options="transports" option-label="label" option-value="value" fluid
                    :disabled="Boolean(agv.connectionLocked)" @update:model-value="changeTransport" />
                  <div v-if="agv.form.mode === 'serial'" class="port-picker">
                    <div class="port-field">
                      <label id="agv-port-label" for="agv-port">Port</label>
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
                  <p v-if="agv.form.mode === 'wired'">{{ agv.isolatedTrack ? 'Supervised wired link' : 'Status-only link' }} · {{ agv.capability?.wired_port ?? agv.state.wired_port }}</p>
                  <Accordion class="agv-disclosure">
                    <AccordionPanel data-ui="agv.link.settings" value="settings">
                      <AccordionHeader data-ui="agv.link.settings.toggle">Link settings</AccordionHeader>
                      <AccordionContent>
                        <div class="field-row">
                          <label for="agv-address">Address (hex)
                            <InputText data-ui="agv.link.address" id="agv-address" v-model="agv.form.address" autocomplete="off" spellcheck="false"
                              :placeholder="radioPlaceholder(agv.form.mode, agv.capability?.radio_profile, 'address')"
                              :disabled="Boolean(agv.connectionLocked)" aria-describedby="link-lock" />
                          </label>
                          <label for="agv-channel">Channel (hex)
                            <InputText data-ui="agv.link.channel" id="agv-channel" v-model="agv.form.channel" autocomplete="off" spellcheck="false"
                              :placeholder="radioPlaceholder(agv.form.mode, agv.capability?.radio_profile, 'channel')"
                              :disabled="Boolean(agv.connectionLocked)" aria-describedby="link-lock" />
                          </label>
                          <label v-if="agv.form.mode === 'simulator'" for="agv-stations-config">Simulator stations (0–255)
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
                  Sound an alert for a stale link or a new fault
                </label>
                <div class="controls">
                  <OperatorButton explain data-ui="agv.read.command" :data-ui-key="name" v-for="name in inquiry" :id="name" :key="name" :label="name === 'query_status' ? 'Query status' : 'Read speed'" :primary="name === 'query_status'"
                    :why="agv.commandReason(name)" :why-id="sharedLinkReason" :outcome="agv.feedback(name)" @press="agv.send(name)" />
                </div>
                </template>
              </Card>
            </TabPanel>
            <TabPanel value="speed">
              <Card data-ui="agv.movement.panel" class="panel agv-surface movement" :data-armed="Boolean(agv.armed)">
                <template #title><h2>Movement and speed</h2></template>
                <template #content>
                  <p v-if="agv.isolatedTrack">The UR10e is disconnected. Check the folded arm at the e-stop before each station call.</p>
                  <p v-else-if="agv.state.robot_interlock">Robot travel pose required for motion. Save the pose on Teaching.</p>
                  <p v-else-if="agv.state.robot_interlock === false">AGV-only test bench · No robot interlock.</p>
                  <p v-if="!speedCap">Setting speed requires the IPC job gateway.</p>
                  <div v-if="speedCap && agv.commands.has('set_speed')" class="field-row">
                    <label for="agv-speed">Set speed (500–{{ speedCap }} m/h)
                      <InputText data-ui="agv.speed.input" id="agv-speed" v-model="agv.form.speed" inputmode="numeric" fluid
                        @keydown.up.prevent="stepEntry('speed', 1)" @keydown.down.prevent="stepEntry('speed', -1)" />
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
                    <h3 id="wired-speed-heading" ref="speedHeading" tabindex="-1">Set wired speed to {{ speedText(speedReview.value) }}</h3>
                    <p>I am at the e-stop. The AGV is stopped and disarmed, and the arm, path and equipment are clear.</p>
                    <label for="wired-speed-operator">Operator name</label>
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
                      <OperatorButton explain data-ui="agv.movement.command" :data-ui-key="name" v-if="agv.commands.has(name)" :id="name" :label="label(name)"
                        :why="agv.commandReason(name)" :outcome="agv.feedback(name)" @press="agv.send(name)" />
                    </template>
                  </div>
                  <Accordion v-if="extra.length" class="agv-disclosure">
                    <AccordionPanel data-ui="agv.movement.extra" value="more">
                      <AccordionHeader data-ui="agv.movement.extra.toggle">More commands</AccordionHeader>
                      <AccordionContent>
                        <div class="controls">
                          <OperatorButton explain data-ui="agv.movement.extra.command" :data-ui-key="command.name" v-for="command in extra" :id="command.name" :key="command.name" :label="command.label"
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
                @warning="bluetoothWarning = $event" />
            </TabPanel>
            <TabPanel value="details" class="agv-main">
              <Card data-ui="agv.ur.status.panel" class="panel agv-surface" aria-labelledby="ur-status-heading">
                <template #title><h2 id="ur-status-heading">UR10e status</h2></template>
                <template #content>
                  <dl class="capabilities">
                    <dt>UR10e dashboard</dt><dd>{{ urState ? (urState.reachable ? 'Connected' : 'Disconnected') : 'Unknown' }}</dd>
                    <dt>Robot mode</dt><dd>{{ urState?.mode ?? 'Unknown' }}</dd>
                    <dt>Program state</dt><dd>{{ urState?.program_state ?? 'Unknown' }}</dd>
                  </dl>
                  <p v-if="urState?.block">{{ urState.block }}</p>
                  <p>Follow the power steps on the IPC status screen.</p>
                </template>
              </Card>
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
              <Disclosure data-ui="agv.jobs.recent" v-if="agv.state.recent_jobs?.length" open toggle-id="agv.jobs.toggle">
                <template #heading>Recent client jobs</template>
                <ul>
                  <li data-ui="agv.jobs.item" :data-ui-key="job.job_id" v-for="job in agv.state.recent_jobs" :key="job.job_id">
                    {{ ownerLabel(job.client_name) }} · {{ job.job_id }} · {{ job.state }}
                  </li>
                </ul>
              </Disclosure>
              <Disclosure data-ui="agv.raw.activity" v-if="agv.state.recent_raw?.length" open toggle-id="agv.raw.activity.toggle">
                <template #heading>Recent developer commands</template>
                <ul>
                  <li data-ui="agv.raw.activity.item" :data-ui-key="entry.id" v-for="entry in agv.state.recent_raw" :key="entry.id">
                    {{ localTime(entry.utc) }} · {{ entry.client_name }} · {{ entry.command }} · {{ entry.outcome }}
                  </li>
                </ul>
              </Disclosure>
              <Disclosure data-ui="agv.raw.settings" v-if="agv.state.raw_settings?.length" open toggle-id="agv.raw.settings.toggle">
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
.stats-value { font-size: 1.75rem; line-height: 1.22; font-weight: 700; overflow-wrap: anywhere; }
.stats-target { display: inline; }
.stats-value:has(+ .stats-target) { display: inline; margin-inline-end: .25em; }
.stats-secondary { font-size: .95rem; font-weight: 600; color: var(--p-operator-muted); }
.link-lock { margin-block-end: .5rem; }
.agv-disclosure { margin-top: .65rem; }
.port-field { flex: 1 1 12rem; }
.outcome:empty { display: none; }
.field-spinner { width: 1em; height: 1em; margin: 0 .4em 0 0; vertical-align: -.14em; }
</style>
