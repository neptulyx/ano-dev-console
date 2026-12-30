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
import { numberError, footprints, weightsLine, previews } from '@station/boxView';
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
const form = reactive({ ...boundsDefaults, contactForce: '20', contactExtra: '5', verticalSpeed: '10', itemSpeed: '10', fastSpeed: '30', finalApproach: '100', blend: '0', itemHeight: '100', scene: stored('ano-manual-scene'), transfers: '1', A: '', B: '', only: '', item: '', ...draft, ...savedObject(loopKey) });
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
    for (const side of ['A', 'B']) if (form[side] && !projects.value.some(row => row.project === form[side])) form[side] = '';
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
function projectHint(side) {
  const project = form[side] || (side === 'B' && form.A);
  return stationHint(projects.value.find(row => row.project === project)?.station);
}
const job = computed(() => run.value?.job);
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
const current = computed(() => ['A', 'B'].find(side => agv.freshReport?.station_arrival === true &&
  agv.freshReport.current_station === run.value?.params['station_' + side.toLowerCase()]));
const interrupted = computed(() => step.value && step.value.step !== 'done' && job.value.outcome &&
  job.value.outcome !== 'succeeded');
watch(interrupted, value => { if (value) disarm(); });
const latest = computed(() => agv.state.latest_work_id ?? agv.state.latest_job_id);
const later = computed(() => latest.value && latest.value !== job.value?.job_id);
// Continue repeats the interrupted plan. It must be the plan that the page shows.
const resume = computed(() => interrupted.value && !later.value && (run.value.params.only || '') === only.value ? { ...run.value.params, continue_from: job.value.job_id } : null);
// Continue uses the saved job. Changes to the new setup do not change this step.
const savedAction = computed(() => {
  const s = step.value, p = resume.value;
  if (!s || !p) return '';
  const toSource = s.step === 'station' && s.previous === null; // The first trip goes to the source.
  const side = s.step === 'pick' || toSource ? s.source : s.target;
  const station = p['station_' + (side || 'A').toLowerCase()];
  if (s.step === 'station') return `Continue to station ${station}, then ${p.only || (toSource ? 'PICK' : 'PLACE')}`;
  return `Continue · ${s.step.toUpperCase()} at station ${station}`;
});
const savedTool = computed(() => nameOf(resume.value?.collision_scene).split('+').join(' + '));
const lastGrip = computed(() => job.value?.checkpoint?.confirmed?.findLast(row =>
  row.effect === 'pick' || row.effect === 'place')?.value);
