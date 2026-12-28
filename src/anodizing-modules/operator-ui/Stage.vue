<script setup>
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
const confirmed = ref(false), hash = ref('');
const checks = ref({});
function clearChecks() { confirmed.value = false; checks.value = {}; }
watch(() => props.page, clearChecks);
const setup = computed(() => ({
  mount: 'The camera mount is rigid. The board is flat and measured. For Body, attach it to the flange. For Arm, keep it stationary.',
  visibility: 'The full board is visible. The robot is stationary.',
  area: 'The work area is clear. The emergency stop is accessible.',
  scene_reviewed: 'I reviewed and saved the Tool box scene for this robot and camera.',
  ...(stage.value === 'collect' ? { agv_off: 'The robot base cannot move.' } : {}),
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
    else notice.value = 'The project changed. Check the project and its SHA-256 before use.';
  } catch { if (current && !id.value) notice.value = 'Cannot read the project. Check the station link and the project SHA-256.'; }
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
    error.value = e.message;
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
    <fieldset :disabled="busy || job?.state === 'running'">
      <label>Stage <Select data-ui="stage.name" v-model="stage" @change="clearChecks"
        :options="['preview','board','plan','collect','reference','teach','locate','save_location']" /></label>
      <template v-if="automatic">
        <p v-if="stage === 'collect'">Body camera only. Attach the board to the flange. The robot moves after you select Arm.</p>
        <p v-else>Plan uses RTDE control. It can interrupt a robot program. It sends no moves.</p>
        <label v-for="(text, key) in setup" :key="key">
          <Checkbox data-ui="stage.setup" :data-ui-key="key" binary v-model="checks[key]" />{{text}}
        </label>
      </template>
      <label v-if="stage === 'reference'"><Checkbox data-ui="stage.tcp" binary v-model="confirmed" />The active TCP matches the project.</label>
      <label v-if="stage === 'teach'"><Checkbox data-ui="stage.fixed" binary v-model="confirmed" />The marker and object stayed in position.</label>
      <label v-if="['teach','locate','save_location'].includes(stage)">Project SHA-256 <InputText data-ui="stage.hash" v-model="hash" /></label>
      <template v-if="stage === 'save_location'">
        <label>Station <InputNumber data-ui="stage.station" :min="2" :max="255" v-model="station" /></label>
        <label>Tank tag <InputNumber data-ui="stage.tank" :min="1" :max="16" v-model="tank" /></label>
      </template>
      <p v-if="notice" role="alert">{{ notice }}</p>
      <p v-if="automatic && missing.length" role="status">Incomplete checks · {{ missing.map(key => key.replace('_', ' ')).join(', ') }}</p>
      <p v-if="!available">The stage service is unavailable.</p>
      <Button data-ui="stage.start" :disabled="!available || !!id || (automatic && missing.length > 0)" @click="start">Start stage</Button>
    </fieldset>
    <p v-if="error" role="alert">{{error}} <Button v-if="id" data-ui="stage.check" :disabled="busy" @click="send('poll')">Check job</Button></p>
    <template v-if="job">
      <p>{{ (job.camera_mount || job.result?.camera_mount) === 'body' ? 'Body camera' : 'Arm camera' }} · {{job.stage}} {{job.progress}} {{job.state}} {{job.result?.outcome}} {{job.result?.reason || job.error}}</p>
      <img v-if="job.image_jpeg_base64" :src="'data:image/jpeg;base64,'+job.image_jpeg_base64" alt="Latest camera image">
      <p v-if="job.stage === 'plan' && job.prompt">
        Check the image, angles and planned views.
        {{job.output.collision_scope === 'supervised_self' ? 'The checks exclude external objects.' : 'Check the cell coverage.'}}
      </p>
      <pre>{{job.result?.output || job.output}}</pre>
      <div v-if="job.prompt">
        <Button data-ui="stage.accept" :disabled="busy" @click="send('reply',{prompt:job.prompt,value:true})">{{job.stage === 'collect' ? 'Arm for this job' : job.stage === 'save_location' ? 'Save location' : job.stage === 'teach' ? 'Save pick' : 'Review complete'}}</Button>
        <Button data-ui="stage.cancel" :disabled="busy" @click="send('reply',{prompt:job.prompt,value:false})">Cancel</Button>
      </div>
    </template>
  </Disclosure>
</template>
