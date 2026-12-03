<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue';
import Message from 'primevue/message';
import AppLayout from './layout/AppLayout.vue';
import StopBar from './StopBar.vue';
import AgvPage from './AgvPage.vue';
import { operatorKeyRequired, request } from './api';
import { useAgv } from './useAgv';

const service = ref(null);
const requiresSavedKey = operatorKeyRequired();
const readOnly = computed(() => (service.value?.required ?? requiresSavedKey) && !service.value?.authorized);
const agv = useAgv(ref(true), null, null, null, readOnly);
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
let timer;

async function refresh() {
  linkClock.value = Date.now();
  try {
    service.value = await request('/api/operator-auth', null, 3000);
  } catch {
    service.value = null;
  }
}

// Keep bookmarks for the three modules from the integrated Dev console.
function navigate() {
  const page = /^#\/(?:tests\/)?(calibration|teaching|pick-place)$/.exec(location.hash)?.[1];
  if (page) location.replace('/' + page);
}

onMounted(() => {
  navigate();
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
  <AppLayout route="#/agv">
    <template #urgent>
      <StopBar :agv="agv" agv-page show-ownership route="#/agv" :link-lost="linkLost">
        <template #notice>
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
    <AgvPage :agv="agv" :link-lost="linkLost" />
  </AppLayout>
</template>
