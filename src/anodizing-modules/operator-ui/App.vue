<script setup>
import { h, provide, Teleport, watch, computed, onMounted, onUnmounted, ref } from 'vue';
import Stage from './Stage.vue';
import StationWorkspace from '@station/StationWorkspace.vue';
import { disarm } from '@station/operatorArm';
import { loadStationSettings, stationUnavailable } from './stationTransport';
import { editorModel, editorFetch } from './editorTransport';
import Message from 'openvue/message';
import AppLayout from './layout/AppLayout.vue';
import StopBar from './StopBar.vue';
import PickLoop from './PickLoop.vue';
import AgvPage from './AgvPage.vue';
import StopLimits from './StopLimits.vue';
import Tab from 'openvue/tab';
import TabList from 'openvue/tablist';
import Tabs from 'openvue/tabs';
import { operatorKeyRequired, request } from './api';
import { useAgv } from './useAgv';

const service = ref(null);
const requiresSavedKey = operatorKeyRequired();
const readOnly = computed(() => (service.value?.required ?? requiresSavedKey) && !service.value?.authorized);
const headings = { '/calibration': 'Calibration', '/teaching': 'Teaching', '/pick-place': 'Pick/place', '/config': 'Config' };
const configTab = ref('boxes');
const loopDraft = ref({});
const page = ref('/agv');
const route = computed(() => '#' + page.value);
const isAgv = computed(() => page.value === '/agv');
// The travel pose is a setting. Pick/place shows only the job.
const stationPage = computed(() => {
  if (page.value === '/config') return { boxes: '/config', pose: '/pick-place' }[configTab.value] ?? null;
  return isAgv.value ? null : page.value === '/pick-place' ? '/job' : page.value;
});
const enrolled = computed(() => service.value?.required === true && service.value.authorized === true);
const stationReady = ref(false);
watch(enrolled, (active, _, onCleanup) => {
  if (!active) return;
  let current = true, restore, retry;
  onCleanup(() => {
    current = false;
    clearTimeout(retry);
    stationReady.value = false;
    restore?.();
  });
  async function load() {
    try {
      const install = await loadStationSettings();
      if (!current) return;
      restore = install();
      stationReady.value = true;
    } catch {
      if (!current) return;
      disarm();
      retry = setTimeout(load, 3000);
    }
  }
  void load();
});
const agv = useAgv(isAgv, computed(() => page.value === '/pick-place'), readOnly);
watch(() => agv.haltRevision, disarm, { flush: 'sync' });
// A Stop from another tab, the IPC or a client also ends the approval of this tab.
watch(() => [agv.state.executor_stop?.stop_id, agv.state.executor_stop_history?.generation].join(), disarm, { flush: 'sync' });

// Keep the workspace mounted for job and transfer Stop when the AGV tab is open.
const stationStops = ref(null);
const sidePanel = ref(null);
const detailsPanel = ref(null);
provide('sidePanel', sidePanel);
provide('detailsPanel', detailsPanel);
provide('armPayload', computed(() => {
  const { executor_reachable, ipc_status_age_s: age, arm_payload } = agv.state;
  return executor_reachable && !agv.serviceError && Number.isFinite(age) && age >= 0 && age + agv.sampleElapsed < 3 ? arm_payload ?? null : null;
}));
provide('robotPose', computed(() => agv.state.arm_joints ?? null));
provide('boxDevMode', computed(() => agv.state.dev_mode === true && !agv.stale));
provide('sceneTransport', { fetch: editorFetch, model: editorModel, disablePose: true });

const stationLayout = {
  inheritAttrs: false,
  setup(_, { slots }) {
    return () => [
      stationStops.value && h(Teleport, { to: stationStops.value }, slots.urgent()),
      h('div', { class: 'station-page' }, slots.default()),
    ];
  },
};
const linkClock = ref(Date.now());
const lineLink = computed(() => agv.lineLink);
const linkLost = computed(() => lineLink.value?.state === 'lost');
const linkSince = computed(() => Date.parse(lineLink.value?.since));
const linkAge = computed(() => Math.max(0, linkClock.value - linkSince.value));
const linkRecovered = computed(() => lineLink.value?.state === 'ok' && linkAge.value < 30000);
const linkTime = computed(() => new Date(linkSince.value).toLocaleTimeString([], {
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
}));
const linkElapsed = computed(() => linkAge.value < 60000
  ? `${Math.floor(linkAge.value / 1000)} s` : `${Math.floor(linkAge.value / 60000)} min`);
let timer, checkingAuth = false;

