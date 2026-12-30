<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import Button from 'openvue/button';
import Drawer from 'openvue/drawer';
import Message from 'openvue/message';
import Tag from 'openvue/tag';
import vTooltip from 'openvue/tooltip';
import { radioOverrides } from '../app/anodizing_web/web/agv-record.mjs';
import { releaseTarget } from './agvFeedback';
import { commandNumber } from './commandNumber';
import Toast from 'openvue/toast';
import { useToast } from 'openvue/usetoast';
import AgvOwnership from './AgvOwnership.vue';
import AgvIndicators from './AgvIndicators.vue';
import OperatorButton from './OperatorButton.vue';
import Unblock from './Unblock.vue';
import StateIcon from './StateIcon.vue';
import { DEVICE_STOP, manualMoveText, pausedCallHint, recoveryText as recoveryHint, stopReason } from '../app/anodizing_web/agv_assets/indicators.mjs';

const props = defineProps({
  agv: { type: Object, required: true },
  route: String, agvPage: Boolean, showOwnership: Boolean, transport: String, linkLost: Boolean,
});

const narrowScreen = window.matchMedia('(max-width: 56.25rem)');
const narrow = ref(narrowScreen.matches);
const drawerOpen = ref(false);
const statusOpen = ref(false);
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
  if (props.agv.state.job_gateway && props.agv.state.owner !== 'agv-page') return 'Press Select AGV page first.';
  return battery.value < 5 ? 'Travel requires at least 5% battery.' : '';
});

watch([() => props.route, () => props.agv.state.connection_id, () => props.agv.state.stop_generation,
  () => props.agv.state.stop_unconfirmed, () => props.agv.state.owner, () => props.agv.haltRevision, battery, reviewId, drawerOpen],
  () => { overrideConfirmation.value = null; });
watch(() => props.route, () => { drawerOpen.value = false; });

function reviewOverride() {
  overrideConfirmation.value = { batteryPercent: battery.value, reviewId: reviewId.value };
  if (typeof props.agv.state.dev_mode === 'boolean' && !props.agv.stale) return confirmOverride();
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
  ? 'Esc requests Stop for the AGV and the arm. Use the physical e-stops in an emergency.' : [
  'The AGV’s physical e-stop is the emergency stop.',
  'Esc sends AGV Stop.',
  stopWhy.value,
].filter(Boolean).join(' '));
const pauseHelp = computed(() => props.agv.operatorKeyReason || (props.agv.state.executor_link
  ? 'For Pause, open AGV. Select Stations & move.'
  : pauseWhy.value || 'Pause applies in station-call mode.'));
