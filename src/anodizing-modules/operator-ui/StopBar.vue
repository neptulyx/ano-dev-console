<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import Button from 'openvue/button';
import Drawer from 'openvue/drawer';
import Message from 'openvue/message';
import Tag from 'openvue/tag';
import vTooltip from 'openvue/tooltip';
import { radioOverrides } from '../app/anodizing_web/web/agv-record.mjs';
import { commandNumber } from './commandNumber';
import Toast from 'openvue/toast';
import { useToast } from 'openvue/usetoast';
import AgvOwnership from './AgvOwnership.vue';
import AgvIndicators from './AgvIndicators.vue';
import OperatorButton from './OperatorButton.vue';
import StateIcon from './StateIcon.vue';
import { DEVICE_STOP, manualMoveText, pausedCallHint, recoveryText as recoveryHint, stopReason } from '../app/anodizing_web/agv_assets/indicators.mjs';

const props = defineProps({
  agv: { type: Object, required: true },
  route: String, agvPage: Boolean, showOwnership: Boolean, transport: String, linkLost: Boolean,
});

const narrowScreen = window.matchMedia('(max-width: 56.25rem)');
const narrow = ref(narrowScreen.matches);
const drawerOpen = ref(false);
const controls = ref(null);
const drawerToggle = ref(null);
let resizeObserver;

function measureControls() {
  if (!controls.value) return;
  const height = narrow.value ? Math.ceil(controls.value.getBoundingClientRect().height) : 0;
  document.documentElement.style.setProperty('--operator-controls-height', height + 'px');
}

function resizeControls(event) {
  narrow.value = event.matches;
  if (!narrow.value) drawerOpen.value = false;
  void nextTick(measureControls);
}

function focusControlsButton() {
  if (narrow.value && document.activeElement === document.body) drawerToggle.value?.$el.focus();
}

const overrideConfirmation = ref(null);
const overrideHeading = ref(null);
const battery = computed(() => props.agv.freshReport?.battery_percent);
const reviewId = computed(() => props.agv.state.low_battery_review_id);
const floor = computed(() => props.agv.state.executor_health?.manual_travel_min_battery);
const minutes = computed(() => (props.agv.state.executor_health?.low_battery_override_s ?? NaN) / 60);
const canShowOverride = computed(() => props.agvPage && props.agv.state.executor_link && Number.isFinite(minutes.value) &&
  reviewId.value && Number.isFinite(battery.value) && Number.isFinite(floor.value) && battery.value < floor.value);
const overrideReason = computed(() => {
  if (props.agv.operatorKeyReason) return props.agv.operatorKeyReason;
  if (props.agv.busy) return 'Wait for the current request.';
  if (props.agv.state.job_gateway && props.agv.state.owner !== 'agv-page') return 'Claim the AGV page before enabling the override.';
  return battery.value < 5 ? 'Travel requires at least 5% battery.' : '';
});

watch([() => props.route, () => props.agv.state.connection_id, () => props.agv.state.stop_generation,
  () => props.agv.state.stop_unconfirmed, () => props.agv.state.owner, () => props.agv.haltRevision, battery, reviewId, drawerOpen],
  () => { overrideConfirmation.value = null; });
watch(() => props.route, () => { drawerOpen.value = false; });

function reviewOverride() {
  overrideConfirmation.value = { batteryPercent: battery.value, reviewId: reviewId.value };
  nextTick(() => overrideHeading.value?.focus());
}
function confirmOverride() {
  const review = overrideConfirmation.value;
  overrideConfirmation.value = null;
  if (!review || review.batteryPercent !== battery.value || review.reviewId !== reviewId.value || overrideReason.value) return;
  void props.agv.post({ action: 'low_battery_override', enabled: true, confirmed: true,
    battery_percent: review.batteryPercent, low_battery_review_id: review.reviewId }, 'low-battery-override');
}
onMounted(() => {
  measureControls();
  narrowScreen.addEventListener('change', resizeControls);
  if ('ResizeObserver' in window) {
    resizeObserver = new ResizeObserver(measureControls);
    resizeObserver.observe(controls.value);
  }
});
onUnmounted(() => {
  narrowScreen.removeEventListener('change', resizeControls);
  resizeObserver?.disconnect();
  document.documentElement.style.removeProperty('--operator-controls-height');
});

