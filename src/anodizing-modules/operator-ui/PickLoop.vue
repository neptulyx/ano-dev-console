<script setup>
import { cameraLabel } from '@station/cameraLabel';
import { computed, watch, reactive, ref } from 'vue';
import Button from 'openvue/button';
import ToggleSwitch from 'openvue/toggleswitch';
import InputText from 'openvue/inputtext';
import Select from 'openvue/select';
import Disclosure from './Disclosure.vue';
import ProjectChoice from '@station/ProjectChoice.vue';
import SidePanel from '@station/SidePanel.vue';
import SelectButton from 'openvue/selectbutton';
import BoxView from '@station/BoxView.vue';
import VerticalFields from '@station/VerticalFields.vue';
import { verticalParams, numberError, footprints, weightsLine, previews } from '@station/boxView';
import BoxChoice from '@station/BoxChoice.vue';
import { jobMessage } from '@station/remedies';
import { nameOf } from '@station/nameOf';
import { loadBoxes } from '@station/savedTools';
import { request } from '@station/api';
import { disarm } from '@station/operatorArm';
import { bounds, boundsDefaults, boundsFields, range, savedObject, store, stored } from '@station/pickPlace';
import { leaseTime } from '../app/anodizing_web/agv_assets/indicators.mjs';
import AgvOwnership from './AgvOwnership.vue';
import { POSES } from './agvFeedback';

const { agv, draft = {}, ready = true } = defineProps({ agv: Object, draft: Object, ready: Boolean });
const projects = ref([]);
const error = ref('');
const boxes = ref([]), boxError = ref('');
const readBoxes = async () => { boxes.value = await loadBoxes().catch(() => []); };
async function chooseBoxes(path) {
  boxError.value = '';
  form.scene = path;
  await readBoxes();
}
const loopKey = 'ano-loop-setup';
const forceMode = ref(false);
const form = reactive({ viewsOpen: false, ...boundsDefaults, contactForce: '20', contactExtra: '5', verticalSpeed: '10', itemSpeed: '10', fastSpeed: '30', finalApproach: '100', blend: '0', itemHeight: '100', scene: stored('ano-manual-scene'), transfers: '1', A: '', B: '', only: '', item: '', ...draft, ...savedObject(loopKey) });
form.fastItemSpeed ||= form.fastSpeed;  // An older saved setup has one fast speed.
watch(form, values => {
  Object.assign(draft, values);
  store(loopKey, JSON.stringify(values));
}, { flush: 'sync' });
// Teaching opens this page with its project. The usual next step is one PICK.
const handed = savedObject('ano-handoff-pick-place').project;
if (handed) Object.assign(form, { A: handed, only: 'PICK' });
store('ano-handoff-pick-place', null);
// The tool box file can contain boxes of items. Without a selection, the IPC uses all of them.
const box = computed(() => boxes.value.find(({ path }) => path === form.scene || form.scene && path.endsWith('/' + form.scene)));
const limits = () => bounds({ ...form, scene: box.value?.path ?? '' });  // A deleted file is not sent.
const items = computed(() => footprints(box.value));
const heightError = computed(() => numberError(form.itemHeight, 0, 1200));
function selectItem(name) {
  const height = items.value.find(item => item.name === name)?.height_mm;
  form.item = name;
  if (height != null) form.itemHeight = String(height);
}
const itemBox = computed(() => items.value.some(({ name }) => name === form.item) ? form.item : '');
let revision = 0;
async function loadProjects() {
  const current = ++revision;
  projects.value = [];
  error.value = '';
  if (!ready) return;
  try {
    const result = await request('/api/teacher-defaults');
    if (current !== revision) return;
    projects.value = result.projects || [];
    const taught = projects.value.filter(row => row.station && row.tank);
    for (const side of letters) if (form[side] && !projects.value.some(row => row.project === form[side])) form[side] = '';
    if (!form.A && taught.length === 1) form.A = taught[0].project;
  } catch {
    if (current === revision) error.value = 'Cannot read the saved teachings. Check the IPC link. Press Retry.';
  }
  if (current === revision) await readBoxes();
}
watch(() => ready, loadProjects, { immediate: true });
const run = computed(() => agv.state.pick_place_loop);
function stationHint(station) {
  const last = agv.maximumStation;
  if (station && last === 0) return 'The AGV has no learned stations. Check Stations & move on AGV.';
  return last > 0 && station > last
    ? `Station ${station} is outside the learned range of 1 to ${last}. Check Stations & move on AGV.`
    : '';
}
const letters = 'ABCDEFGH';
const sides = computed(() => only.value ? 'A' : letters.slice(0, form.count || 2));
const pathOf = side => form[side] || (side === 'B' && sides.value.length === 2 ? form.A : '');
const rows = computed(() => Array.from(sides.value, side => projects.value.find(row => row.project === pathOf(side))));
function removeRow(i) {
  const keys = sides.value;
  for (; i < keys.length - 1; i++) form[keys[i]] = form[keys[i+1]];
  form[keys.at(-1)] = undefined;
  form.count = keys.length === 3 ? undefined : keys.length - 1;
}
const trips = computed(() => [{ value: 0, label: 'Stay at the station' },
  ...Array.from({length: agv.maximumStation}, (_, i) => i+1).filter(n => !rows.value.some(r => r?.station === n))
    .map(value => ({ value, label: `Drive to station ${value} and back` }))]);