const tooltip = text => ({ value: text, class: 'control-help-tooltip' });
const linkLabel = computed(() => props.linkLost && !props.agv.managedLink ? 'Link lost' : props.agv.connectionLabel);
const linkSeverity = computed(() => {
  if (props.linkLost || props.agv.connectionState === 'Link lost') return 'danger';
  if (linkLabel.value === 'AGV link: Lost') return 'danger';
  if (linkLabel.value === 'AGV link: Late' || linkLabel.value === 'AGV link: waiting for feedback') return 'warn';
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
const stopUnconfirmed = computed(() => props.agv.stopStarting || props.agv.unconfirmedStopId || props.agv.state.stop_unconfirmed ||
  props.agv.state.executor_stop?.confirmed === false);
// The Unblock button above the message can confirm this Stop.
const unblockStop = computed(() => props.agv.state.executor_link && !props.agv.operatorReadOnly && !props.agv.serviceError &&
  props.agv.state.executor_reachable && props.agv.state.dev_holds?.nonce && props.agv.state.dev_holds.items.some(row => row.id === 'staff_stop' && row.reset));
const devMode = computed(() => {
  const { state, serviceError, sampleElapsed } = props.agv;
  const age = state.ipc_status_age_s;
  // The line alert updates less often than the IPC sample.
  if (serviceError || !state.executor_link || !state.executor_reachable ||
      !Number.isFinite(age) || age < 0 || age + sampleElapsed >= 3) return;
  return state.dev_mode;
});
const stopTrigger = computed(() => props.agv.stopStarting ? '' : stopReason(props.agv.state.executor_stop?.trigger));
const pendantStop = computed(() => ['ur_protective_stop', 'ur_emergency_stop'].includes(props.agv.state.executor_stop?.trigger?.code));
const stoppedAndClear = computed(() => {
  const { state, recoveryReport: freshReport } = props.agv;
  return !state.display_pattern && state.armed === false && !stopUnconfirmed.value && !state.halt_pending && !state.recovery_required &&
    !state.position_lost && freshReport?.command_stop !== true &&
    !state.operator_check && !state.executor_job && !state.manual_visit && !state.recipe_active &&
    !state.quality_alarm && !Object.keys(state.evidence_faults || {}).length && freshReport?.stopped === true &&
    freshReport.actual_speed_m_h === 0 && freshReport.fault_code === 0 && freshReport.obstacle_stop === false;
});
const release = computed(() => props.agv.state.executor_link && !props.agv.operatorReadOnly && releaseTarget(props.agv));
const stopped = computed(() => stoppedAndClear.value && props.agv.state.executor_stop?.confirmed === true);
const positionLostReason = computed(() => {
  const trigger = props.agv.state.executor_stop?.trigger;
  return trigger?.code === 'position_lost' ? stopReason(trigger) : 'Position lost';
});
const recoveryText = computed(() => {
  const { state, recoveryReport, managedLink, lowBatteryRemaining } = props.agv;
  if (state.display_pattern || state.position_lost) return recoveryReport?.command_stop === true ? DEVICE_STOP : '';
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
      agv.state.halt_pending || agv.state.stop_unconfirmed ? 'Check Stop before you disconnect.' :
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
// The wide Control and Arm card already shows this result beside the switch.
const feedback = computed(() => !narrow.value && props.agv.currentFeedbackId === 'armed'
  ? null : props.agv.currentFeedback);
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
        <OperatorButton data-ui="agv.stop" id="stop" :label="agv.state.executor_link ? 'AGV and arm Stop (software)' : 'AGV Stop (software)'" urgent stop shortcut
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
    <Unblock v-if="agv.state.executor_link && !agv.operatorReadOnly" :agv="agv" />
    <p v-if="agv.state.transfer_progress && typeof devMode === 'boolean'" role="status" class="px-1 font-bold">{{ agv.state.transfer_progress }}</p>
    <slot name="station" />
    <div class="status-row px-1">
    <span id="dev-mode" role="status">Dev mode {{ typeof devMode !== "boolean" ? "unknown" : devMode ? "ON" : "OFF" }}{{ devMode && agv.state.beep_muted ? " · Beep muted" : "" }}</span>
      <Tag v-if="!narrow" id="agv-link" role="img" v-tooltip.bottom="linkDetail" :aria-label="linkDetail" :value="linkLabel"
        :severity="linkSeverity" />
      <Tag v-if="agv.armed && !showOwnership" severity="warn" value="AGV armed" />
      <Button data-ui="safety.status.toggle" class="status-toggle" label="Details" :icon="statusOpen ? 'pi pi-chevron-up' : 'pi pi-chevron-down'" icon-pos="right" text size="small"
        :aria-expanded="statusOpen" aria-controls="agv-status-details" @click="statusOpen = !statusOpen" />
    </div>
    <div v-show="statusOpen" id="agv-status-details" class="status-details px-1 text-sm text-muted-color">
      <AgvIndicators v-if="!narrow && agvPage && agv.state.executor_link" :agv="agv" />
      <p v-if="agv.state.executor_link" :title="agv.state.last_auto_confirm && `Last automatic confirmation · ${agv.state.last_auto_confirm.generation} · ${agv.state.last_auto_confirm.code?.startsWith('dev_') ? stopReason(agv.state.last_auto_confirm) : agv.state.last_auto_confirm.cause}`">Stop auto-confirm · {{ agv.serviceError || !agv.state.executor_reachable ||
        typeof agv.state.stop_auto_confirm !== 'boolean' ? 'Unknown' : agv.state.stop_auto_confirm ? 'ON' : 'OFF' }}</p>
      <p v-if="!stopUnconfirmed && agv.state.executor_stop?.stop_proof === 'staffed' &&
        agv.state.executor_stop.confirmed === true">{{ agv.state.executor_stop.operator === 'IPC automatic' ? 'The IPC confirmed the last Stop automatically.' : 'Staff confirmed the last Stop.' }}</p>
      <p v-if="!stopUnconfirmed && agv.state.executor_stop?.stop_proof === 'feedback' &&
        agv.state.executor_stop.confirmed === true">
        The device reports confirm Stop.
      </p>
      <p v-if="agv.state.executor_reachable && agv.state.dev_mode === true && agv.state.ipc_status_age_s + agv.sampleElapsed < 3">PLC · {{ agv.state.plc_reading }} · Dev mode ignores this signal.</p>
      <p v-if="agv.state.executor_stop_history?.confirmed">Previous Stop {{ agv.state.executor_stop_history.record_state === 'reviewed' ? 'reviewed, not confirmed' : 'confirmed' }} · generation {{ agv.state.executor_stop_history.generation }}</p>
      <p v-if="agv.state.executor_job">Current job {{ agv.state.executor_job.job_id }} · {{ agv.state.executor_job.state }}</p>
      <!-- The loop card on the Pick/place page shows the owner. -->
      <AgvOwnership v-if="!narrow && !showOwnership && !(route === '#/pick-place' && agv.state.loop_available)" :agv="agv" />
    </div>
    <div class="control-area grid min-h-0 gap-[.4rem] px-1">
      <component :is="narrow ? Drawer : 'div'" v-bind="controlContainer" @update:visible="drawerOpen = $event" @after-hide="focusControlsButton">
        <div class="controls-stack grid min-w-0 gap-[.45rem]" :class="{ 'px-3': narrow }">
          <div v-if="!agv.state.executor_link" class="stop-help pause-help" v-tooltip.bottom.focus="tooltip(pauseHelp)" :tabindex="pauseWhy ? 0 : undefined"
            :aria-describedby="pauseWhy ? 'agv-pause-why' : undefined">
            <OperatorButton data-ui="agv.pause" id="pause" label="Pause AGV" outlined fluid
              :why="pauseWhy" why-id="agv-pause-why" :outcome="agv.feedback('pause')" @press="agv.send('pause')"
              :tooltip="tooltip(pauseHelp)" />
          </div>
          <AgvIndicators v-if="narrow && agvPage && agv.state.executor_link" :agv="agv" />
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
      <p v-if="agv.state.executor_health?.operator_key_notice" id="operator-key-notice" role="status">
        {{ agv.state.executor_health.operator_key_notice }}
      </p>
      <div id="agv-alarms" aria-live="assertive" aria-atomic="true">
        <p v-if="(agvPage || stopUnconfirmed) && stopTrigger" class="font-bold" :title="agv.state.executor_stop.trigger.utc">
          Stop · {{ stopTrigger }}
        </p>
        <Message v-if="stopUnconfirmed" severity="error">
          <template v-if="pendantStop">Clear the fault on the UR10e pendant. </template>
          <template v-if="unblockStop">{{ pendantStop ? 'If the AGV and the arm stand still' : 'Stop unconfirmed. Look at the AGV and the arm. If they stand still' }}, press Unblock. If not, use the physical e-stops.</template>
          <template v-else>
            {{ reconnectingStop ? 'Press Connect to check Stop.' : 'Stop unconfirmed. Check that motion stopped.' }}
            {{ agv.state.executor_link ? 'Use the physical e-stops if necessary.' : 'Use the AGV e-stop if necessary.' }}
            <template v-if="agvPage && agv.state.staff_stop_available"> Confirm the observed Stop in Operator check.</template>
          </template>
        </Message>
        <Message v-if="agv.state.executor_stop?.trigger?.code === 'agv_did_not_start'" severity="warn">
          Check the AGV and its controls. Review the Stop before trying again.
        </Message>
        <Message v-if="recoveryText" severity="error">{{ recoveryText }}</Message>
        <p v-if="manualMove">{{ manualMove }}</p>
        <Message v-if="stopped && !release && !(paused && !agv.freshReport.station_arrival)" severity="info">Stop cleared. Arm to continue.</Message>
        <Message v-if="release" id="pause-path" severity="warn">Check the path to station {{ release }}. Press Release Pause.</Message>
        <Message v-else-if="stopped && paused" severity="warn">{{ pausedCallHint(agv.freshReport) }}</Message>
        <Message v-else-if="paused" severity="warn">
          Pause active. Verify that the AGV has stopped.
        </Message>
        <Message v-if="agv.state.stop_primary_error" severity="warn">{{ agv.state.stop_primary_error }}</Message>
        <Message v-for="{ text, tone } in alarms" :key="text" :severity="tone === 'failed' ? 'error' : 'warn'"
          :pt="{ root: { class: 'alarm', 'data-state': tone, role: null, 'aria-live': null, 'aria-atomic': null }, transition: { css: false } }">
          <StateIcon :tone="tone" />{{ text }}
        </Message>
        <Message v-if="agv.state.position_lost" id="agv-position-lost" severity="error">
          <strong>{{ positionLostReason }}.</strong> {{ agv.positionAdvice }}
        </Message>
      </div>
      <AgvOwnership v-if="!narrow && showOwnership" :key="route" :agv="agv" :full="showOwnership"
        :agv-page="agvPage" :arm-reason-id="sharedLinkReason(agv.armReason)" />
      <slot v-if="!narrow" name="panel" />
    </div>
    <span id="agv-pause-why" class="toolbar-description">{{ pauseHelp }}</span>
    <div v-if="agv.operatorReadOnly">
      <small data-ui="operator.readonly" class="pause-notice">
        Read-only · <a data-ui="operator.enroll" :href="'/operator-key' + (agvPage ? '' : route || '')" aria-describedby="agv-pause-why">Sign in</a>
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