const controlContainer = computed(() => narrow.value
  ? { id: 'operator-control-drawer', class: 'operator-control-drawer', visible: drawerOpen.value, header: 'AGV controls',
      position: 'right', modal: false, blockScroll: false,
      pt: { root: { role: 'dialog', 'aria-label': 'AGV controls' } } }
  : {});

const toast = useToast();
const stopWhy = computed(() => props.agv.commandReason('stop'));
const pauseWhy = computed(() => props.agv.commandReason('pause'));
const stopHelp = computed(() => props.agv.state.executor_link
  ? 'Esc requests Stop for the AGV and the robot. Use the physical e-stops in an emergency.' : [
  'The AGV’s physical e-stop is the emergency stop.',
  'Esc sends AGV Stop.',
  stopWhy.value,
].filter(Boolean).join(' '));
const pauseHelp = computed(() => pauseWhy.value || 'Pause applies in station-call mode.');
const tooltip = text => ({ value: text, class: 'control-help-tooltip' });
const linkLabel = computed(() => props.linkLost && !props.agv.managedLink ? 'Link lost' : props.agv.connectionLabel);
const linkSeverity = computed(() => {
  if (props.linkLost || props.agv.connectionState === 'Link lost') return 'danger';
  if (props.agv.stale && !props.agv.displayReport) return 'warn';
  return props.agv.state.connected ? 'success' : 'secondary';
});
const linkDetail = computed(() => [props.linkLost && !props.agv.managedLink
  ? props.agv.connectionDetail.replace(/^[^·]+/, 'Link lost ').trim() : props.agv.connectionDetail,
  props.transport].filter(Boolean).join(' · '));
// A line incident carries the timestamp and the diagnosis for the same link loss.
const alarms = computed(() => props.agv.alarms.filter(({ text }) =>
  !props.linkLost || !/^(?:AGV link lost\b|Link stale\.)/i.test(text)));
const sharedLinkReason = reason => props.linkLost && reason === props.agv.executorDownReason ? 'agv-link-loss' : undefined;
const reconnectingStop = computed(() => props.agv.unmanagedLink && props.agv.state.executor_link && props.agv.state.stop_unconfirmed &&
  (!props.agv.state.connected || props.agv.state.executor_reachable === false));
const stopUnconfirmed = computed(() => props.agv.stopStarting || props.agv.state.stop_unconfirmed ||
  props.agv.state.executor_stop?.confirmed === false);
const devBypass = computed(() => {
  const { state, serviceError, sampleElapsed } = props.agv;
  const age = state.dev_pose_bypass_age_s;
  // The line alert updates less often than the IPC sample.
  if (serviceError || !state.executor_link || !state.executor_reachable ||
      !Number.isFinite(age) || age < 0 || age + sampleElapsed >= 3) return;
  return state.dev_pose_bypass?.enabled;
});
const stopTrigger = computed(() => props.agv.stopStarting ? '' : stopReason(props.agv.state.executor_stop?.trigger));
const stoppedAndClear = computed(() => {
  const { state, recoveryReport: freshReport } = props.agv;
  return state.armed === false && !stopUnconfirmed.value && !state.halt_pending && !state.recovery_required &&
    !state.position_lost && freshReport?.command_stop !== true &&
    !state.operator_check && !state.executor_job && !state.manual_visit && !state.recipe_active &&
    !state.quality_alarm && !Object.keys(state.evidence_faults || {}).length && freshReport?.stopped === true &&
    freshReport.actual_speed_m_h === 0 && freshReport.fault_code === 0 && freshReport.obstacle_stop === false;
});
const stopped = computed(() => stoppedAndClear.value && props.agv.state.executor_stop?.confirmed === true);
const positionLostReason = computed(() => {
  const trigger = props.agv.state.executor_stop?.trigger;
  return trigger?.code === 'position_lost' ? stopReason(trigger) : 'Position lost';
});
const recoveryText = computed(() => {
  const { state, recoveryReport, managedLink, lowBatteryRemaining } = props.agv;
  if (state.position_lost) return recoveryReport?.command_stop === true ? DEVICE_STOP : '';
  return recoveryHint(recoveryReport, managedLink && stoppedAndClear.value && !stopped.value &&
    !state.arming && !state.manual_move?.active, lowBatteryRemaining ? 5 : state.battery_floor);
});
const paused = computed(() => stoppedAndClear.value && props.agv.managedLink && props.agv.freshReport.paused === true);
const manualMove = computed(() => props.agv.freshReport ? manualMoveText(props.agv.state.manual_move) : '');
const readStopOnly = computed(() => reconnectingStop.value &&
  (props.agv.state.executor_reachable === false || !props.agv.state.executor_session));