const jobRows = computed(() => {
  const p = run.value?.params;
  if (!p || p.pose) return [];
  const a = { project:p.project, tank:p.tank_a, station:p.station_a };
  return p.only ? [a] : [a, { project:p.place_project, tank:p.tank_b, station:p.station_b }, ...(p.extra_rows || [])];
});
const job = computed(() => run.value?.job);
// One late reply must not change the page.
const oldReport = computed(() => agv.serviceError || agv.state.executor_reachable === false || agv.state.ipc_status_age_s + agv.sampleElapsed >= 10);
const reportId = computed(() => {
  const id = run.value?.job_id || job.value?.job_id;
  return id ? 'loop-report-' + id : undefined;
});
const jobReason = computed(() => {
  const reason = job.value?.result?.reason || job.value?.error || '';
  if (resume.value && reason === 'AGV Stop or Pause cancelled the recipe. Check the line and start a new reviewed run.')
    return 'Stop or Pause interrupted this job. Check the line and the saved step.';
  return reason;
});
const step = computed(() => job.value?.checkpoint?.loop);
const current = computed(() => agv.freshReport?.station_arrival && agv.freshReport.current_station);
const interrupted = computed(() => step.value && step.value.step !== 'done' && job.value.outcome &&
  job.value.outcome !== 'succeeded');
watch(interrupted, value => { if (value) disarm(); });
const latest = computed(() => agv.state.latest_work_id ?? agv.state.latest_job_id);
const later = computed(() => latest.value && latest.value !== job.value?.job_id);
// Continue repeats the interrupted plan. It must be the plan that the page shows.
const resume = computed(() => interrupted.value && !later.value && (run.value.params.only || '') === only.value ? { ...run.value.params, continue_from: job.value.job_id } : null);
// Continue uses the saved job. Changes to the new setup do not change this step.
const savedAction = computed(() => actionOf(!!resume.value));
const progress = computed(() => {
  const s = step.value, p = run.value?.params;
  if (!p || p.pose) return '';
  if (p.only) return s?.step === 'station' ? actionOf() + ' · Tank ' + p.tank_a : `Station ${p.station_a} · Tank ${p.tank_a}`;
  if (!s) return '';
  return s.step === 'done' ? `${s.completed} of ${p.transfers} transfers` : `Transfer ${s.completed + 1} of ${p.transfers}. ${actionOf()}`;
});
function actionOf(resumed) {
  const s = step.value, p = run.value?.params;
  if (!s || !p || s.step === 'done') return '';
  const toSource = s.step === 'station' && s.previous === null;
  const side = s.step === 'place' || s.step === 'station' && !toSource ? s.target : s.source;
  const { station, tank } = jobRows.value[p.only ? 0 : letters.indexOf(side || 'A')] || {};
  if (s.step === 'away') return `Drive to station ${p.via_station} and back before PICK at station ${station}.`;
  if (s.step === 'back') return `Drive back to station ${station} before PICK.`;
  if (s.step === 'station') return `${resumed ? 'Continue' : 'Drive'} to station ${station}, then ${p.only || (toSource ? 'PICK' : 'PLACE')}`;
  return `${resumed ? 'Continue · ' : ''}${s.step.toUpperCase()} at station ${station} · Tank ${tank}`;
}
const savedTool = computed(() => nameOf(resume.value?.collision_scene).split('+').join(' + '));
const lastGrip = computed(() => job.value?.checkpoint?.confirmed?.findLast(row =>
  row.effect === 'pick' || row.effect === 'place')?.value);