const itemReport = computed(() => {
  if (step.value?.reply && step.value.item_state === 'open_acknowledged_unverified') return 'Open command accepted. Check the item.';
  if (step.value?.reply && step.value.item_state === 'close_acknowledged_unverified') return 'Close command accepted. Check the item.';
  return 'Item position unknown. Check the item.';
});
const steps = { station: 'AGV trip', pick: 'PICK', place: 'PLACE', done: 'Complete' };
const fieldHint = {
  jointSpeed: 'Speed for a joint move.', itemHeight: 'Height above the end position for the item.',
  contactForce: 'Enter 10 to 60.',
  contactExtra: 'Enter 0 to 20 below the taught height.',
  finalApproach: 'Last descent and first lift. Enter 20 to 100.',
  blend: 'Enter 0 to 50. At 0, the arm stops after each move.',
  fastSpeed: 'Speed above the final approach.', fastItemSpeed: 'Use a lower speed if the liquid can move the parts.', verticalSpeed: 'Speed with the gripper empty.',
  itemSpeed: 'Speed with an item in the gripper.', workMin: 'Lowest X, Y and Z in order.', workMax: 'Highest X, Y and Z in order.',
};
const modes = [{ value: 'PICK', label: 'Single PICK' }, { value: 'PLACE', label: 'Single PLACE' }, { value: 'LOOP', label: 'Loop' }];
const only = computed(() => agv.state.executor_health?.single_step ? form.only : '');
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
const setup = computed(() => {
  const [a, b] = [form.A, !only.value && form.B || form.A].map(name => projects.value.find(row => row.project === name));
  if (![a, b].every(row => Number.isInteger(row?.station) && row.station >= 2 && Number.isInteger(row.tank) && row.tank > 0)
      || a.project !== b.project && (a.station === b.station || a.tank === b.tank)) {
    return { reason: only.value ? 'Select the teaching for the tank.' :
      'Select the two tanks. Use different stations and tanks, or the same teaching for A and B.' };
  }
  try {
    return { params: { project: a.project, place_project: b.project, station_a: a.station, tank_a: a.tank,
      station_b: b.station, tank_b: b.tank, transfers: only.value ? 1 : range(form.transfers, 1, 100, 'transfers', true), ...(only.value && { only: only.value }),
      ...(itemBox.value && { item_box: itemBox.value }), ...limits(), speed_mm_s: range(form.verticalSpeed, 1, 100, 'vertical speed without item in mm/s'),
      final_approach_mm: range(form.finalApproach, 20, 100, 'final approach in mm'),
      blend_mm: range(form.blend, 0, 50, 'smooth moves in mm'),
      item_speed_mm_s: range(form.itemSpeed, 1, 100, 'vertical speed with item in mm/s'),
      fast_speed_mm_s: range(form.fastSpeed, 1, 100, 'fast speed without item in mm/s'), fast_item_speed_mm_s: range(form.fastItemSpeed, 1, 100, 'fast speed with item in mm/s'), item_height_mm: range(form.itemHeight, 0, 1200, 'item height in mm'), reuse_taught_offset: true, operator_path_approved: true,
      tcp_confirmed: true, held_envelope_confirmed: true } };
  } catch (problem) {
    return { reason: problem.message };
  }
});
const plan = computed(() => {
  if (!forceMode.value || !setup.value.params) return setup.value;
  try {
    return { params: { ...setup.value.params,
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
const views = computed(() => previews(setup.value.params ?? {}));
const boxLimits = reactive(new Map());
const points = reactive(new Map());
const grip = computed(() => views.value.map(row => points.get(row.project) || 'See tool or teaching').join(' / '));
const boxReason = computed(() => views.value.map(row => boxLimits.get(row.project)).find(Boolean));
</script>

<template>
  <section data-ui="loop.panel" aria-label="Pick/place loop" class="mb-4 grid gap-3">
    <div>
      <SelectButton v-if="agv.state.executor_health?.single_step" data-ui="loop.action" aria-label="Action" class="mb-3" size="large" :allow-empty="false"
        :model-value="only || 'LOOP'" :options="modes" option-label="label" option-value="value" @update:model-value="form.only = $event === 'LOOP' ? '' : $event" />
      <h2>{{ only ? 'Single ' + only : 'Pick/place loop' }}</h2>
      <p>{{ { PICK: 'The AGV goes to the selected station if necessary. The arm takes the item and returns to the travel pose.',
        PLACE: 'The AGV goes to the selected station if necessary. The arm puts the item in the tank and returns to the travel pose.' }[only] ||
        'The first transfer goes from A to B. Each transfer reverses the direction. For one tank, select the same teaching twice.' }}</p>
      <div class="saved-bar" role="group" :aria-label="only ? 'Single step setup' : 'Loop setup'">
        <label v-for="side in only ? ['A'] : ['A','B']" :key="side">{{ { PICK: 'Pick from', PLACE: 'Place in' }[only] || { A: 'Pick from (A)', B: 'Place in (B)' }[side] }}
          <ProjectChoice :path="form[side] || (side === 'B' ? form.A : '')" :projects="projects" :field="'Loop ' + side" @choose="form[side] = $event" />
          <small :class="{ 'font-bold': projectHint(side) }">{{ projectHint(side) || 'The teaching sets the station and camera.' }}</small>
        </label>
        <label v-if="!only">Transfers (1 to 100)
          <InputText data-ui="loop.transfers" v-model="form.transfers" inputmode="numeric" />
          <small>One transfer is one PICK and one PLACE.</small>
        </label>
      </div>
      <div class="saved-bar mt-3" role="group" aria-label="Boxes">
        <BoxChoice :rows="boxes" :path="form.scene" field="Loop" hints @choose="chooseBoxes" @error="boxError = $event" />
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
      </div>
    </div>
    <p v-for="row in agv.state.executor_health?.station_errors" :key="[row.project, row.station].join('/')" :title="row.reason">
      <template v-if="row.project">{{ nameOf(row.project) }} · </template><template v-if="row.station">Station {{ row.station }} · </template>{{ jobMessage(row.reason) }}
    </p>
    <p v-if="box">{{ weightsLine(box, itemBox) }}</p>
    <p v-if="boxError" role="alert">{{ boxError }}</p>
    <p v-if="error">{{ error }} <Button data-ui="loop.retry" @click="loadProjects">Retry</Button></p>
    <div v-if="views.length" class="grid gap-3" :class="{ 'md:grid-cols-2': views.length > 1 }">
      <BoxView v-for="(body, i) of views" :key="body.project" :field="'Loop ' + i" :body="body" :failure="jobReason || agv.error" @grip="points.set(body.project, $event)"
        @limit="boxLimits.set(body.project, $event)" />
    </div>
    <div v-if="run" class="run-status" :class="{ interrupted }" role="status">
      <p><strong>{{ run.params.pose ? POSES[run.params.pose] : run.params.only ? 'Single ' + run.params.only : 'Loop' }}</strong> · {{ job?.outcome || job?.state || 'Check the IPC for the job result.' }}</p>
      <p v-if="run.params.contact_force_n">Job with force mode · Contact force {{ run.params.contact_force_n }} N · Extra depth {{ run.params.contact_extra_mm ?? 5 }} mm</p>
      <p v-if="step?.contact">{{ step.contact.operation }} · {{ step.contact.reason }} · {{ step.contact.height_mm }} mm from the taught height</p>
      <p v-if="!run.params.pose">Final approach · {{ run.params.final_approach_mm ?? 100 }} mm</p>
      <p v-if="jobReason" class="font-semibold">{{ jobMessage(jobReason) }}</p>
      <p v-if="!run.params.pose"><template v-if="step?.reply">Last gripper reply · {{ step.reply }}<template v-if="lastGrip"> at station {{ lastGrip }}</template></template><template v-else>No completed grip step in this job</template>. {{ itemReport }}</p>
      <p v-if="interrupted">If necessary, press Move to travel pose.
        <span v-if="later">The IPC accepted a later job. Check the new setup before you start again.</span>
        <span v-else-if="!agv.state.loop_available">Check the IPC link on AGV.</span>
        <span v-else-if="agv.state.operator_check">Open AGV. Complete Operator check.</span>
        <span v-else-if="resume">Continue repeats the saved step. {{ only || 'Start' }} uses the new setup.
          <span v-if="step.step === 'pick'">If the gripper may hold the item, check it. Hold the item and press Open gripper before Continue. Or use Single PLACE.</span>
        </span>
        <span v-else>Select {{ run.params.only ? 'Single ' + run.params.only : 'Loop' }} to see Continue.</span>
      </p>
      <p v-for="side in run.params.pose ? [] : run.params.only ? ['A'] : ['A', 'B']" :key="side">
        {{ run.params.only ? '' : side + ' · ' }}{{ nameOf(side === 'A' ? run.params.project : run.params.place_project) }}
        · Tank {{ run.params['tank_' + side.toLowerCase()] }} · Station {{ run.params['station_' + side.toLowerCase()] }}
        {{ cameraLabel(projects.find(row => row.project === (side === "A" ? run.params.project : run.params.place_project))) }}
        <strong v-if="resume">{{ stationHint(run.params['station_' + side.toLowerCase()]) }}</strong>
      </p>
      <p v-if="step && !run.params.only">From {{ step.source }} to {{ step.target }} · Now at {{ current || 'unknown station' }} · Step {{ steps[step.step] || 'Unknown' }} · Transfers {{ step.completed }}/{{ step.transfers || run.params.transfers }}</p>
      <p v-if="step?.payload_warning">{{ step.payload_warning }}</p>
      <p v-if="step?.force_n">Highest force · down {{ step.force_n.approaching ?? 'unknown' }} N · up {{ step.force_n.withdrawing ?? 'unknown' }} N</p>
    </div>
    <p v-if="agv.state.executor_stop">Stop · {{ agv.state.stop_unconfirmed ? 'Unconfirmed' : 'See Details under Stop.' }}</p>
    <p v-if="agv.state.executor_stop?.devices">Stop confirmation ·
      AGV {{ agv.state.executor_stop.devices.agv?.confirmed ? 'Yes' : 'Pending' }} ·
      Arm {{ agv.state.executor_stop.devices.robot?.required === false ? 'Not required' : agv.state.executor_stop.devices.robot?.confirmed ? 'Yes' : 'Pending' }}
    </p>
    <Disclosure toggle-id="loop.more">
      <template #heading>More settings</template>
      <p v-if="jobReason && jobMessage(jobReason) !== jobReason">Job report · {{ jobReason }}</p>
      <p v-if="reportId" :id="reportId">Job number · {{ run.job_id || job.job_id }}</p>
      <div class="grid items-end gap-3 md:grid-cols-3">
        <label v-for="[key, label] in [boundsFields[3], ['fastSpeed', 'Fast speed without item (mm/s, maximum 100)'], ['fastItemSpeed', 'Fast speed with item (mm/s, maximum 100)'],
          ['finalApproach', 'Final approach (mm)'],
          ['verticalSpeed', 'Final speed without item (mm/s, maximum 100)'], ['itemSpeed', 'Final speed with item (mm/s, maximum 100)'],
          ['blend', 'Smooth moves (mm)'], ...boundsFields.slice(1, 3)]" :key="key" class="grid">
          {{ label }}<InputText data-ui="loop.input" :data-ui-key="key" v-model="form[key]" /><small>{{ fieldHint[key] }}</small>
        </label>
      </div>
      <div class="grid items-center gap-3 md:grid-cols-3">
        <div class="flex items-center gap-2"><ToggleSwitch input-id="loop-contact" :pt="{ input: { 'data-ui': 'loop.contact' } }" v-model="forceMode" class="shrink-0" /><label for="loop-contact">Force mode on the last descent</label></div>
        <label v-for="[key, label] in forceMode ? [['contactForce', 'Contact force (N)'], ['contactExtra', 'Extra depth (mm)']] : []" :key="key" class="grid">
          {{ label }}<InputText data-ui="loop.contact.input" :data-ui-key="key" v-model="form[key]" /><small>{{ fieldHint[key] }}</small>
        </label>
      </div>
    </Disclosure>
    <SidePanel><div class="grid gap-2">
      <p v-if="!agv.state.loop_available">The IPC Pick/place service is unavailable. Check the IPC link on AGV.</p>
      <p v-else-if="agv.state.operator_check">Open AGV. Complete Operator check.</p>
      <AgvOwnership v-else full :agv="agv" :loop="{ ...plan, grip, weights, forceMode, reason: plan.reason || boxReason, resume, start, pose: travel, savedAction, savedTool }" />
      <p v-if="agv.stale || agv.serviceError || agv.state.executor_reachable === false">No current report. Check the IPC link on AGV.</p>
      <p v-if="job?.state === 'running' && run.params.tank_a" :aria-details="reportId">
        <template v-if="run.params.only">{{ run.params.only }} · Tank {{ run.params.tank_a }}</template>
        <template v-else>A · Tank {{ run.params.tank_a }} · B · Tank {{ run.params.tank_b }}</template>
      </p>
      <p>Station {{ agv.freshReport?.current_station ?? 'Unknown' }}<span v-if="agv.state.owner"> · Lease {{ leaseTime(agv.state.lease_remaining_s == null ? null : agv.state.lease_remaining_s - agv.sampleElapsed) }}</span><span v-if="agv.state.arm_force" data-ui="loop.force" title="Force at the tool now, and the highest of the last 10 s"> · Force {{ agv.state.arm_force.now }} N, highest {{ agv.state.arm_force.highest }} N</span></p>
    </div></SidePanel>
  </section>
</template>

<style scoped>
.run-status { border-left: 4px solid var(--p-primary-color); padding: .45rem .8rem; overflow-wrap: anywhere; }
.run-status.interrupted { border-color: var(--p-orange-600); background: var(--p-orange-50); }
.run-status p { margin: 0 0 .25rem; }
:deep(.p-togglebutton-checked .p-togglebutton-content) { background: var(--p-primary-color); color: var(--p-primary-contrast-color); }
</style>