const connectReason = computed(() => props.agv.operatorKeyReason ||
  (readStopOnly.value ? (props.agv.busy ? 'Wait for the current request.' : '') : props.agv.connectReason));
const connectReasonId = computed(() => props.agvPage && props.agv.operatorReadOnly
  ? 'link-lock' : sharedLinkReason(connectReason.value));
const disconnectReason = computed(() => {
  const { agv } = props;
  return agv.operatorKeyReason || agv.blockText('programme_motion_block') ||
    (agv.state.recipe_active ? 'Stop the active recipe before disconnecting.' :
      agv.state.halt_pending || agv.state.stop_unconfirmed ? 'Verify the pending halt before disconnecting.' :
        agv.busy ? 'Wait for the current request.' : '');
});
function connect() {
  const { agv } = props;
  if (connectReason.value) return;
  if (readStopOnly.value) {
    void agv.post({ action: 'reconnect_stop' }, 'connect');
    return;
  }
  const { mode, port } = agv.form;
  const stations = mode === 'simulator' ? commandNumber(agv.form.stations, 0, 255) : undefined;
  if (mode === 'simulator' && !Number.isFinite(stations)) return;
  void agv.post({ action: 'connect', mode, port, stations, ...radioOverrides(agv.form) }, 'connect');
}

const priorLinkResult = computed(() => props.agv.feedback(props.agv.state.connected ? 'connect' : 'disconnect'));
const feedback = computed(() => props.agv.currentFeedback);
const final = computed(() => ['done', 'failed'].includes(feedback.value?.tone));
const feedbackSeverity = { done: 'success', failed: 'error', waiting: 'warn' };

watch([() => feedback.value?.text, () => feedback.value?.tone], ([text, tone]) => {
  toast.removeGroup('command-result');
  if (final.value) toast.add({ group: 'command-result', summary: text, tone, closable: false });
});
</script>