const itemReport = computed(() => {
  if (step.value?.reply && step.value.item_state === 'open_acknowledged_unverified') return 'Open command accepted. Check the item.';
  if (step.value?.reply && step.value.item_state === 'close_acknowledged_unverified') return 'Close command accepted. Check the item.';
  return 'Item position unknown. Check the item.';
});
const steps = { station: 'AGV trip', away: 'Drive away', back: 'Drive back', pick: 'PICK', place: 'PLACE', done: 'Complete' };
const groups = [
  { title: 'Speed', hint: 'Increase the speed in steps. With an item, use a lower speed if the liquid can move the parts.', columns: true, fields: [
    ['jointEmpty', 'Joint speed without item (°/s)', '1 to 60', 'Joint speed (°/s)', 'Swing to and from the tank.'], ['jointSpeed', 'Joint speed with item (°/s)', '1 to 22'],
    ['fastSpeed', 'Fast speed without item (mm/s)', '1 to 100', 'Fast speed (mm/s)', 'Up and down above the final approach.'], ['fastItemSpeed', 'Fast speed with item (mm/s)', '1 to 100'],
    ['verticalSpeed', 'Final speed without item (mm/s)', '1 to 100', 'Final speed (mm/s)', 'Last descent and first lift.'], ['itemSpeed', 'Final speed with item (mm/s)', '1 to 100']] },
  { title: 'Path', fields: [['finalApproach', 'Final approach (mm)', 'Slow part of the descent and lift. Enter 20 to 100.'],
    ['blend', 'Smooth moves (mm)', 'Enter 0 to 50. At 0, the arm stops after each move.']] },
  { title: 'Workspace', fields: [[...boundsFields[1], 'Lowest X, Y and Z in order.'], [...boundsFields[2], 'Highest X, Y and Z in order.']] },
];
const forceFields = [['contactForce', 'Contact force (N)', 'Enter 10 to 60.'], ['contactExtra', 'Extra depth (mm)', 'Enter 0 to 20 below the taught height.']];
const modes = [{ value: 'PICK', label: 'Single PICK' }, { value: 'PLACE', label: 'Single PLACE' }, { value: 'LOOP', label: 'Loop' }];
const only = computed(() => agv.state.executor_health?.single_step ? form.only : '');
const singleLabel = computed(() => ({ PICK: 'Pick from', PLACE: 'Place in' })[only.value]);
const elsewhere = computed(() => plan.value.params && !(agv.freshReport?.station_arrival === true &&
  agv.freshReport.current_station === plan.value.params.station_a) ? `Go to station ${plan.value.params.station_a}, then ` : '');
