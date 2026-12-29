<script setup>
import { computed, ref } from 'vue';
import Card from 'openvue/card';
import InputNumber from 'openvue/inputnumber';
import Message from 'openvue/message';
import { request } from './api';
import OperatorButton from './OperatorButton.vue';

// The IPC sends the names, the ranges and the defaults. It also checks each value.
const { agv } = defineProps({ agv: { type: Object, required: true } });
const rows = computed(() => agv.state.dev_mode === true && agv.state.executor_reachable && !agv.serviceError && agv.state.stop_limits || []);
const edited = ref({}), working = ref(false), message = ref('');
const groups = computed(() => [...new Set(rows.value.map(row => row.group))].map(name => [name, rows.value.filter(row => row.group === name)]));
const value = row => edited.value[row.id] ?? row.value;
const changed = computed(() => rows.value.filter(row => value(row) !== row.value));
const locked = computed(() => working.value ? 'Wait for the current request.' : agv.state.armed ? 'Press Disarm to change the limits.' : '');
const isDefault = computed(() => rows.value.every(row => row.value === row.default));

async function save(values) {
  if (working.value) return;
  working.value = true;
  message.value = '';
  try {
    await request('/api/dev-pose-bypass', { stop_limits: values });
    edited.value = {};
    await agv.refreshPorts();
    message.value = 'The IPC saved the limits.';
  } catch (error) { message.value = error.status ? error.message : 'No reply. Check the IPC link. Check the limits before you press Save again.'; }
  finally { working.value = false; }
}
const pairs = (list, read) => Object.fromEntries(list.map(row => [row.id, read(row)]));
</script>

<template>
  <Message v-if="!rows.length" severity="info">
    <template v-if="!agv.state.executor_reachable || agv.serviceError || agv.state.dev_mode !== false">
      No limits from the IPC. Check the IPC link.
    </template>
    <template v-else>The IPC shows these limits in Dev mode only. Check Dev mode on the IPC screen.</template>
  </Message>
  <Card v-else class="panel agv-surface my-4" data-ui="agv.limits.panel">
    <template #content>
      <p>The AGV waits for an obstacle during a trip. Stay clear. The AGV can continue when the path is clear.
        If the wait reaches the limit, the IPC sends Stop.</p>
      <p v-if="locked" role="status">{{ locked }}</p>
      <div v-for="[group, list] in groups" :key="group" class="my-3">
        <h3>{{ group }}</h3>
        <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <label v-for="row in list" :key="row.id" :for="'limit-' + row.id">{{ row.label }} ({{ `${row.low}–${row.high} ${row.unit}`.trim() }})
            <InputNumber data-ui="agv.limits.value" :data-ui-key="row.id" :input-id="'limit-' + row.id" :model-value="value(row)"
              :min="row.low" :max="row.high" :step="Math.min(1, row.low)" :max-fraction-digits="row.low < 1 ? 2 : 0" :suffix="row.unit && ' ' + row.unit"
              show-buttons button-layout="horizontal" fluid
              :disabled="!!locked" @update:model-value="edited = { ...edited, [row.id]: $event ?? row.value }" />
            <small>Default {{ row.default }} {{ row.unit }}</small>
          </label>
        </div>
      </div>
      <p>The UR10e force limit applies during motion. Before you increase an arm limit, check Tool Force on the pendant.
        Open Installation → Safety → Robot Limits.
        A larger travel pose limit lets the arm extend farther during a trip.</p>
      <p>You cannot change the 3 s AGV report limit or the check for arm motion after Stop.</p>
      <p><strong>Use the defaults</strong> saves all the default limits immediately.</p>
      <div class="controls">
        <OperatorButton explain id="limits-save" data-ui="agv.limits.save" label="Save" :why="locked || (!changed.length ? 'Change a limit first.' : '')"
          @press="save(pairs(changed, value))" />
        <OperatorButton explain id="limits-default" data-ui="agv.limits.default" label="Use the defaults" :why="locked || (isDefault ? 'The defaults are in use.' : '')"
          @press="save(pairs(rows, row => row.default))" />
        <span role="status">{{ message }}</span>
      </div>
    </template>
  </Card>
</template>