async function refresh() {
  linkClock.value = Date.now();
  if (checkingAuth) return;
  checkingAuth = true;
  try {
    const auth = await request('/api/operator-auth', null, 3000);
    if (!enrolled.value || (auth.required === true && typeof auth.authorized === 'boolean')) service.value = auth;
  } catch {
    // A failed poll does not revoke enrollment.
  } finally {
    checkingAuth = false;
  }
}

// Keep bookmarks for the modules from the integrated Dev console.
function navigate() {
  const url = new URL(location.href);
  const tab = url.hash.slice(1) || url.searchParams.get('tab');
  const bookmark = /^\/(?:tests\/)?(calibration|teaching|pick-place|config)$/.exec(tab)?.[1];
  page.value = bookmark ? '/' + bookmark : '/agv';
  if (url.searchParams.has('tab')) url.searchParams.delete('tab');
  if (bookmark) url.hash = route.value;
  if (url.href !== location.href) history.replaceState(history.state, '', url);
  document.title = headings[page.value] || 'Dev console';
}

navigate();
watch(isAgv, active => {
  if (active) agv.enterAgv();
});
onMounted(() => {
  window.addEventListener('hashchange', navigate);
  void refresh();
  timer = setInterval(refresh, 1500);
});
onUnmounted(() => {
  clearInterval(timer);
  window.removeEventListener('hashchange', navigate);
});
</script>

<template>
  <AppLayout :route="route">
    <template #urgent>
      <StopBar :agv="agv" :agv-page="isAgv" :show-ownership="isAgv" :route="route" :link-lost="linkLost">
        <template #station><div ref="stationStops" class="station-stops" /></template>
        <template #panel><div ref="sidePanel" class="side-panel" /></template>
        <template #notice>
          <Message v-if="stationReady && stationUnavailable" severity="error">
            The IPC is not connected. Check that it is on. Then reload the console.
          </Message>
          <Message v-if="linkLost" severity="error"
            :pt="{ root: { id: 'agv-link-loss', class: 'line-link-alert my-0.5' }, transition: { css: false } }">
            <strong>AGV link lost<template v-if="Number.isFinite(linkSince)"> since {{ linkTime }}</template></strong><span v-if="Number.isFinite(linkSince)" aria-hidden="true">{{ ' (' + linkElapsed + ')' }}</span>.
            The AGV is designed to hold and disarm on link loss.
            {{ lineLink.hint || agv.executorDownReason.replace(/^AGV link lost\.\s*/i, '') }}
          </Message>
          <Message v-else-if="linkRecovered" severity="success"
            :pt="{ root: { class: 'line-link-alert my-0.5', role: 'status', 'aria-live': 'polite' }, transition: { css: false } }">
            AGV link restored at {{ linkTime }}.
            <template v-if="agv.managedLink">The IPC manages the AGV link.</template>
            <template v-else>Select Connect on the AGV page.</template>
          </Message>
        </template>
      </StopBar>
    </template>
    <h1 v-if="page === '/pick-place' || page === '/config'">{{ headings[page] }}</h1>
    <template v-if="page === '/config'">
      <Tabs v-model:value="configTab" :show-navigators="false" class="page-tabs">
        <TabList data-ui="config.tabs.list" :pt="{ tabList: { 'aria-label': 'Config panels' } }">
          <Tab data-ui="config.tabs.boxes" value="boxes">Boxes</Tab>
          <Tab data-ui="config.tabs.limits" value="limits">Limits</Tab>
          <Tab data-ui="config.tabs.pose" value="pose">Travel pose</Tab>
        </TabList>
      </Tabs>
      <StopLimits v-if="configTab === 'limits'" :agv="agv" />
    </template>
    <PickLoop :draft="loopDraft" v-if="enrolled && page === '/pick-place'" :ready="stationReady" :agv="agv" />
    <StationWorkspace v-if="stationReady" :layout="stationLayout" :page="stationPage"
      :heading="page === '/pick-place' || page === '/config' ? '' : headings[page]" />
    <Message v-else-if="!isAgv" severity="warn">
      <template v-if="service?.required && !enrolled">Select Sign in to use {{ headings[page] }}.</template>
      <template v-else>The IPC is not connected. Check that it is on.</template>
    </Message>
    <div ref="detailsPanel" class="details-panel" />
    <Stage :available="agv.state.stage_available === true" :page="page" :ready="stationReady" v-if="enrolled" v-show="page === '/calibration' || page === '/teaching'" />
    <AgvPage v-if="isAgv" :agv="agv" :link-lost="linkLost" />
  </AppLayout>
</template>
