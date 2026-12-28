<script setup>
import { computed, ref } from 'vue';
import { request } from './api';
import OperatorButton from './OperatorButton.vue';

// One press closes every record that needs no motion. Release Pause stays a separate motion button.
const { agv, card } = defineProps({ agv: { type: Object, required: true }, card: Boolean });
const STEPS = ['staff_stop', 'review', 'receipts', 'execution', 'homing'];  // The IPC accepts homing only in Dev mode.
const message = ref(''), working = ref(false);
const rows = computed(() => {
  const s = agv.state;
  return s.executor_reachable && !agv.serviceError && s.dev_holds?.nonce ? s.dev_holds.items : [];
});
const find = id => rows.value.find(row => row.id === id);
const open = computed(() => STEPS.map(find).filter(row => row && (row.id !== 'homing' || row.reset && agv.state.dev_mode === true)));
const blocked = computed(() => open.value.length && !open.value.some(row => row.reset) ? open.value[0] : null);
const target = computed(() => {
  const report = agv.freshReport;
  return !card && agv.state.dev_mode === true && !open.value.length && find('pause')?.reset && !(report?.station_arrival && report.current_station === report.target_station)
    ? report?.target_station : null;
});
const refusal = () => agv.feedback('unblock')?.tone === 'failed' ? agv.feedback('unblock').text : '';
const busy = computed(() => working.value || agv.busy ? 'Wait for the current request.' : '');
const wait = ms => new Promise(done => setTimeout(done, ms));

// The Stop that the person saw. A press must not close the records of a new one.
const stopId = () => agv.state.executor_stop?.stop_id;
async function reset(id, stop = stopId()) {
  const ticket = agv.state.staff_stop_ticket;  // A retry must not confirm a new Stop.
  const until = Date.now() + 8000;  // The IPC can be busy between two AGV reports.
  for (;;) {
    const nonce = agv.state.dev_holds?.nonce;
    try {
      if (id !== 'staff_stop') return await request('/api/dev-pose-bypass', { reset: id, nonce });
      await agv.post({ action: 'staff_stop', dev_reset: nonce, confirmed: true, operator: 'Dev console', stop_id: ticket?.stop_id,
        ticket_generation: ticket?.generation, robot_observed_stopped: true }, 'unblock');
      if (!refusal()) return;
      if (Date.now() > until) { message.value = refusal(); return; }
    } catch (error) {
      if (id === 'pause' || !error.status || error.status === 403 || Date.now() > until) throw error;
    }
    for (let i = 0; i < 6 && agv.state.dev_holds?.nonce === nonce; i++) { await wait(200); await agv.refreshPorts(); }
    if (!find(id)?.reset || stopId() && stopId() !== stop) return;
  }
}
async function run(work) {
  if (busy.value) return;
  working.value = true;
  message.value = '';
  try { await work(agv.haltRevision); }
  catch (error) { message.value = error.status ? error.message : 'Check the IPC status.'; }
  finally {
    await agv.refreshPorts();
    working.value = false;
  }
}
const unblock = () => run(async halt => {
  const stop = stopId();
  for (const id of STEPS) {
    // A closed step can release the next one a few reports later.
    for (let i = 0; i < 15 && find(id) && !find(id).reset; i++) { await wait(200); await agv.refreshPorts(); }
    if (agv.haltRevision !== halt || stopId() && stopId() !== stop) return;
    if (find(id)?.reset) { await reset(id, stop); await agv.refreshPorts(); }
  }
});
const release = () => run(async halt => {
  const station = target.value, generation = agv.state.stop_generation;
  if (agv.state.owner !== 'agv-page') {
    await agv.post({ action: 'claim_owner', owner: 'agv-page' }, 'unblock');
    if (refusal()) { message.value = refusal(); return; }
    await agv.refreshPorts();
  }
  // The AGV moves. Send this once, and only for the target and the Stop that the person saw.
  if (agv.haltRevision !== halt || target.value !== station || agv.state.stop_generation !== generation) {
    message.value = 'The AGV state changed. Press Release Pause again.';
    return;
  }
  await reset('pause');
});
</script>

<template>
  <div v-if="open.length || target || message" class="grid gap-1 px-1" data-ui="safety.unblock.panel" :data-ui-key="card ? 'card' : 'side'">
    <!-- A new Stop makes a new button. A press that started on the old one does nothing. -->
    <OperatorButton v-if="open.length" :id="card ? 'card-unblock' : 'unblock'" :key="agv.stopKey" data-ui="safety.unblock" :data-ui-key="card ? 'card' : 'side'" fluid explain
      :label="open[0].id === 'staff_stop' ? 'Unblock · The AGV and the arm stand still' : 'Unblock'"
      :why="blocked ? `${blocked.cause} ${blocked.remedy}` : busy" @press="unblock" />
    <OperatorButton v-if="target" id="release-pause" data-ui="safety.pause.release" motion fluid explain
      :label="'Release Pause · The AGV drives to station ' + target + (target > 1 ? ' or home to station 1' : '')" :why="busy" @press="release" />
    <p v-if="message" role="status" class="text-sm font-bold">{{ message }}</p>
  </div>
</template>
