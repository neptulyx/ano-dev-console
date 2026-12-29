<script setup>
import { computed } from 'vue';
import { controllerName, indicatorModels, obstacleReported, paintMeter, paintStations, stationStrip }
  from '../app/anodizing_web/agv_assets/indicators.mjs';
import '../app/anodizing_web/agv_assets/indicators.css';

const { agv } = defineProps({ agv: { type: Object, required: true } });
const meters = computed(() => indicatorModels({
  ...agv.state, activity: agv.stationStarting || agv.state.executor_job || agv.state.recipe_active ||
    agv.state.status?.stopped === false || Math.abs(agv.state.status?.actual_speed_m_h) > 0,
}, agv.displayReport, agv.age, agv.sampleElapsed));
const strip = computed(() => stationStrip(agv.freshReport, agv.state.station_profile?.turn_segments));
const obstacle = computed(() => obstacleReported(agv.freshReport));
const rows = { link: 'Link', owner: 'Control', data: 'Last report', lease: 'Lease', battery: 'Battery', arm: 'Arm time',
  trip: 'Trip time', progress: 'Progress' };
const vMeter = { mounted: paint, updated: paint };
const vStations = { mounted: paintStrip, updated: paintStrip };
function paint(element, { value }) { paintMeter(element, value); }
function paintStrip(element, { value }) { paintStations(element, value); }
</script>

<template>
  <div class="agv-diagnostics grid min-w-0 gap-1 text-sm" aria-label="AGV diagnostics">
    <p v-if="obstacle" class="agv-obstacle text-lg">⚠ Obstacle</p>
    <p v-if="strip?.slowing" class="text-amber-700 dark:text-amber-300">Slowing</p>
    <div v-for="(label, name) in rows" :key="name" class="agv-diagnostic" :class="{ 'agv-diagnostic-detail': name === 'trip' || name === 'progress' }">
      <span>{{ label }}</span>
      <span v-if="name === 'link'">{{ agv.connectionLabel?.replace('AGV link: ', '') }}</span>
      <span v-else-if="name === 'owner'">{{ controllerName(agv.state.owner) }}</span>
      <span v-else v-meter="meters[name]" class="agv-meter"></span>
    </div>
    <div v-stations="strip" class="agv-stations" role="group" aria-label="Station progress"></div>
  </div>
</template>

<style>
.agv-diagnostics { grid-template-columns: minmax(0, 1fr); margin-bottom: .5rem; }
.agv-diagnostics > :is(.agv-stations, .agv-diagnostic-detail) { grid-column: 1 / -1; }
.agv-diagnostic {
  display: grid;
  grid-template-columns: 6.5rem minmax(0, 1fr);
  align-items: center;
  min-block-size: 1.5em;
}
.agv-diagnostic .agv-meter {
  display: grid;
  grid-template-columns: var(--meter-width, 3em) minmax(0, 1fr);
  line-height: 1.25;
}
.agv-diagnostic .agv-meter > :last-child { white-space: normal; }
.agv-diagnostic-detail { grid-template-columns: 6.5rem minmax(0, 1fr); min-block-size: 1.5em; block-size: auto }
.agv-diagnostic-detail .agv-meter > :last-child { white-space: normal }
.agv-diagnostics .agv-stations {
  grid-template-columns: repeat(var(--station-count, 1), minmax(0, 1fr));
  min-height: 1.5em;
  font-size: .7rem;
  letter-spacing: -.03em;
  white-space: nowrap;
}
</style>
