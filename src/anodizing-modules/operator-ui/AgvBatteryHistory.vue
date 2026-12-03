<script setup>
import { computed, onMounted, onUnmounted, ref, watchEffect } from 'vue';
import { request } from './api';
import { HISTORY_REFRESH_MS, paintBatteryHistory, useToday } from '../app/anodizing_web/agv_assets/battery-history.mjs';
import '../app/anodizing_web/agv_assets/battery-history.css';

const { level, bms, floor = 20 } = defineProps({ level: Number, bms: Object, floor: Number });
const charts = ref(null);
const points = ref([]);
const estimate = computed(() => useToday(points.value ?? [], level, undefined, floor));
const current = computed(() => {
  const amps = bms?.current_a;
  if (!Number.isFinite(amps)) return '';
  return (amps < 0 ? '−' : amps > 0 ? '+' : '') + Math.abs(amps).toFixed(1) + ' A';
});
const temperature = computed(() => {
  const low = bms?.min_temperature_c;
  const high = bms?.max_temperature_c;
  return Number.isFinite(low) && Number.isFinite(high) ? (low === high ? high : low + '–' + high) + ' °C' : '';
});
let timer;

async function refresh() {
  try {
    const value = await request('/api/agv-battery-history', null, 2500);
    points.value = Array.isArray(value?.points) ? value.points : null;
  } catch {
    points.value = null;
  }
  if (!charts.value) return;
  timer = setTimeout(refresh, HISTORY_REFRESH_MS);
}

watchEffect(() => {
  if (charts.value) paintBatteryHistory(charts.value, points.value, undefined, { floor });
});
onMounted(() => void refresh());
onUnmounted(() => clearTimeout(timer));
</script>

<template>
  <div class="grid min-w-0 gap-2">
    <p v-if="current && temperature && Number.isFinite(bms?.observed_at)">
      Bluetooth BMS sample · {{ new Date(bms.observed_at * 1000).toLocaleString() }} · Current {{ current }} ·
      Battery temperature {{ temperature }}<template v-if="Number.isInteger(bms.status_raw)"> · Raw status {{ bms.status_raw }}</template>
    </p>
    <div ref="charts" aria-label="Battery history charts"></div>
    <template v-if="estimate">
      <p>Today’s average drain while in use is {{ estimate.rate.toFixed(1) }} percentage points per hour.</p>
      <p v-if="estimate.hours !== null">The estimated time to the {{ floor }}% floor is {{ estimate.hours.toFixed(1) }} h at today’s rate.</p>
    </template>
    <p v-else-if="points?.length">Today’s runtime estimate needs more in-use readings.</p>
  </div>
</template>
