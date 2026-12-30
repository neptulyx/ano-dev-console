<script setup>
import { computed, ref, watch } from 'vue';
import { request } from './api';
import { holds, openSteps, parkedPause, releaseTarget, STEPS } from './agvFeedback';
import OperatorButton from './OperatorButton.vue';

// One press closes every record that needs no motion. Release Pause stays a separate motion button.
const { agv, card } = defineProps({ agv: { type: Object, required: true }, card: Boolean });
const message = ref(''), working = ref(false);
const rows = computed(() => holds(agv));
const find = id => rows.value.find(row => row.id === id);
const open = computed(() => openSteps(agv));
const checkNames = { review: 'Operator check', receipts: 'Stop records', execution: 'Job check', homing: 'Station 1 check' };
const label = computed(() => {
  if (open.value[0]?.id === 'staff_stop') return 'Unblock · The AGV and the arm stand still';
  return 'Unblock · ' + open.value.map(row => checkNames[row.id]).join(' and ');
});
const blocked = computed(() => open.value.length && !open.value.some(row => row.reset) ? open.value[0] : null);
const sending = computed(() => !card && find('pause') && agv.state.halt_pending);
const parked = computed(() => parkedPause(agv));
const target = computed(() => card ? null : releaseTarget(agv));
const refusal = () => agv.feedback('unblock')?.tone === 'failed' ? agv.feedback('unblock').text : '';
const busy = computed(() => working.value || agv.busy ? 'Wait for the current request.' : '');
const wait = ms => new Promise(done => setTimeout(done, ms));

// The Stop that the person saw. A press must not close the records of a new one.
const stopId = () => agv.state.executor_stop?.stop_id;
// A refusal describes one Stop or one Pause. The next report can replace either one.
watch([stopId, () => Boolean(open.value.length), sending, target], () => { message.value = ''; });
async function reset(id, stop = stopId()) {
  let ticket = agv.state.staff_stop_ticket;  // A retry must not confirm a new Stop.
  const last = Date.now() + 60000;
  let until = Date.now() + 8000;  // The IPC can be busy between two AGV reports.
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
    // The IPC issues the ticket and accepts it only after its own work on this Stop.
    if (!ticket && agv.state.staff_stop_ticket?.stop_id === stop) ticket = agv.state.staff_stop_ticket;
    if (find('halt')) until = Math.min(last, Date.now() + 8000);
  }
}
async function run(work) {
  if (busy.value) return;
  working.value = true;
  message.value = '';
  try { await work(agv.haltRevision); }
  catch (error) { message.value = error.status ? error.message : 'No reply from the IPC. Check the IPC screen.'; }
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
  const station = target.value, here = parked.value, stop = stopId();
  if (!station) return;
  let generation = agv.state.stop_generation;
  if (agv.state.owner !== 'agv-page') {
    if (!await agv.post({ action: 'claim_owner', owner: 'agv-page' }, 'unblock')) {
      message.value = refusal();
      return;
    }
    generation = agv.state.stop_generation; // The IPC advances it when granting control.
    await agv.refreshPorts();
  }
  // The AGV moves. Send this once, and only for the target and the Stop that the person saw.
  if (agv.haltRevision !== halt || stopId() !== stop || target.value !== station || parked.value !== here ||
      agv.state.owner !== 'agv-page' || agv.state.stop_generation !== generation) {
    message.value = 'The AGV state changed. Check the target in Stations & move.';
    return;
  }
  await reset('pause');
});
</script>

<template>
  <div v-if="open.length || sending || target || message" class="grid gap-1 px-1" data-ui="safety.unblock.panel" :data-ui-key="card ? 'card' : 'side'">
    <!-- A new Stop makes a new button. A press that started on the old one does nothing. -->
    <OperatorButton v-if="open.length" :id="card ? 'card-unblock' : 'unblock'" :key="agv.stopKey" data-ui="safety.unblock" :data-ui-key="card ? 'card' : 'side'" fluid explain
      :label="label"
      :why="blocked ? `${blocked.cause} ${blocked.remedy}` : busy" @press="unblock" />
    <p v-if="sending" role="status">The IPC is still sending Pause. Wait for the AGV Stop to finish.</p>
    <OperatorButton v-if="target" :key="agv.stopKey + '-' + target + '-' + parked" id="release-pause" data-ui="safety.pause.release" motion fluid explain
      :label="parked ? 'Release Pause at station ' + target : 'Release Pause · The AGV drives to station ' + target + (target > 1 ? ' or home to station 1' : '') +
        (agv.state.tank_permit === 'arm' ? ' · Arm confirms tanks clear, equipment off' : '')" :why="busy" @press="release" />
    <p v-if="message" role="status" class="text-sm font-bold">{{ message }}</p>
  </div>
</template>
