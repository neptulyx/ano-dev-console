<script setup>
import Disclosure from './Disclosure.vue';
import { computed, onBeforeUnmount, ref } from 'vue';
import Card from 'openvue/card';
import OperatorButton from './OperatorButton.vue';
import { request } from './api';

const { readOnly } = defineProps({ readOnly: Boolean });
const ROBOT = { arm_on: 'Power on arm', arm_brakes: 'Release brakes', arm_off: 'Power off arm', ur_off: 'Shut down controller' };
const LABEL = { ...ROBOT, ipc_off: 'Shut down IPC' };
const REVIEW = {
  arm_brakes: 'Keep clear of the arm. It can move a little when the brakes release.',
  ur_off: 'Only the pendant can start the UR10e controller again.',
  ipc_off: 'The UR10e shuts down first. Wait until the IPC power light goes out. Then turn off the AGV. Only the IPC power button can start the IPC again.',
};
const state = ref(null), review = ref(''), sending = ref(false), refused = ref('');
const note = computed(() => sending.value ? 'Wait for the IPC.' : refused.value ||
  (readOnly ? 'Select Sign in to use the power buttons.' : state.value ? state.value.reason ||
    (state.value.actions?.includes('arm_on') ? 'Press Power on arm before Release brakes.' :
      state.value.actions?.includes('arm_brakes') ? 'Press Release brakes to prepare the arm.' :
      'Check the UR10e state on the pendant for other power actions.') : 'No power report. Check the IPC link.'));
const why = action => !readOnly && !sending.value && state.value?.actions?.includes(action) ? '' : 'Unavailable';
let timer, open = true;

async function refresh() {
  clearTimeout(timer);
  const next = await request('/api/ur-power', null, 3000).catch(() => null);
  if (!open) return;
  state.value = next;
  clearTimeout(timer);
  timer = setTimeout(refresh, 1500);
}
async function send(action) {
  review.value = refused.value = '';
  sending.value = true;
  try {
    await request('/api/ur-power', { action }, 15000);
  } catch (error) {
    refused.value = error.status ? error.message : 'No reply from the IPC. Check its state.';
  }
  sending.value = false;
  if (open) void refresh();
}
function press(action) {
  if (REVIEW[action]) review.value = action;
  else void send(action);
}
onBeforeUnmount(() => { open = false; clearTimeout(timer); });
void refresh();
</script>

<template>
  <Card data-ui="agv.power" class="agv-surface" role="presentation">
    <template #title><h2>Power</h2></template>
    <template #content>
      <p>UR10e: <strong>{{ state?.text ?? 'Unknown' }}</strong></p>
      <Disclosure v-if="state?.mode" toggle-id="power.ur.info"><template #heading>UR10e details</template>{{ state.mode }} · Program {{ state.program_state ?? 'unknown' }}</Disclosure>
      <div class="controls">
        <OperatorButton v-for="(label, action) in ROBOT" :motion="action === 'arm_brakes'" :id="'power-' + action" :key="action" data-ui="agv.power.robot" :data-ui-key="action"
          :label="label" :why="why(action)" why-id="agv-power-note" @press="press(action)" />
      </div>
      <p>IPC</p>
      <div class="controls">
        <OperatorButton id="power-ipc_off" data-ui="agv.power.ipc" :label="LABEL.ipc_off" :why="why('ipc_off')" why-id="agv-power-note"
          @press="press('ipc_off')" />
      </div>
      <section v-if="review" data-ui="agv.power.review" role="dialog" :aria-label="LABEL[review]">
        <p>{{ REVIEW[review] }}</p>
        <div class="controls">
          <OperatorButton id="power-confirm" :motion="review === 'arm_brakes'" data-ui="agv.power.confirm" primary :label="LABEL[review]" :why="why(review)" why-id="agv-power-note"
            @press="send(review)" />
          <OperatorButton id="power-cancel" data-ui="agv.power.cancel" label="Cancel" @press="review = ''" />
        </div>
      </section>
      <p id="agv-power-note" role="status">{{ note }}</p>
    </template>
  </Card>
</template>