<template>
  <section ref="controls" data-ui="safety.panel" class="stop-bar sticky flex min-w-0 flex-col self-start" aria-label="AGV controls">
    <div class="stop-strip">
      <div class="stop-help" v-tooltip.bottom.focus="tooltip(stopHelp)" :tabindex="stopWhy ? 0 : undefined"
        :aria-describedby="stopWhy ? 'agv-stop-help' : undefined">
        <OperatorButton data-ui="agv.stop" id="stop" :label="agv.state.executor_link ? 'AGV and robot Stop (software)' : 'AGV Stop (software)'" urgent stop shortcut
          :why="stopWhy" why-id="agv-stop-help" :outcome="agv.feedback('stop')" @press="agv.send('stop')"
          :tooltip="tooltip(stopHelp)" />
        <span id="agv-stop-help" class="toolbar-description">{{ stopHelp }}</span>
      </div>
      <Tag v-if="narrow" id="agv-link" role="img" v-tooltip.bottom="linkDetail" :aria-label="linkDetail" :value="linkLabel"
          :severity="linkSeverity" />
      <Button v-if="narrow" ref="drawerToggle" data-ui="safety.controls.open" label="Controls" icon="pi pi-sliders-h" severity="secondary"
        aria-haspopup="dialog" :aria-expanded="drawerOpen" :aria-controls="drawerOpen ? 'operator-control-drawer' : undefined"
        @click="drawerOpen = !drawerOpen" />
    </div>
    <Tag id="dev-pose-bypass" role="status" class="whitespace-normal"
      :severity="devBypass === false ? 'secondary' : 'warn'">
      <template v-if="devBypass === true">Dev bypass ON. The IPC skips travel pose checks. Homing also skips the UR10e program check.</template>
      <template v-else>{{ devBypass === false ? 'Dev bypass OFF' : 'Dev bypass unknown' }}</template>
    </Tag>
    <div class="controls-scroll grid min-h-0 gap-[.45rem] overflow-y-auto px-1 py-[.2rem]">
      <component :is="narrow ? Drawer : 'div'" v-bind="controlContainer" @update:visible="drawerOpen = $event" @after-hide="focusControlsButton">
        <div class="controls-stack grid min-w-0 gap-[.45rem] px-3">
          <div class="stop-help pause-help" v-tooltip.bottom.focus="tooltip(pauseHelp)" :tabindex="pauseWhy ? 0 : undefined"
            :aria-describedby="pauseWhy ? 'agv-pause-why' : undefined">
            <OperatorButton data-ui="agv.pause" id="pause" label="Pause AGV" outlined fluid
              :why="pauseWhy" why-id="agv-pause-why" :outcome="agv.feedback('pause')" @press="agv.send('pause')"
              :tooltip="tooltip(pauseHelp)" />
          </div>
          <Tag v-if="!narrow" id="agv-link" role="img" v-tooltip.bottom="linkDetail" :aria-label="linkDetail" :value="linkLabel"
            :severity="linkSeverity" />
          <AgvIndicators v-if="agvPage && agv.state.executor_link" :agv="agv" />
          <template v-if="agv.unmanagedLink">
          <OperatorButton v-if="!agv.state.connected || reconnectingStop" data-ui="agv.link.connect" id="connect" label="Connect" primary fluid
            :urgent="reconnectingStop" :why="connectReason" :why-id="connectReasonId"
            :outcome="agv.feedback('connect')" @press="connect" />
          <OperatorButton v-else data-ui="agv.link.disconnect" id="disconnect" label="Disconnect" outlined fluid
            :why="disconnectReason" :why-id="agvPage && agv.operatorReadOnly ? 'link-lock' : undefined"
            :outcome="agv.feedback('disconnect')" @press="agv.post({ action: 'disconnect' }, 'disconnect')" />
          <Message v-if="priorLinkResult?.tone === 'done' && priorLinkResult.text" variant="simple" severity="success" role="status"
            :id="agv.state.connected ? 'agv-connect-outcome' : 'agv-disconnect-outcome'">{{ priorLinkResult.text }}</Message>
          </template>
        </div>
        <div v-if="agvPage && (canShowOverride || agv.lowBatteryRemaining)" class="grid min-w-0 gap-[.45rem] px-3 pt-2">
          <template v-if="agv.lowBatteryRemaining">
            <Tag data-ui="agv.lowbattery.tag" class="whitespace-normal" severity="warn"
              :value="`Low-battery override · ${Math.ceil(agv.lowBatteryRemaining / 60)} min left`" />
            <OperatorButton explain outlined fluid id="cancel-low-battery" data-ui="agv.lowbattery.cancel"
              label="Cancel low-battery override" :why="agv.operatorKeyReason || (agv.busy ? 'Wait for the current request.' : '')"
              @press="agv.post({ action: 'low_battery_override', enabled: false }, 'low-battery-override')" />
          </template>
          <section v-else-if="overrideConfirmation !== null" data-ui="agv.lowbattery.confirmation"
            aria-labelledby="low-battery-heading">
            <h3 ref="overrideHeading" id="low-battery-heading" tabindex="-1">Confirm low-battery override</h3>
            <p>Battery {{ overrideConfirmation.batteryPercent }}%. Travel floor {{ floor }}%. Allow operator travel for {{ minutes }} min, with a 5% minimum.</p>
            <OperatorButton explain fluid id="confirm-low-battery" data-ui="agv.lowbattery.confirm"
              label="Enable override" :why="overrideReason" @press="confirmOverride" />
            <OperatorButton explain fluid id="dismiss-low-battery" data-ui="agv.lowbattery.dismiss" label="Cancel" @press="overrideConfirmation = null" />
          </section>
          <OperatorButton v-else explain outlined fluid id="enable-low-battery" data-ui="agv.lowbattery.enable"
            label="Low-battery override" :why="overrideReason" @press="reviewOverride" />
        </div>
        <AgvOwnership v-if="narrow" :key="route" class="mt-2" :agv="agv" :full="showOwnership"
          :agv-page="agvPage" :arm-reason-id="sharedLinkReason(agv.armReason)" />
      </component>
      <slot name="notice" />
      <div id="agv-alarms" aria-live="assertive" aria-atomic="true">
        <p v-if="agvPage && stopTrigger" class="font-bold" :title="agv.state.executor_stop.trigger.utc">
          Stop · {{ stopTrigger }}
        </p>
        <Message v-if="stopUnconfirmed" severity="error">
          {{ reconnectingStop ? 'Reconnect to confirm the Stop' : 'Stop unconfirmed. Verify a safe halt.' }}
          {{ agv.state.executor_link ? 'Use the physical e-stops if necessary.' : 'Use the AGV e-stop if needed.' }}
          <template v-if="agvPage && agv.state.staff_stop_available"> Confirm the observed Stop in Operator check.</template>
        </Message>
        <Message v-if="!stopUnconfirmed && agv.state.executor_stop?.stop_proof === 'staffed' &&
          agv.state.executor_stop.confirmed === true" severity="info">Staff confirmed the last Stop.</Message>
        <Message v-if="agv.state.executor_stop?.trigger?.code === 'agv_did_not_start'" severity="warn">
          Check the AGV and its controls. Review the Stop before trying again.
        </Message>
        <Message v-if="!stopUnconfirmed && agv.state.executor_stop?.stop_proof === 'feedback' &&
          agv.state.executor_stop.confirmed === true" severity="info">
          Feedback confirmed Stop.
        </Message>
        <Message v-if="recoveryText" severity="error">{{ recoveryText }}</Message>
        <p v-if="manualMove">{{ manualMove }}</p>
        <Message v-if="stopped" severity="error">Stop cleared. Arm to continue.</Message>
        <Message v-if="stopped && paused" severity="warn">{{ pausedCallHint(agv.freshReport) }}</Message>
        <Message v-else-if="paused" severity="warn">
          Pause active. Verify that the AGV has stopped.
        </Message>
        <Message v-if="agv.state.stop_primary_error" severity="warn">{{ agv.state.stop_primary_error }}</Message>
        <Message v-for="{ text, tone } in alarms" :key="text" :severity="tone === 'failed' ? 'error' : 'warn'"
          :pt="{ root: { class: 'alarm', 'data-state': tone, role: null, 'aria-live': null, 'aria-atomic': null }, transition: { css: false } }">
          <StateIcon :tone="tone" />{{ text }}
        </Message>
        <Message v-if="agv.state.position_lost" id="agv-position-lost" severity="error">
          <strong>{{ positionLostReason }}.</strong> Follow the homing steps on the IPC status screen.
        </Message>
      </div>
      <AgvOwnership v-if="!narrow" :key="route" :agv="agv" :full="showOwnership"
        :agv-page="agvPage" :arm-reason-id="sharedLinkReason(agv.armReason)" />
    </div>
    <span id="agv-pause-why" class="toolbar-description">{{ pauseHelp }}</span>
    <div v-if="agv.operatorReadOnly || agv.state.executor_stop_history?.confirmed" class="flex flex-wrap items-center gap-x-[.65rem]">
      <small v-if="agv.operatorReadOnly" data-ui="operator.readonly" class="pause-notice">
        Read-only · <a data-ui="operator.enroll" href="/operator-key" aria-describedby="agv-pause-why">Enroll this browser</a>
      </small>
      <small v-if="agv.state.executor_stop_history?.confirmed" class="stop-history">
        Previous Stop confirmed · generation {{ agv.state.executor_stop_history.generation }}
      </small>
    </div>
    <Message v-show="feedback?.text" variant="simple" :severity="feedbackSeverity[feedback?.tone] ?? 'info'"
      :pt="{ root: { id: 'agv-outcome', role: 'status', 'aria-live': 'polite', 'data-state': feedback?.tone } }">
      <span id="command-result"><template v-if="!final"><StateIcon :tone="feedback?.tone" />{{ feedback?.text }}</template></span>
    </Message>
    <!-- OpenVue Toast uses a body portal. Show its result inside the persistent status region. -->
    <Toast group="command-result" :auto-z-index="false" :pt="{ root: { hidden: true }, transition: { css: false } }">
      <template #container="{ message }">
        <Teleport to="#command-result">
          <span class="command-toast-inline"><StateIcon :tone="message.tone" />{{ message.summary }}</span>
        </Teleport>
      </template>
    </Toast>
  </section>
</template>