const start = computed(() => elsewhere.value + (({ PICK: 'PICK only if the gripper is empty', PLACE: 'PLACE only if the gripper holds the item' })[only.value] || (elsewhere.value ? 'start the loop' : 'Start')));
const travel = computed(() => {
  const station = agv.freshReport?.station_arrival === true && agv.freshReport.current_station;
  if (!station) return { reason: 'The AGV must stand at a station. Check Stations & move on AGV.' };
  if (!setup.value.params) return { reason: 'Select the teaching and Tool box for this move.' };
  const { project, speed_mm_s, item_speed_mm_s } = setup.value.params;
  // After an interrupted job the gripper can hold the item of that job, not of the new setup.
  const load = interrupted.value && !later.value && run.value.params.item_height_mm != null ? run.value.params : setup.value.params;
  const atStation = projects.value.find(row => row.station === station && row.tank)?.project;
  // The page does not know if the gripper holds an item.
  return { params: { pose: 'travel', station, project: atStation || project, ...limits(), collision_scene: load.collision_scene,
    item_height_mm: load.item_height_mm, ...(load.item_box && { item_box: load.item_box }), speed_mm_s: Math.min(speed_mm_s, item_speed_mm_s) } };
});
const validRow = row => Number.isInteger(row?.station) && row.station >= 2 && Number.isInteger(row.tank) && row.tank > 0;
const setup = computed(() => {
  const [a] = rows.value;
  if (!validRow(a)) return { reason: only.value ? 'Select the teaching for the tank.' : 'Select the two tanks.' };
  try {
    return { params: { project: a.project, station_a: a.station, tank_a: a.tank,
      ...(itemBox.value && { item_box: itemBox.value }), ...limits(), speed_mm_s: range(form.verticalSpeed, 1, 100, 'vertical speed without item in mm/s'),
      final_approach_mm: range(form.finalApproach, 20, 100, 'final approach in mm'),
      blend_mm: range(form.blend, 0, 50, 'smooth moves in mm'),
      item_speed_mm_s: range(form.itemSpeed, 1, 100, 'vertical speed with item in mm/s'),
      ...(String(form.jointEmpty ?? '').trim() && { joint_empty_speed_deg_s: range(form.jointEmpty, 1, 60, 'joint speed without item in degrees/s') }),
      fast_speed_mm_s: range(form.fastSpeed, 1, 100, 'fast speed without item in mm/s'), fast_item_speed_mm_s: range(form.fastItemSpeed, 1, 100, 'fast speed with item in mm/s'), item_height_mm: range(form.itemHeight, 0, 1200, 'item height in mm'), reuse_taught_offset: true, operator_path_approved: true,
      tcp_confirmed: true, held_envelope_confirmed: true } };
  } catch (problem) {
    return { reason: problem.message };
  }
});
const plan = computed(() => {
  if (!setup.value.params) return setup.value;
  const [a, b = a, ...extra] = rows.value;
  if (!rows.value.every(validRow))
    return { reason: extra.length ? 'Select a teaching for each row.' : 'Select the two tanks.' };
  for (const [i, row] of rows.value.entries()) {
    if (extra.length && rows.value.at(i-1).station === row.station ||
        rows.value.some(r => r.project !== row.project && (r.station === row.station || r.tank === row.tank)))
      return { reason: `Check row ${letters[i]} for a full slot at station ${row.station}. Use different stations in adjacent rows. Use one teaching per station.` };
  }
  if (!only.value && form.via && !trips.value.some(t => t.value === form.via))
    return { reason: 'For the extra trip, select a station outside the list.' };
  try {
    const params = { ...setup.value.params, ...verticalParams(form), place_project: b.project,
      ...(extra.length && { extra_rows: extra.map(({project, station, tank}) => ({project, station, tank})) }),
      ...(!only.value && form.via && { via_station: form.via }),
      station_b: b.station, tank_b: b.tank, transfers: only.value ? 1 : range(form.transfers, 1, 100, 'transfers', true), ...(only.value && { only: only.value }) };
    if (!forceMode.value) return { params };
    return { params: { ...params,
      contact_force_n: range(form.contactForce, 10, 60, 'contact force in N'),
      contact_extra_mm: range(form.contactExtra, 0, 20, 'extra depth in mm') } };
  } catch (problem) {
    return { reason: problem.message };
  }
});
function weights(params) {
  const path = params?.collision_scene;
  return weightsLine(boxes.value.find(b => b.path === path || path && b.path.endsWith('/' + path)), params?.item_box);
}
const views = computed(() => previews(plan.value.params ?? {}));
const tankNumbers = computed(() => [...new Set(rows.value.map(row => row.tank))].join(', '));
const blocked = computed(() => agv.state.review_blocked || job.value?.result?.blocked);
const now = ref(false);
watch(() => JSON.stringify([run.value?.job_id, blocked.value]), () => now.value = false);
const hit = computed(() => !now.value && blocked.value || null);
const part = name => name === 'tool' ? 'Gripper' : name.replace(/_link$/, '').replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
const open = computed(() => job.value?.grip_open ?? job.value?.result?.grip_open ??
  ({open:true, close:false, open_acknowledged_unverified:true, close_acknowledged_unverified:false})[
    step.value?.item_state || (job.value?.outcome === 'succeeded' && run.value.params.pose)]);
