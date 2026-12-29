<script setup>
import { jobMessage } from '@station/remedies';
import { ref, computed, watch, onUnmounted } from 'vue';
import Button from 'openvue/button';
import Select from 'openvue/select';
import InputText from 'openvue/inputtext';
import InputNumber from 'openvue/inputnumber';
import Checkbox from 'openvue/checkbox';
import Disclosure from './Disclosure.vue';
import { request } from './api';
import { request as read } from '@station/api';
const props = defineProps({ page: String, ready: Boolean, available: { type: Boolean, default: true } });
const stage = ref(sessionStorage.getItem('stageName') || 'preview'), job = ref(null), error = ref(''), busy = ref(false);
const station = ref(Number(sessionStorage.getItem('stageStation') || 2));
const tank = ref(Number(sessionStorage.getItem('stageTank') || 1));
watch([stage, station, tank], ([name, place, tag]) => {
  sessionStorage.setItem('stageName', name);
  sessionStorage.setItem('stageStation', place ?? '');
  sessionStorage.setItem('stageTank', tag ?? '');
});
const labels = {
  preview: 'Camera preview', board: 'Check board', plan: 'Plan views', collect: 'Collect views',
  reference: 'Capture reference', teach: 'Teach PICK', locate: 'Locate marker', save_location: 'Save location',
};
const hints = {
  preview: 'Check the focus and the markers.', board: 'Keep the full board in view.',
  plan: 'The IPC takes control of the arm. This can interrupt a program. The arm does not move.',
  collect: 'Use the body camera. Attach the board to the flange. Arm for this job starts arm motion.',
  reference: 'Keep the full marker in view. A new reference needs a new PICK position.',
  teach: 'Use the pendant to put the arm at the PICK position.', locate: 'Keep the full marker in view.',
  save_location: 'Select the station and tank for this teaching.',
};
const checkNames = {mount: 'camera mount', visibility: 'board visibility', area: 'work area', scene_reviewed: 'Tool box', agv_off: 'AGV'};
const progress = computed(() => {
  const current = job.value;
  if (current.prompt) return 'Check the result below.';
  if (current.state === 'running') return 'In progress';
  return ({succeeded:'Complete', failed:'Failed', stopped:'Stopped'})[current.result?.outcome] || 'Check the result.';
});
const confirmed = ref(false), hash = ref('');
const checks = ref({});
function clearChecks() { confirmed.value = false; checks.value = {}; }
watch(() => props.page, clearChecks);
const setup = computed(() => ({
  mount: 'The camera mount is tight. The board is flat. Its dimensions are correct.',
  visibility: 'The camera sees the full board. The arm is still.',
  area: 'The work area is clear. The physical e-stop is in reach.',
  scene_reviewed: 'The saved Tool box matches this arm and camera.',
  ...(stage.value === 'collect' ? { agv_off: 'The AGV cannot move.' } : {}),
}));
const automatic = computed(() => ['plan', 'collect'].includes(stage.value));
const missing = computed(() => Object.keys(setup.value).filter(key => !checks.value[key]));
const notice = ref('');
const id = ref(sessionStorage.getItem('stageId'));
let timer, closed = false;
watch(() => props.ready, async (ready, _, cleanup) => {
  const project = sessionStorage.getItem('stageProject'), saved = sessionStorage.getItem('stageHash');
  if (!ready || id.value || !project || !saved || hash.value) return;
  let current = true;
  cleanup(() => { current = false; });
  try {
    const result = await read('/api/teacher-project?' + new URLSearchParams({ project }));
    if (!current || id.value || hash.value) return;
    if (result.project_sha256 === saved) hash.value = saved;
    else notice.value = 'The teaching changed. Check the project hash in More settings.';
  } catch { if (current && !id.value) notice.value = 'Cannot read the teaching. Check the IPC link. Check the project hash in More settings.'; }
}, { immediate: true });
watch(() => props.available, available => { if (available && id.value && !busy.value) send('poll'); }, { immediate: true });
onUnmounted(() => { closed = true; clearTimeout(timer); });
async function send(action, extra = {}) {
  clearTimeout(timer);
  busy.value = true;
  if (action !== 'poll') error.value = '';
  try {
    const next = await request('/api/calibration-stage', { action, job_id:id.value, ...extra });
    if (closed) return;
    error.value = '';
    job.value = next;
    if (next.state !== 'running') clearId();
    if (next.project_sha256 && next.result?.outcome === 'succeeded') {
      hash.value = next.project_sha256;
      notice.value = '';
      sessionStorage.setItem('stageProject', next.result.output?.project?.project || '');
      sessionStorage.setItem('stageHash', hash.value);
    }
    if (next.state === 'running') timer = setTimeout(() => send('poll'), 750);
  } catch (e) {
    if (action === 'start' && e.beforeSubmit) clearId();
    error.value = jobMessage(e.operatorMessage || e.message || 'No reply from the IPC. Check the IPC link.');
    if (e.hint) error.value += ' ' + e.hint;
    if (!closed && action === 'poll') timer = setTimeout(() => send('poll'), 1500);
  }
  finally { busy.value = false; }
}
function clearId() { id.value = null; sessionStorage.removeItem('stageId'); }
function start() {
  if (id.value || !props.available) return;
  id.value = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('');
  sessionStorage.setItem('stageId', id.value);
  const params = {stage:stage.value};
  if (automatic.value) Object.assign(params, checks.value);
  checks.value = {};
  if (stage.value === 'reference') params.tcp_confirmed = confirmed.value;
  if (stage.value === 'teach') params.marker_unchanged = confirmed.value;
  if (['teach','locate','save_location'].includes(stage.value)) params.project_sha256 = hash.value;
  if (stage.value === 'save_location') Object.assign(params,{station:station.value,tank:tank.value});
  confirmed.value = false;
  send('start',{params});
}
</script>
<template>
  <Disclosure toggle-id="stage.panel" @toggle="clearChecks">
    <template #heading>IPC Calibration stages</template>
    <fieldset class="grid gap-3" :disabled="busy || job?.state === 'running'">
      <label>Stage <Select fluid :option-label="value => labels[value]" data-ui="stage.name" v-model="stage" @change="clearChecks"
        :options="Object.keys(labels)" /><small>{{ hints[stage] }}</small></label>
      <template v-if="automatic">
        <p v-if="stage === 'plan'">For the body camera, attach the board to the flange. For the arm camera, keep the board still.</p>
        <label v-for="(text, key) in setup" :key="key">
          <Checkbox data-ui="stage.setup" :data-ui-key="key" binary v-model="checks[key]" />{{text}}
        </label>
      </template>
      <label v-if="stage === 'reference'"><Checkbox data-ui="stage.tcp" binary v-model="confirmed" />The active tool center point (TCP) matches the teaching.</label>
      <label v-if="stage === 'teach'"><Checkbox data-ui="stage.fixed" binary v-model="confirmed" />The marker and object stayed in position.</label>
      <div v-if="stage === 'save_location'" class="grid gap-3 sm:grid-cols-2">
        <label>Station <InputNumber data-ui="stage.station" :min="2" :max="255" v-model="station" />
          <small>Use the station at the tank.</small></label>
        <label>Tank <InputNumber data-ui="stage.tank" :min="1" :max="16" v-model="tank" />
          <small>Use the number on the tank tag.</small></label>
      </div>
      <template v-if="['teach','locate','save_location'].includes(stage)">
        <p v-if="!hash">Select Capture reference for a new teaching. For a saved teaching, check the project hash in More settings.</p>
        <Disclosure toggle-id="stage.settings"><template #heading>More settings</template>
          <label>Project hash (SHA-256) <InputText fluid data-ui="stage.hash" v-model="hash" />
            <small>Use the hash for the current teaching.</small></label>
        </Disclosure>
      </template>
      <p v-if="notice" role="alert">{{ notice }}</p>
      <p v-if="automatic && missing.length" role="status">Check {{ missing.map(key => checkNames[key]).join(', ') }}.</p>
      <p v-if="!available">The stage service is unavailable. Check the IPC link and the stage settings on the Dev console server.</p>
      <p v-else-if="id && !error">{{ job?.prompt ? 'Finish the review below.' : 'Wait for the current job.' }}</p>
      <Button class="justify-self-start" data-ui="stage.start" :disabled="!available || !!id || (automatic && missing.length > 0)" @click="start">Start stage</Button>
    </fieldset>
    <p v-if="error" role="alert">{{error}} <span v-if="id">Press Check job for the current result.</span> <Button v-if="id" data-ui="stage.check" :disabled="busy" @click="send('poll')">Check job</Button></p>
    <template v-if="job">
      <p role="status">
        <span v-if="job.camera_mount || job.result?.camera_mount">{{ (job.camera_mount || job.result?.camera_mount) === 'body' ? 'Body camera' : 'Arm camera' }} · </span>
        {{ labels[job.stage] || 'Stage' }} · {{ progress }}
      </p>
      <p v-if="job.result?.reason || job.error" role="alert">{{ jobMessage(job.result?.reason || job.error) }}</p>
      <Disclosure v-if="(job.result?.reason || job.error) && jobMessage(job.result?.reason || job.error) !== (job.result?.reason || job.error)" toggle-id="stage.report">
        <template #heading>Full report</template>{{ job.result?.reason || job.error }}
      </Disclosure>
      <img v-if="job.image_jpeg_base64" :src="'data:image/jpeg;base64,'+job.image_jpeg_base64" alt="Latest camera image">
      <p v-if="job.stage === 'plan' && job.prompt">
        {{ job.output.views }} views · Tilt {{ job.output.tilt_deg }}° · Roll {{ job.output.roll_deg }}°.
        Check the image and the plan in More settings.
        {{job.output.collision_scope === 'supervised_self' ? 'The checks exclude external objects.' : 'Check the cell coverage.'}}
      </p>
      <p v-if="job.stage === 'teach' && job.prompt">Check the TCP in More settings. Keep the arm still.</p>
      <p v-if="job.stage === 'save_location' && job.prompt">Station {{ job.output.station }} · Tank {{ job.output.tank }}</p>
      <Disclosure v-if="job.result?.output || job.output" toggle-id="stage.result">
        <template #heading>More settings · Stage result</template>
        <pre class="whitespace-pre-wrap break-words">{{job.result?.output || job.output}}</pre>
      </Disclosure>
      <div v-if="job.prompt" class="controls">
        <Button data-ui="stage.accept" :severity="job.stage === 'collect' ? 'warn' : undefined" :disabled="busy" @click="send('reply',{prompt:job.prompt,value:true})">{{job.stage === 'collect' ? 'Arm for this job' : job.stage === 'save_location' ? 'Save location' : job.stage === 'teach' ? 'Save PICK' : 'Review complete'}}</Button>
        <Button data-ui="stage.cancel" :disabled="busy" @click="send('reply',{prompt:job.prompt,value:false})">Cancel</Button>
      </div>
    </template>
  </Disclosure>
</template>
