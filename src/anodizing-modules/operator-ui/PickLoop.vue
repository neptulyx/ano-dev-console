<script setup>
import { cameraLabel } from '@station/cameraLabel';
import { computed, watch, reactive, ref } from 'vue';
import Button from 'openvue/button';
import InputText from 'openvue/inputtext';
import Select from 'openvue/select';
import Disclosure from './Disclosure.vue';
import ProjectChoice from '@station/ProjectChoice.vue';
import SidePanel from '@station/SidePanel.vue';
import SelectButton from 'openvue/selectbutton';
import BoxChoice from '@station/BoxChoice.vue';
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
const form = reactive({ ...boundsDefaults, verticalSpeed: '10', itemSpeed: '10', fastSpeed: '30', itemHeight: '100', scene: stored('ano-manual-scene'), transfers: '1', A: '', B: '', only: '', item: '', ...draft, ...savedObject(loopKey) });
// Teaching opens this page with its project. The usual next step is one PICK.
const handed = savedObject('ano-handoff-pick-place').project;
if (handed) Object.assign(form, { A: handed, only: 'PICK' });
store('ano-handoff-pick-place', null);
watch(form, values => {
  Object.assign(draft, values);
  store(loopKey, JSON.stringify(values));
}, { flush: 'sync' });
// The tool box file can contain boxes of items. Without a selection, the IPC uses all of them.
const box = computed(() => boxes.value.find(({ path }) => path === form.scene || form.scene && path.endsWith('/' + form.scene)));
const limits = () => bounds({ ...form, scene: box.value?.path ?? '' });  // A deleted file is not sent.
const items = computed(() => (box.value?.attached ?? [])
  .filter(({ name }) => name.startsWith('item_')).map(({ name, size_mm }) => ({ name, label: `${itemLabel(name)} · ${size_mm.join(' × ')} mm` })));
const itemLabel = name => name.slice(5).replaceAll('_', ' ').replace(/^./, letter => letter.toUpperCase());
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
    if (current === revision) error.value = 'Cannot read the projects. Check the station link.';
  }
  if (current === revision) await readBoxes();
}
watch(() => ready, loadProjects, { immediate: true });
const run = computed(() => agv.state.pick_place_loop);
const job = computed(() => run.value?.job);
const step = computed(() => job.value?.checkpoint?.loop);
const current = computed(() => ['A', 'B'].find(side => agv.freshReport?.station_arrival === true &&
  agv.freshReport.current_station === run.value?.params['station_' + side.toLowerCase()]));
const interrupted = computed(() => step.value && step.value.step !== 'done' && job.value.outcome &&
  job.value.outcome !== 'succeeded');
watch(interrupted, value => { if (value) disarm(); });
const later = computed(() => agv.state.latest_job_id && agv.state.latest_job_id !== job.value?.job_id);
// Continue repeats the interrupted plan. It must be the plan that the page shows.
const resume = computed(() => interrupted.value && !later.value && (run.value.params.only || '') === only.value ? { ...run.value.params, continue_from: job.value.job_id } : null);
const modes = [{ value: 'PICK', label: 'Single PICK' }, { value: 'PLACE', label: 'Single PLACE' }, { value: 'LOOP', label: 'Loop' }];
const only = computed(() => agv.state.executor_health?.single_step ? form.only : '');
const elsewhere = computed(() => only.value && plan.value.params && !(agv.freshReport?.station_arrival === true &&
  agv.freshReport.current_station === plan.value.params.station_a) ? `Go to station ${plan.value.params.station_a}, then ` : '');