const liveBody = computed(() => {
  const p = !agv.state.review_blocked && run.value && (!job.value?.outcome || hit.value) ? run.value.params : setup.value.params;
  const station = agv.freshReport?.station_arrival && agv.freshReport.current_station;
  const rows = projects.value.filter(row => hit.value?.tank ? row.tank === hit.value.tank : row.station === station);
  const project = (rows.find(r => [p?.project, p?.place_project].includes(r.project)) || rows[0])?.project;
  return { project, collision_scene:p?.collision_scene || form.scene, item_box:p ? p.item_box : itemBox.value || undefined,
    item_height_mm:p?.item_height_mm ?? (heightError.value ? undefined : Number(form.itemHeight)) };
});
const boxLimits = reactive(new Map());
const points = reactive(new Map());
const grip = computed(() => views.value.map(row => points.get(row.project) || 'See tool or teaching').join(' / '));
const boxReason = computed(() => views.value.map(row => boxLimits.get(row.project)).find(Boolean));
watch(boxReason, reason => { if (reason) form.viewsOpen = true; });
</script>

<template>
  <section data-ui="loop.panel" aria-label="Pick/place loop" class="mb-4 grid items-start gap-4">
    <div class="wide flex flex-wrap items-center gap-x-4 gap-y-2">
      <SelectButton v-if="agv.state.executor_health?.single_step" data-ui="loop.action" aria-label="Action" size="large" :allow-empty="false"
        :model-value="only || 'LOOP'" :options="modes" option-label="label" option-value="value" @update:model-value="form.only = $event === 'LOOP' ? '' : $event" />
      <p class="m-0">{{ { PICK: 'The AGV goes to the station if necessary. The arm takes the item and returns to the travel pose.',
        PLACE: 'The AGV goes to the station if necessary. The arm puts the item in the tank and returns to the travel pose.' }[only] ||
        'Start with the item at A. Keep the other slots empty.' }}</p>
    </div>
    <div v-if="run" class="wide run-status" :class="{ interrupted, succeeded: job?.outcome === 'succeeded' }" role="status">
      <p class="text-lg" :aria-details="reportId"><span v-if="oldReport">Last report · </span><strong>{{ run.params.pose ? POSES[run.params.pose] : run.params.only ? 'Single ' + run.params.only : 'Loop' }}</strong> · {{ job?.outcome || job?.state || 'Check the IPC for the job result.' }}<template v-if="progress"> · {{ progress }}</template></p>
      <p v-if="jobReason" class="font-semibold">{{ jobMessage(jobReason) }}</p>
      <p v-if="interrupted">{{ itemReport }} <span v-if="!job.result?.blocked">If necessary, press Move to travel pose. </span>
        <span v-if="later">The IPC accepted a later job. Check the new setup before you start again.</span>
        <span v-else-if="!agv.state.loop_available">Check the IPC link on AGV.</span>
        <span v-else-if="agv.state.operator_check">Open AGV. Complete Operator check.</span>
        <span v-else-if="resume">Continue repeats the saved step. {{ only || 'Start' }} uses the new setup.
          <span v-if="step.step === 'pick'">If the gripper may hold the item, check it. Hold the item and press Open gripper before Continue. Or use Single PLACE.</span>
        </span>
        <span v-else-if="!job.result?.blocked && (!run.params.only || agv.state.executor_health?.single_step)">Select {{ run.params.only ? 'Single ' + run.params.only : 'Loop' }} to see Continue.</span>
      </p>
      <template v-if="resume"><p v-for="(row,i) in jobRows.filter(row => stationHint(row.station))" :key="i"><strong>{{ stationHint(row.station) }}</strong></p></template>
      <p v-if="step?.payload_warning">{{ step.payload_warning }}</p>
      <Disclosure toggle-id="loop.details">
        <template #heading>Job details</template>
        <p v-for="(row,i) in jobRows" :key="i">
          {{ run.params.only ? '' : letters[i] + ' · ' }}{{ nameOf(row.project) }} · Tank {{ row.tank }} · Station {{ row.station }}
          {{ cameraLabel(projects.find(r => r.project === row.project)) }}
        </p>
        <p v-if="step && !run.params.only">From {{ step.source }} to {{ step.target }} · Now at {{ current || 'unknown station' }} · Step {{ steps[step.step] || 'Unknown' }} · Transfers {{ step.completed }}/{{ step.transfers || run.params.transfers }}</p>
        <p v-if="!run.params.pose"><template v-if="step?.reply">Last gripper reply · {{ step.reply }}<template v-if="lastGrip"> at station {{ lastGrip }}</template></template><template v-else>No completed grip step in this job</template>.<template v-if="!interrupted"> {{ itemReport }}</template></p>
        <p v-if="!run.params.pose">Final approach · {{ run.params.final_approach_mm ?? 100 }} mm</p>
        <p v-if="run.params.contact_force_n">Job with force mode · Contact force {{ run.params.contact_force_n }} N · Extra depth {{ run.params.contact_extra_mm ?? 5 }} mm</p>
        <p v-if="step?.contact">{{ step.contact.operation }} · {{ step.contact.reason }} · {{ step.contact.height_mm }} mm from the taught height</p>
        <p v-if="step?.force_n">Highest force · down {{ step.force_n.approaching ?? 'unknown' }} N · up {{ step.force_n.withdrawing ?? 'unknown' }} N</p>
        <p v-if="jobReason && jobMessage(jobReason) !== jobReason">Job report · {{ jobReason }}</p>
        <p v-if="reportId" :id="reportId">Job number · {{ run.job_id || job.job_id }}</p>
      </Disclosure>
    </div>
    <p v-if="agv.state.executor_stop" class="wide">Stop · {{ agv.state.stop_unconfirmed ? 'Unconfirmed' : 'See Details under Stop.' }}
      <template v-if="agv.state.executor_stop.devices"> Stop confirmation ·
        AGV {{ agv.state.executor_stop.devices.agv?.confirmed ? 'Yes' : 'Pending' }} ·
        Arm {{ agv.state.executor_stop.devices.robot?.required === false ? 'Not required' : agv.state.executor_stop.devices.robot?.confirmed ? 'Yes' : 'Pending' }}
      </template>
    </p>
    <div class="grid gap-4">
      <h2 class="sr-only">{{ only ? 'Single ' + only : 'Pick/place loop' }}</h2>
      <div class="grid gap-3" role="group" :aria-label="only ? 'Single step setup' : 'Loop setup'">
        <div v-for="(side,i) in sides" :key="side">
          <div class="flex items-center gap-2">
            <strong :class="{ 'w-4': !only }">{{ singleLabel || side }}</strong>
            <ProjectChoice class="min-w-0 flex-1" :path="pathOf(side)" :projects="projects" :field="singleLabel || 'Loop ' + side" @choose="form[side] = $event" />
            <Button v-if="sides.length > 2" data-ui="loop.remove" :data-ui-key="side" :aria-label="'Remove row ' + side" size="small" text icon="pi pi-times" @click="removeRow(i)" />
          </div>
          <small v-if="stationHint(rows[i]?.station)">{{ stationHint(rows[i].station) }}</small>
        </div>
        <div v-if="!only" class="flex flex-wrap items-center gap-x-3">
          <Button v-if="sides.length < 8" data-ui="loop.add" label="Add station" icon="pi pi-plus" text size="small" @click="form.count = sides.length+1" />
          <small class="flex-1 min-w-48">After the last row, the loop goes back to A. For one tank, select the same teaching twice.</small>
        </div>
        <div v-if="!only" class="flex flex-wrap gap-3">
          <label class="grid content-start w-40">Transfers (1 to 100)
            <InputText data-ui="loop.transfers" v-model="form.transfers" inputmode="numeric" />
            <small>One PICK and one PLACE each.</small>
          </label>
          <label class="grid content-start flex-1 min-w-56"><span>Between PLACE and PICK</span>
            <Select data-ui="loop.via" aria-label="Between PLACE and PICK" :options="trips" option-value="value" option-label="label"
              :model-value="form.via || 0" placeholder="Select a station" @update:model-value="form.via = $event || undefined" />
            <small>The AGV stays after the last PLACE.</small>
          </label>
        </div>
      </div>
      <div class="saved-bar" role="group" aria-label="Boxes">
        <BoxChoice :rows="boxes" :path="form.scene" field="Loop" @choose="chooseBoxes" @error="boxError = $event" />
        <label>Item height (mm)
          <InputText data-ui="loop.height" :aria-invalid="!!heightError" :invalid="!!heightError" v-model="form.itemHeight" inputmode="decimal" />
          <small v-if="heightError" class="text-red-700">{{ heightError }}</small>
          <small v-else>Grip point to bottom. Enter 0 to 1200.</small>
        </label>
        <label v-if="items.length || form.item">Item in the gripper
          <Select data-ui="loop.item" aria-label="Item in the gripper" :options="[{ name: 'all', label: 'All item boxes' }, ...items]" option-label="label" option-value="name"
            :model-value="itemBox || 'all'" @update:model-value="selectItem" />
          <small>The path check includes this box when the gripper holds the item.</small>
        </label>
        <small v-if="box" class="self-center">{{ weightsLine(box, itemBox) }}</small>
      </div>
      <p v-for="row in agv.state.executor_health?.station_errors" :key="[row.project, row.station].join('/')" :title="row.reason">
        <template v-if="row.project">{{ nameOf(row.project) }} · </template><template v-if="row.station">Station {{ row.station }} · </template>{{ jobMessage(row.reason) }}
      </p>
      <p v-if="boxError" role="alert">{{ boxError }}</p>
      <p v-if="error">{{ error }} <Button data-ui="loop.retry" @click="loadProjects">Retry</Button></p>
      <Disclosure toggle-id="loop.more">
        <template #heading>More settings</template>
        <div class="more grid gap-4">
          <div v-for="group in groups" :key="group.title" role="group" :aria-label="group.title"><h3>{{ group.title }}</h3>
            <VerticalFields v-if="group.title === 'Path'" class="mb-3" :form="form" @edit="(key, value) => form[key] = value" />
            <div :class="group.columns ? 'speeds' : 'fields'">
              <template v-if="group.columns"><span /><strong>Without item</strong><strong>With item</strong></template>
              <template v-for="[key, label, hint, row, use] in group.fields" :key="key">
                <span v-if="row">{{ row }}<br><small>{{ use }}</small></span>
                <label class="grid content-start"><span v-if="!group.columns">{{ label }}</span>
                  <InputText data-ui="loop.input" :data-ui-key="key" v-model="form[key]" :aria-label="label" :placeholder="key === 'jointEmpty' ? form.jointSpeed + ' (same)' : ''" /><small>{{ hint }}</small>
                </label>
              </template>
            </div>
            <small v-if="group.hint">{{ group.hint }}</small>
          </div>
          <div role="group" aria-label="Force mode">
            <div class="flex items-center gap-2"><ToggleSwitch input-id="loop-contact" :pt="{ input: { 'data-ui': 'loop.contact' } }" v-model="forceMode" class="shrink-0" /><label for="loop-contact" class="font-semibold">Force mode on the last descent</label></div>
            <div v-if="forceMode" class="fields mt-2">
              <label v-for="[key, label, hint] in forceFields" :key="key" class="grid content-start">{{ label }}<InputText data-ui="loop.contact.input" :data-ui-key="key" v-model="form[key]" /><small>{{ hint }}</small></label>
            </div>
          </div>
        </div>
      </Disclosure>
    </div>
    <div class="grid gap-4">
      <div class="live-arm">
        <p v-if="hit" class="font-semibold text-red-700">{{ hit.move }} is blocked. {{ hit.parts.map(part).join(' and ') }}: {{ Math.max(0, Math.round(hit.gap_mm)) }} mm. The check needs {{ Math.ceil(hit.need_mm) }} mm.</p>
        <p v-if="!hit && agv.livePose && (liveBody.item_box || items.length) && open == null">Grip unknown. The view shows the item.</p>
        <div class="mb-1 flex items-center gap-3">
          <span><strong>{{ hit ? 'Blocked move' : 'Arm now' }}</strong><template v-if="!hit && !agv.livePose"> · No live arm data</template></span>
          <Button v-if="blocked" data-ui="loop.blocked" size="small" severity="secondary" :label="hit ? 'Show arm now' : 'Show blocked move'" @click="now = !now" />
        </div>
        <BoxView live :pose="agv.livePose" field="Arm now" :body="liveBody" :blocked="hit" :empty="!hit && open === true" />
      </div>
      <Disclosure v-if="views.length" toggle-id="loop.views" :open="form.viewsOpen" @toggle="form.viewsOpen = $event">
        <template #heading>Tank views · {{ tankNumbers }}</template>
        <div class="tanks" :class="{ many: views.length > 1 }">
          <BoxView v-for="(body, i) of views" :key="body.project" :collapsed="!form.viewsOpen" :hint="false" :field="'Loop ' + i"
            :body="body" :failure="jobReason || agv.error" @grip="points.set(body.project, $event)" @limit="boxLimits.set(body.project, $event)" />
        </div>
      </Disclosure>
    </div>
    <SidePanel><div class="grid gap-2">
      <p v-if="!agv.state.loop_available">The IPC Pick/place service is unavailable. Check the IPC link on AGV.</p>
      <p v-else-if="agv.state.operator_check">Open AGV. Complete Operator check.</p>
      <AgvOwnership v-else full :agv="agv" :loop="{ ...plan, grip, weights, forceMode, reason: plan.reason || boxReason, resume, start, pose: travel, savedAction, savedTool }" />
      <p v-if="agv.stale || oldReport">No current report. Check the IPC link on AGV.</p>
      <p>{{ oldReport || !agv.freshReport ? 'Station unknown' : current ? 'Station ' + current : 'Between stations' }}<span v-if="!oldReport && agv.state.owner"> · Lease {{ leaseTime(agv.state.lease_remaining_s == null ? null : agv.state.lease_remaining_s - agv.sampleElapsed) }}</span><span v-if="!oldReport && agv.state.arm_force" data-ui="loop.force" title="Force at the tool now, and the highest of the last 10 s"> · Force {{ agv.state.arm_force.now }} N, highest {{ agv.state.arm_force.highest }} N</span></p>
    </div></SidePanel>
  </section>
