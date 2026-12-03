<script setup>
import { computed } from 'vue';
import { indicatorModels, obstacleReported, paintMeter, paintStations, stationStrip }
  from '../app/anodizing_web/agv_assets/indicators.mjs';
import '../app/anodizing_web/agv_assets/indicators.css';

const { agv } = defineProps({ agv: { type: Object, required: true } });
const meters = computed(() => indicatorModels({
  ...agv.state, activity: agv.stationStarting || agv.state.executor_job || agv.state.recipe_active ||
    agv.state.status?.stopped === false || Math.abs(agv.state.status?.actual_speed_m_h) > 0,
}, agv.displayReport, agv.age, agv.sampleElapsed));
const strip = computed(() => stationStrip(agv.freshReport, agv.state.station_profile?.turn_segments));
const obstacle = computed(() => obstacleReported(agv.freshReport));
const labels = {
  data: 'Data age', heartbeat: 'Heartbeat', lease: 'Lease', arm: 'Arm time left',
  trip: 'Trip', progress: 'Watchdog', battery: 'Battery',
};
const vMeter = { mounted: paint, updated: paint };
const vStations = { mounted: paintStrip, updated: paintStrip };
function paint(element, { value }) { paintMeter(element, value); }
function paintStrip(element, { value }) { paintStations(element, value); }
</script>

<template>
  <div class="agv-diagnostics grid min-w-0 gap-1 text-sm" aria-label="AGV diagnostics">
    <p :class="{ invisible: !obstacle }" class="agv-obstacle text-xl">⚠ Obstacle</p>
    <div v-for="(label, name) in labels" :key="name" class="agv-diagnostic" :class="{ 'agv-diagnostic-detail': name === 'trip' || name === 'progress' }">
      <span>{{ label }}</span>
      <span v-meter="meters[name]" class="agv-meter"></span>
    </div>
    <div v-stations="strip" class="agv-stations" role="group" aria-label="Station progress"></div>
    <p :class="{ invisible: !strip?.slowing }" class="text-amber-700 dark:text-amber-300">Slowing</p>
  </div>
</template>

<style>
.agv-diagnostic {
  display: grid;
  grid-template-columns: 6.75rem minmax(0, 1fr);
  align-items: center;
  block-size: 1.5em;
}
.agv-diagnostic .agv-meter {
  display: grid;
  grid-template-columns: var(--meter-width, 3em) minmax(0, 1fr);
  line-height: 1.25;
}
.agv-diagnostic .agv-meter > :last-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap }
.agv-diagnostic-detail { grid-template-columns: 5rem minmax(0, 1fr); block-size: 2.5em }
.agv-diagnostic-detail .agv-meter > :last-child { white-space: normal }
.agv-diagnostics .agv-stations {
  grid-template-columns: repeat(var(--station-count, 1), minmax(0, 1fr));
  min-height: 1.5em;
  font-size: .8rem;
}
@media (width > 56.25rem) {
  .controls-scroll:has(.agv-diagnostics) { scrollbar-gutter: stable }
}
</style>