const start = computed(() => elsewhere.value + (({ PICK: 'PICK · gripper is empty', PLACE: 'PLACE · item is in the gripper' })[only.value] || 'Start'));
const travel = computed(() => {
  const station = agv.freshReport?.station_arrival === true && agv.freshReport.current_station;
  if (!station) return { reason: 'The AGV must stand at a station.' };
  if (!plan.value.params) return { reason: 'Complete the setup first.' };
  const { project, speed_mm_s, item_speed_mm_s } = plan.value.params;
  // The page does not know if the gripper holds an item.
  return { params: { pose: 'travel', station, project, ...limits(), speed_mm_s: Math.min(speed_mm_s, item_speed_mm_s) } };
});
const plan = computed(() => {
  const [a, b] = [form.A, !only.value && form.B || form.A].map(name => projects.value.find(row => row.project === name));
  if (![a, b].every(row => Number.isInteger(row?.station) && row.station >= 2 && Number.isInteger(row.tank) && row.tank > 0)
      || a.project !== b.project && (a.station === b.station || a.tank === b.tank)) {
    return { reason: only.value ? 'Select the tank first.' :
      'Select the two tanks. A and B need different stations, or the same teaching.' };
  }
  try {
    return { params: { project: a.project, place_project: b.project, station_a: a.station, tank_a: a.tank,
      station_b: b.station, tank_b: b.tank, transfers: only.value ? 1 : range(form.transfers, 1, 100, 'transfers', true), ...(only.value && { only: only.value }),
      ...(itemBox.value && { item_box: itemBox.value }), ...limits(), speed_mm_s: range(form.verticalSpeed, 1, 100, 'vertical speed without item in mm/s'),
      item_speed_mm_s: range(form.itemSpeed, 1, 100, 'vertical speed with item in mm/s'),
      fast_speed_mm_s: range(form.fastSpeed, 1, 100, 'fast vertical speed in mm/s'), item_height_mm: range(form.itemHeight, 0, 800, 'item height in mm'), reuse_taught_offset: true, operator_path_approved: true,
      tcp_confirmed: true, held_envelope_confirmed: true } };
  } catch (problem) {
    return { reason: problem.message };
  }
});
</script>