</template>

<style scoped>
section[data-ui="loop.panel"] > * { min-width:0; }
.wide { grid-column:1/-1; }
@media(min-width:1100px) {
  section[data-ui="loop.panel"] { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .live-arm :deep(canvas) { height:clamp(260px,38vh,420px); }
}
.tanks { display:grid; gap:1rem; }
@media(min-width:1700px) { .tanks.many { grid-template-columns:repeat(2,minmax(0,1fr)); } }
label.grid { display:grid; }
.live-arm p, .more h3 { margin:0 0 .4rem; }
.speeds { display:grid; grid-template-columns:minmax(0,1.3fr) repeat(2,minmax(0,1fr)); gap:.6rem .75rem; margin-bottom:.4rem; }
.fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(10rem,1fr)); gap:.75rem; }
.speeds label, .fields label { min-width:0; }
.run-status { border-left:4px solid var(--p-primary-color); padding:.45rem .8rem; overflow-wrap:anywhere; }
.run-status.interrupted { border-color:var(--p-orange-600); background:var(--p-orange-50); }
.run-status.succeeded { border-color:var(--p-green-600); }
.run-status p { margin:0 0 .25rem; }
.run-status :deep(.p-accordionpanel) { border:0; }
.run-status :deep(.p-accordionheader) { padding:.25rem 0; background:transparent; justify-content:flex-start; gap:.5rem; }
.run-status :deep(.p-accordioncontent-content) { padding:.25rem 0; background:transparent; }
:deep(.p-togglebutton-checked .p-togglebutton-content) { background:var(--p-primary-color); color:var(--p-primary-contrast-color); }
</style>