<template>
  <section data-ui="loop.panel" aria-label="Pick/place loop" class="mb-4 grid gap-3">
    <div>
      <SelectButton v-if="agv.state.executor_health?.single_step" data-ui="loop.action" aria-label="Action" class="mb-3" size="large" :allow-empty="false"
        :model-value="only || 'LOOP'" :options="modes" option-label="label" option-value="value" @update:model-value="form.only = $event === 'LOOP' ? '' : $event" />
      <h2>{{ only ? 'Single ' + only : 'Pick/place loop' }}</h2>
      <p>{{ { PICK: 'The AGV goes to the station of this teaching if it is not there. The arm takes the item. Then it goes back to the travel pose.',
        PLACE: 'The AGV goes to the station of this teaching if it is not there. The arm puts the item in the tank. Then it goes back to the travel pose.' }[only] ||
        'The arm takes the item at A and puts it at B. The AGV moves between the tanks. For one tank, select the same tank for A and B.' }}</p>
      <div class="saved-bar" role="group" :aria-label="only ? 'Single step setup' : 'Loop setup'">
        <label v-for="side in only ? ['A'] : ['A','B']" :key="side">{{ { PICK: 'Pick from', PLACE: 'Place in' }[only] || { A: 'Pick from (A)', B: 'Place in (B)' }[side] }}
          <ProjectChoice :path="form[side] || (side === 'B' ? form.A : '')" :projects="projects" :field="'Loop ' + side" @choose="form[side] = $event" />
          <small>The saved teaching of the tank. It sets the station and the camera.</small>
        </label>
        <label v-if="!only">Transfers (1 to 100)
          <InputText data-ui="loop.transfers" v-model="form.transfers" inputmode="numeric" />
          <small>How many times the item moves.</small>
        </label>
      </div>
      <div class="saved-bar mt-3" role="group" aria-label="Boxes">
        <BoxChoice :rows="boxes" :path="form.scene" field="Loop" hints @choose="chooseBoxes" @error="boxError = $event" />
        <label v-if="items.length">Item in the gripper
          <Select data-ui="loop.item" aria-label="Item in the gripper" :options="[{ name: 'all', label: 'All item boxes' }, ...items]" option-label="label" option-value="name"
            :model-value="itemBox || 'all'" @update:model-value="form.item = $event" />
          <small>The path check adds this box while the gripper holds the item.</small>
        </label>
      </div>
    </div>
    <p v-for="row in agv.state.executor_health?.station_errors" :key="[row.project, row.station].join('/')">
      {{ nameOf(row.project) }} · Station {{ row.station ?? 'Unknown' }} · {{ row.reason }}
    </p>
    <p v-if="boxError" role="alert">{{ boxError }}</p>
    <p v-if="error">{{ error }} <Button data-ui="loop.retry" @click="loadProjects">Retry</Button></p>
    <Disclosure toggle-id="loop.more">
      <template #heading>More settings</template>
      <div class="grid items-end gap-3 md:grid-cols-3">
        <label v-for="[key, label] in [boundsFields[3], ['itemHeight', 'Item height (mm, maximum 800)'], ['fastSpeed', 'Fast vertical speed (mm/s, maximum 100)'],
          ['verticalSpeed', 'Last 100 mm without item (mm/s, maximum 100)'], ['itemSpeed', 'Last 100 mm with item (mm/s, maximum 100)'], ...boundsFields.slice(1, 3)]" :key="key" class="grid">
          {{ label }}<InputText data-ui="loop.input" :data-ui-key="key" v-model="form[key]" />
        </label>
      </div>
    </Disclosure>
    <SidePanel><div class="grid gap-2">
      <p v-if="!agv.state.loop_available">The IPC Pick/place service is unavailable.</p>
      <p v-else-if="agv.state.operator_check">Complete Operator check on the AGV page.</p>
      <AgvOwnership v-else full :agv="agv" :loop="{ ...plan, resume, start, pose: travel }" />
      <p v-if="agv.stale || agv.serviceError || agv.state.executor_reachable === false">Status unavailable. The values below are the last report.</p>
      <p>Station {{ agv.freshReport?.current_station ?? 'Unknown' }}<span v-if="agv.state.owner"> · Lease {{ leaseTime(agv.state.lease_remaining_s == null ? null : agv.state.lease_remaining_s - agv.sampleElapsed) }}</span><span v-if="agv.state.arm_force" data-ui="loop.force" title="Force at the tool now, and the highest of the last 10 s"> · Force {{ agv.state.arm_force.now }} N, highest {{ agv.state.arm_force.highest }} N</span></p>
      <div v-if="run" role="status">
        <p :title="'Job ' + (run.job_id || job?.job_id)"><strong>{{ run.params.pose ? POSES[run.params.pose] : run.params.only ? 'Single ' + run.params.only : 'Loop' }}</strong> · {{ job?.outcome || job?.state || 'Check the IPC for the job result.' }}</p>
        <p v-for="side in run.params.pose ? [] : run.params.only ? ['A'] : ['A', 'B']" :key="side">
          {{ run.params.only ? '' : side + ' · ' }}{{ nameOf(side === 'A' ? run.params.project : run.params.place_project) }}
          · Tank {{ run.params['tank_' + side.toLowerCase()] }} · Station {{ run.params['station_' + side.toLowerCase()] }}
          {{ cameraLabel(projects.find(row => row.project === (side === "A" ? run.params.project : run.params.place_project))) }}
        </p>
        <p v-if="step && !run.params.only">From {{ step.source }} to {{ step.target }} · Current endpoint {{ current || 'Unknown' }} · Step {{ step.step }} · Transfers {{ step.completed }}/{{ step.transfers || run.params.transfers }}</p>
        <p v-if="!run.params.pose">Item state · {{ step?.item_state || 'unknown' }} · Last gripper reply · {{ step?.reply || 'Unknown' }}</p>
        <p v-if="step?.force_n">Highest force · down {{ step.force_n.approaching ?? 'unknown' }} N · up {{ step.force_n.withdrawing ?? 'unknown' }} N</p>
        <p v-if="job?.result?.reason || job?.error">{{ job.result?.reason || job.error }}</p>
        <p v-if="interrupted">Check the item. If necessary, press Move the arm to the travel pose.
          <span v-if="later">The IPC accepted a later job. You cannot continue this one. Start again.</span>
          <span v-else>Start again. Continue repeats the interrupted step.</span>
        </p>
      </div>
      <p v-if="agv.state.executor_stop">Stop {{ agv.state.executor_stop.stop_id }} · {{ agv.state.stop_unconfirmed ? 'Unconfirmed' : 'Check the Stop bar.' }}</p>
      <p v-if="agv.state.executor_stop?.devices">Stop confirmation ·
        AGV {{ agv.state.executor_stop.devices.agv?.confirmed ? 'Yes' : 'Pending' }} ·
        Robot {{ agv.state.executor_stop.devices.robot?.required === false ? 'Not required' : agv.state.executor_stop.devices.robot?.confirmed ? 'Yes' : 'Pending' }}
      </p>
    </div></SidePanel>
  </section>
</template>

<style scoped>
:deep(.p-togglebutton-checked .p-togglebutton-content) { background: var(--p-primary-color); color: var(--p-primary-contrast-color); }
</style>
