<script setup>
import { nameOf } from '@station/nameOf';
import { verticalLoaded } from '@station/boxView';
import { computed, nextTick, onUnmounted, ref, watch } from 'vue';
import Card from 'openvue/card';
import Dialog from 'openvue/dialog';
import InputText from 'openvue/inputtext';
import Message from 'openvue/message';
import ProgressSpinner from 'openvue/progressspinner';
import ToggleSwitch from 'openvue/toggleswitch';
import OperatorButton from './OperatorButton.vue';
import StateIcon from './StateIcon.vue';
import { CHOOSE_OWNER, PAUSED_ARM } from './useAgv.js';
import { ownerLabel, pauseAdvice, POSES, releaseTarget } from './agvFeedback';
import { armed as pageArmed, armReason as pageArmReason, disarm, disarms, setArm } from '@station/operatorArm';

const { agv, full, agvPage, armReasonId, loop } = defineProps({
  agv: { type: Object, required: true }, full: Boolean, agvPage: Boolean, armReasonId: String, loop: Object,
});
const ownerSummary = computed(() => {
  const owner = ownerLabel(agv.state.owner);
  if (loop && oneStep.value && !agv.armed) {
    return owner + ' · ' + (pageArmed.value ? 'Page approval on' : 'Page approval off');
  }
  const armed = (agv.state.armed !== false && !agv.freshReport) || (agv.serviceError && !agv.armed) || agv.state.executor_reachable === false ? 'Arm state unknown' :
    agv.armed ? agv.state.armed_for ? 'Armed for ' + ownerLabel(agv.state.armed_for) : 'Armed' :
    'Disarmed';
  if (agv.armed && agv.state.armed_for && agv.state.armed_for === agv.state.owner) return armed;
  return `${owner} · ${armed}`;
});
const checkReason = computed(() => {
  const check = agv.state.operator_check;
  return agvPage && !agv.state.stop_unconfirmed && check &&
    (check.technician || (!agv.state.programme_motion_block && check.run_id == null))
    ? 'Finish the Operator check on the left first.' : '';
});
const robotOwner = 'dev-console-robot';
// In Dev mode the Arm switch is the approval. There is no second dialog.
const oneStep = computed(() => agv.state.dev_mode === true && !agv.stale);
const idleRobot = computed(() => oneStep.value && agv.state.owner === robotOwner && !agv.state.armed && !agv.state.arming);
const restoreOwner = computed(() => agv.state.retained_owner_recovery === true);
function ownerBlock(restoring = false) {
  if (loop && (agv.state.armed || agv.state.arming || agv.state.raw_review_pending || agv.state.recipe_active ||
      !agv.state.module_arm_enrolled || agv.freshReport?.stopped !== true || agv.freshReport.actual_speed_m_h !== 0))
    return "Check access on AGV. Wait for the AGV to stop. Switch off Arm.";
  if (checkReason.value && !restoring) return checkReason.value;
  if (agv.operatorReadOnly) return 'Select Sign in to change control.';
  if (agv.state.programme_motion_block) return agv.blockText('programme_motion_block');
  if (agv.state.executor_job && ['accepted', 'running', 'waiting'].includes(agv.state.executor_job.state)) {
    return 'A job is active. Wait for it to finish or press Stop.';
  }
  if (agv.state.manual_visit && !restoring) return `The visit to station ${agv.state.manual_visit.station} has a result. Check it before you change control.`;
  if (agv.state.stop_unconfirmed) return 'Press Unblock before you change the job owner.';
  if (agv.state.owner && !idleRobot.value && !['agv-page', 'calibration'].includes(agv.state.owner)) {
    if (agv.state.owner === robotOwner) return 'To use the AGV page, press Release robot control.';
    return `${ownerLabel(agv.state.owner)} has control. Wait for it to release control.`;
  }
  return agv.busy ? 'Wait for the current request.' : '';
}
const ownerReason = computed(() => ownerBlock());
const agvOwnerReason = computed(() => ownerBlock(restoreOwner.value));
const armConfirmation = ref(null);
const armOperator = ref('');
const armStation = ref('');
const robotArm = computed(() => agv.state.owner === robotOwner);
const showRobotChoice = computed(() => (loop ? agv.state.loop_available && !oneStep.value : agv.state.robot_step_available) && !robotArm.value);
const station = computed(() => Number(armStation.value));
const stationMissing = computed(() => !loop && robotArm.value &&
  (!Number.isInteger(station.value) || station.value < 1 || station.value > 255));
const armHeading = ref(null);
const moduleArm = computed(() => agv.state.job_gateway && agv.state.owner && agv.state.owner !== 'agv-page');
const armReview = computed(() => ({
  executor_boot: agv.state.executor_boot, executor_session: agv.state.executor_session,
  stop_generation: agv.state.stop_generation, executor_owner: agv.state.owner,
  connection_id: agv.state.connection_id, lease_id: agv.state.module_lease_id,
}));
const takeback = ref(null);
const takebackOperator = ref('');
const externalOwner = computed(() => agv.state.executor_health?.take_back_control === true &&
  agv.state.owner && !['agv-page', 'calibration'].includes(agv.state.owner));
const takebackReason = computed(() => {
  const s = agv.state;
  if (agv.operatorReadOnly || s.module_arm_enrolled === false) return 'Select Sign in to take back control.';
  if (s.programme_motion_block || s.recipe_active || ['accepted', 'running', 'waiting'].includes(s.executor_job?.state)) {
    return 'Press Stop first. Then press Take back control.';
  }
  if (s.stop_unconfirmed || s.executor_stop?.confirmed === false) {
    return 'Check the Stop result first.';
  }
  if (s.executor_reachable === false || !s.module_lease_id || !agv.freshReport ||
      agv.freshReport.stopped !== true || agv.freshReport.actual_speed_m_h !== 0) {
    return 'Wait for a new report that shows the AGV has stopped. The module must have a valid lease.';
  }
  if (s.raw_review_pending) return 'Check the AGV settings on AGV first.';
  return agv.busy ? 'Wait for the current request.' : '';
});
function closeTakeback() {
  takeback.value = null;
  takebackOperator.value = '';
}
watch([() => JSON.stringify(armReview.value), () => agv.haltRevision], closeTakeback, { flush: 'sync' });
watch(takeback, value => { if (value && !agv.stale && typeof agv.state.dev_mode === 'boolean') { takebackOperator.value = "Dev console"; confirmTakeback(); } });
function confirmTakeback() {
  if (!takeback.value || takebackReason.value || !takebackOperator.value.trim()) return;
  const { lease_id, ...review } = takeback.value;
  const operator = takebackOperator.value.trim();
  closeTakeback();
  void agv.post({ ...review, action: 'take_back_control', module_lease_id: lease_id, confirmed: true, operator }, 'take-back-control');
}
const showAckReset = computed(() => agvPage && agv.state.dev_ack_reset === true &&
  agv.state.ack_attribution_lost === true);
const clearStopReason = computed(() => agv.busy || agv.operatorReadOnly || agv.state.module_arm_enrolled === false ||
  agv.armed || agv.state.arming || agv.state.stop_unconfirmed || agv.state.executor_job || agv.state.recipe_active ||
  !Number.isFinite(agv.age) ||
  agv.freshReport?.stopped !== true || agv.freshReport.actual_speed_m_h !== 0
  ? 'Clear Stop requires an idle, disarmed AGV and fresh feedback at zero speed.' : '');
const ackReview = ref(null);
const ackOperator = ref('');
const ackResetReason = computed(() => {
  const state = agv.state;
  if (agv.operatorReadOnly || state.module_arm_enrolled === false) return 'Select Sign in first.';
  if (state.stop_unconfirmed || state.executor_stop?.confirmed === false) return 'Check the Stop result first.';
  if (state.armed || state.arming || state.owner !== 'agv-page' || state.recipe_active ||
      state.recovery_required || state.operator_check_required || state.programme_motion_block ||
      ['accepted', 'running', 'waiting', 'queued'].includes(state.executor_job?.state)) {
    return 'Finish the job or Operator check. Switch off Arm. Press Select AGV page.';
  }
  if (state.raw_review_pending) return 'Check the AGV settings on AGV first.';
  if (!agv.freshReport ||
      agv.freshReport.stopped !== true || agv.freshReport.actual_speed_m_h !== 0) return 'Wait for an AGV report at zero speed.';
  return agv.busy ? 'Wait for the current request.' : '';
});
function closeAckReset() {
  ackReview.value = null;
  ackOperator.value = '';
}
watch([showAckReset, () => JSON.stringify(armReview.value), () => agv.haltRevision], closeAckReset, { flush: 'sync' });
watch(ackReview, value => { if (value && !agv.stale && agv.state.dev_mode === true) { ackOperator.value = "Dev console"; confirmAckReset(); } });
function confirmAckReset() {
  if (!showAckReset.value || !ackReview.value || ackResetReason.value || !ackOperator.value.trim()) return;
  const review = ackReview.value;
  const operator = ackOperator.value.trim();
  closeAckReset();
  void agv.post({ ...review, action: 'reset_ack', operator, confirmed: true }, 'reset-ack');
}
const armExpiry = computed(() => {
  const current = agv.state.module_attestation;
  if (!current || !agv.armed || agv.moduleAttestationExpired || agv.armConfirmationRemaining === 0) return null;
  const time = new Date(current.expires_at * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
  const seconds = Math.ceil(agv.armConfirmationRemaining);
  return { time, countdown: `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}` };
});
watch([() => JSON.stringify(armReview.value), () => agv.haltRevision, () => agv.idleWait ? '' : agv.armReason, () => agv.armed], () => {
  armConfirmation.value = null;
  armOperator.value = '';
  armStation.value = '';
}, { flush: 'sync' });

const operatorKey = 'ano-arm-operator';
watch(armConfirmation, value => {
  if (!value) return;
  armStation.value = String(agv.freshReport?.current_station || '');
  try { armOperator.value = localStorage.getItem(operatorKey) || ''; } catch {}
});
const loopBlock = computed(() => {
  const s = agv.state;
  if (!loop) return '';
  if (!s.loop_available || !s.module_arm_enrolled) return 'Check access to Pick/place on the IPC.';
  if (oneStep.value && !robotArm.value) return ownerReason.value;
  if (!robotArm.value || !s.module_lease_id) return 'Select robot control.';
  if (agv.stale || agv.stopStarting || s.halt_pending || s.armed || s.arming || s.executor_job || s.manual_visit || s.raw_review_pending || s.recipe_active ||
      s.operator_check || s.stop_unconfirmed || agv.freshReport?.stopped !== true || agv.freshReport.actual_speed_m_h !== 0)
    return 'Wait for the devices to stop. Check the AGV page.';
  return agv.armReason === PAUSED_ARM ? '' : agv.armReason || '';
});
// A paused AGV cannot move. The arm can still go to its travel pose.
const blockOf = params => loopBlock.value || (!params?.pose && agv.freshReport?.paused === true ? pauseAdvice(agv) : '');
const startWhy = computed(() => !loop ? '' : blockOf(loop.params) || loop.reason || oneStep.value && pageArmReason() || '');
const continueWhy = computed(() => !loop ? '' : blockOf(loop.resume) || oneStep.value && pageArmReason() || '');
const poseWhy = computed(() => !loop ? '' : loopBlock.value || loop.pose?.reason || oneStep.value && pageArmReason() || '');
// The Stop column already names the target and the action for this Pause.
const startWhyId = computed(() => oneStep.value && !pageArmed.value && startWhy.value === pageArmReason() ? 'loop-arm-help' :
  agv.state.executor_link && !agv.operatorReadOnly && releaseTarget(agv) &&
  startWhy.value === pauseAdvice(agv) ? 'pause-path' : undefined);
const poseWhyId = computed(() => poseWhy.value && poseWhy.value === startWhy.value ? startWhyId.value || 'agv-start-why' : undefined);  // Show a shared reason one time.
watch(() => JSON.stringify([loop, agv.idleWait ? '' : loopBlock.value]), () => { armConfirmation.value = null; armOperator.value = ''; }, { flush: 'sync' });
function reviewLoop(params) {
  if (!params || blockOf(params)) return;
  const plan = { job_id: crypto.randomUUID(), params };
  if (!params.pose && (params.station_a !== params.station_b || params.via_station && params.transfers > 1 || !agv.freshReport?.station_arrival ||
      agv.freshReport.current_station !== params.station_a)) plan.tanks_clear_equipment_off = true;
  armConfirmation.value = { ...armReview.value, plan };
  nextTick(() => armHeading.value?.focus());
}
async function claim(owner, id) {
  const halt = agv.haltRevision;
  await agv.post({ action: 'claim_owner', owner }, id);
  if (agv.feedback(id)?.tone === 'failed') return false; // Another tab can have the control that the next status shows.
  // The lease can come with the next status report.
  for (let i = 0; i < 25 && !mounted.gone && (agv.state.owner !== owner || owner === robotOwner && !agv.state.module_lease_id); i++) {
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  return !mounted.gone && agv.haltRevision === halt && agv.state.owner === owner;
}
const mounted = { gone: false };
onUnmounted(() => { mounted.gone = true; });
async function startLoop(params) {
  if (!oneStep.value) return reviewLoop(params);
  if (!pageArmed.value || blockOf(params)) return;
  const plan = JSON.stringify(params), approval = disarms.value;
  // After a console restart the shown lease can belong to the old session. The claim keeps a lease that we have.
  if (!await claim(robotOwner, 'job-owner-robot')) return;
  if (approval !== disarms.value || plan !== JSON.stringify(params.pose ? { ...loop.pose.params, pose: params.pose } : params.continue_from ? loop.resume : loop.params)) return;
  reviewLoop(params);
  confirmNow();
}
function confirmNow() {
  if (!armConfirmation.value) return;
  armOperator.value = 'Dev console';
  armStation.value = String(agv.freshReport?.current_station || '');
  confirmArm();
}
watch(() => agv.haltRevision, () => { if (loop) disarm(); }, { flush: 'sync' });
function confirmArm() {
  if (loop && (!armConfirmation.value?.plan || blockOf(armConfirmation.value.plan.params))) return;
  if (!loop && agv.armReason || agv.state.module_arm_enrolled === false || !armConfirmation.value || !armOperator.value.trim() || stationMissing.value) return;
  const { lease_id, plan, ...review } = armConfirmation.value;
  const operator = armOperator.value.trim();
  if (!oneStep.value) {
    if (plan && pageArmed.value) disarm(); // Consume any switch left on in Calibration.
    try { localStorage.setItem(operatorKey, operator); } catch {}
  }
  armConfirmation.value = null;
  armOperator.value = '';
  void agv.post({ action: 'arm', armed: true, ...review,
    module_attestation: { confirmed: true, operator, owner: review.executor_owner, lease_id,
      ...(plan ? { loop: plan } : robotArm.value ? { station: station.value } : {}) } }, 'armed');
}
// A link setting changes on the reported result. Cancel the native switch's immediate toggle.
const robotChosen = ref(false);
const claimPage = computed(() => agvPage && oneStep.value && !agv.armed && agv.state.job_gateway && !agvOwnerReason.value &&
  (!agv.state.owner || agv.state.owner === 'calibration' && !agv.state.calibration_awaiting_arm ||
    idleRobot.value && agv.state.loop_available && !robotChosen.value));
const armBlock = computed(() => claimPage.value && agv.armReason === CHOOSE_OWNER ? '' : agv.armReason);
const armAdvice = computed(() => {
  if (!armBlock.value) return '';
  if (armBlock.value === CHOOSE_OWNER && !showRobotChoice.value) {
    return restoreOwner.value ? 'Arm blocked. Press Restore AGV page ownership.' : 'Arm blocked. No page has control. Press Select AGV page.';
  }
  if (armBlock.value === PAUSED_ARM && !agv.operatorReadOnly && releaseTarget(agv)) return 'Arm blocked by Pause.';
  return (agv.armed ? 'Disarm' : 'Arm') + ' blocked. ' + armBlock.value;
});
async function requestArm(event) {
  event.preventDefault();
  if (armBlock.value) return;
  if (claimPage.value && (!await claim('agv-page', 'job-owner-agv') || agv.armReason)) return;
  if (moduleArm.value && !agv.armed) {
    armConfirmation.value = armReview.value;
    if (oneStep.value && (!robotArm.value || agv.freshReport?.current_station)) return confirmNow();
    nextTick(() => armHeading.value?.focus());
    return;
  }
  void agv.post({ action: 'arm', armed: !agv.armed }, 'armed');
}
</script>

<template>
  <Card v-if="full" data-ui="agv.owner.panel" class="ownership-card movement [--p-card-body-padding:.75rem]" aria-labelledby="job-owner-title" :data-armed="Boolean(agv.armed)">
    <template #title><h2 id="job-owner-title" class="m-0">Control and Arm</h2></template>
    <template #content>
      <p>{{ ownerSummary }}<template v-if="armExpiry"> · confirmation valid until {{ armExpiry.time }} ({{ armExpiry.countdown }} remaining)</template></p>
      <Message v-if="agv.moduleAttestationExpired" severity="warn">The module Arm confirmation expired. Confirm and Arm again.</Message>
      <p v-if="loop && agv.armed && agv.state.owner === 'agv-page' && !agv.state.executor_job && !armBlock">To use Pick/place, switch to Disarm.</p>
      <p v-if="checkReason && agv.state.job_gateway" id="agv-owner-check-reason">{{ restoreOwner ? 'Restore AGV page ownership, then finish Operator check.' : checkReason }}</p>
      <div v-if="agv.state.job_gateway" class="owner-actions my-[.35rem]" role="group" aria-label="Job owner actions">
        <OperatorButton v-if="!(loop && oneStep) && (agv.state.owner !== 'agv-page' || restoreOwner)" explain fluid outlined data-ui="agv.owner.manual" id="job-owner-agv" :label="restoreOwner ? 'Restore AGV page ownership' : 'Select AGV page'"
          :why="agvOwnerReason" :why-id="checkReason && !restoreOwner ? 'agv-owner-check-reason' : agvOwnerReason === ownerReason ? 'agv-owner-reason' : undefined"
          :outcome="agv.feedback('job-owner-agv')" @press="agv.post({ action: 'claim_owner', owner: 'agv-page' }, 'job-owner-agv')" />
        <OperatorButton explain fluid outlined data-ui="agv.owner.robot" v-if="showRobotChoice"
          id="job-owner-robot" label="Select robot control" :why="ownerReason" why-id="agv-owner-reason" :outcome="agv.feedback('job-owner-robot')"
          @press="robotChosen = true; agv.post({ action: 'claim_owner', owner: robotOwner }, 'job-owner-robot')" />
        <OperatorButton explain fluid outlined data-ui="agv.owner.release" v-if="agv.state.owner && !externalOwner && !robotArm && !(loop && oneStep)" id="job-owner-release" label="Release owner" :why="ownerReason" :why-id="checkReason ? 'agv-owner-check-reason' : 'agv-owner-reason'"
          :outcome="agv.feedback('job-owner-release')" @press="agv.post({ action: 'claim_owner', owner: null }, 'job-owner-release')" />
        <OperatorButton explain fluid outlined data-ui="agv.owner.takeback" v-if="externalOwner && !(oneStep && robotArm)" id="take-back-control"
          label="Take back control" :why="takebackReason" :outcome="agv.feedback('take-back-control')" @press="takeback = armReview" />
        <p v-else-if="agv.feedback('take-back-control')" class="outcome" role="status">{{ agv.feedback('take-back-control').text }}</p>
      </div>
      <small v-if="agv.state.job_gateway && !(loop && oneStep) && ownerReason && ownerReason !== checkReason" id="agv-owner-reason" class="outcome">{{ ownerReason }}</small>
      <section v-if="showAckReset" data-ui="agv.ackreset.panel" aria-label="Dev AGV link reset">
        <OperatorButton explain outlined data-ui="agv.ackreset.review" id="reset-ack" label="Reset AGV link"
          :why="ackResetReason" @press="ackReview = armReview" />
        <p>A new link cannot identify an old reply. Use Reset AGV link only for a supervised test at the e-stop.</p>
      </section>
      <p v-if="agv.feedback('reset-ack')" class="outcome" role="status">{{ agv.feedback('reset-ack').text }}</p>
      <OperatorButton v-if="agvPage && agv.state.dev_clear_stop === true &&
        agv.state.executor_stop?.confirmed === true && agv.state.executor_stop.stop_proof === 'feedback'"
        explain outlined data-ui="agv.stop.clear" id="clear-stop" label="Clear Stop" :why="clearStopReason"
        @press="agv.post({ action: 'clear_stop' }, 'clear-stop')" />
      <p v-if="agv.state.executor_job">Current job · {{ agv.state.executor_job.state }}</p>
      <div v-if="loop && !agv.armed" class="loop-actions grid gap-2">
        <div v-if="oneStep" class="operator-arm" :class="{ armed: pageArmed }">
          <label for="loop-arm"><ToggleSwitch input-id="loop-arm" :pt="{ input: { 'data-ui': 'loop.arm' } }" :model-value="pageArmed" @update:model-value="setArm" /> {{ pageArmed ? 'Disarm' : 'Arm' }}</label>
          <strong v-if="loop.forceMode" class="text-sm">Force mode{{ loop.params ? ` · ${loop.params.contact_force_n} N · ${loop.params.contact_extra_mm} mm` : ' is on.' }}</strong>
          <small id="loop-arm-help">{{ pageArmReason() || 'Arm permits motion.' }} You are at the e-stop. The path and doors are clear. The TCP and Tool box are correct. For an AGV trip, the tanks are clear and the equipment is off.</small>
        </div>
        <strong v-if="loop.forceMode && !oneStep">Force mode is on.</strong>
        <OperatorButton :motion="oneStep" fluid id="start" data-ui="loop.start" :label="loop.start || 'Start'" :why="startWhy" :why-id="startWhyId" @press="startLoop(loop.params)" />
        <OperatorButton v-if="loop.pose" :motion="oneStep" fluid id="travel-pose" data-ui="loop.travel" label="Move to travel pose" :why="poseWhy" :why-id="poseWhyId" @press="startLoop(loop.pose.params)" />
        <div v-if="loop.pose" class="grid grid-cols-2 gap-2" role="group" aria-label="Gripper">
          <OperatorButton v-for="pose in ['open', 'close']" :key="pose" :motion="oneStep" fluid :id="'gripper-' + pose" data-ui="loop.gripper" :data-ui-key="pose" :label="POSES[pose]"
            :why="poseWhy" :why-id="poseWhyId || (poseWhy ? 'agv-travel-pose-why' : undefined)" @press="startLoop({ ...loop.pose.params, pose })" />
          <small class="col-span-2">Hold the item before you press Open gripper.</small>
        </div>
        <small v-if="loop.resume" class="saved-step"><strong>{{ loop.savedAction }}<template v-if="loop.resume.contact_force_n"> · Force mode {{ loop.resume.contact_force_n }} N · {{ loop.resume.contact_extra_mm ?? 5 }} mm</template></strong><template v-if="loop.savedTool"> · Boxes {{ loop.savedTool }}</template></small>
        <OperatorButton v-if="loop.resume" :motion="oneStep" fluid id="continue" data-ui="loop.continue" label="Continue" :why="continueWhy" :why-id="continueWhy && continueWhy === startWhy ? startWhyId || 'agv-start-why' : undefined" @press="startLoop(loop.resume)" />
      </div>
      <label v-else for="agv-armed" class="check">
        <ToggleSwitch input-id="agv-armed" :model-value="Boolean(agv.armed)" :disabled="Boolean(armBlock)"
          :pt="{ input: { 'data-ui': 'agv.movement.arm', 'aria-describedby': (armReasonId || 'agv-armed-why') + ' agv-armed-outcome', onClick: requestArm } }" />
        {{ agv.armed ? 'Disarm' : 'Arm' }}
        <i v-if="armBlock" class="pi pi-lock text-sm text-muted-color" aria-hidden="true" />
      </label>
      <small v-if="!armReasonId && !(loop && oneStep && !agv.armed)" id="agv-armed-why" class="outcome">{{ armAdvice || (
        oneStep && !agv.armed && !loop ? (moduleArm && !claimPage ? 'Arm lets ' + ownerLabel(agv.state.owner) + ' move the AGV for up to 30 minutes. ' : '') + 'You are at the e-stop. The arm is folded. The path, tanks and doors are clear. The equipment is off.' : '') }}</small>
      <small v-if="!loop && agv.state.tank_permit === 'arm' && !agv.armed">Arm also confirms tanks clear, equipment off.</small>
      <p id="agv-armed-outcome" class="outcome" :data-state="agv.feedback('armed')?.tone">
        <ProgressSpinner v-if="agv.feedback('armed')?.pending" class="field-spinner" aria-hidden="true" />
        <StateIcon v-else :tone="agv.feedback('armed')?.tone" />{{ agv.feedback('armed')?.text }}
      </p>
      <p v-if="loop && oneStep && !robotArm && agv.feedback('job-owner-robot')?.tone === 'failed'" class="outcome" role="alert" data-state="failed">{{ agv.feedback('job-owner-robot').text }}</p>
      <!-- Below the motion buttons: they keep their place when control changes. -->
      <OperatorButton v-if="agv.state.job_gateway && robotArm" explain fluid :outlined="!loop" :text="Boolean(loop)" class="mt-2" data-ui="agv.owner.robot.release"
        id="job-owner-robot-release" label="Release robot control" :why="agv.operatorKeyReason || (agv.busy ? 'Wait for the current request.' : '')"
        :outcome="loop && agv.feedback('job-owner-robot')?.tone === 'done' ? null : agv.feedback('job-owner-robot')"
        @press="agv.post({ action: 'claim_owner', owner: null }, 'job-owner-robot')" />
      <section v-if="armConfirmation" class="arm-review" data-ui="agv.arm.attestation" aria-labelledby="module-arm-heading">
        <h3 id="module-arm-heading" ref="armHeading" tabindex="-1">Arm for {{ ownerLabel(armConfirmation.executor_owner) }}</h3>
        <p v-if="armConfirmation.plan && !armConfirmation.plan.tanks_clear_equipment_off">You are at the e-stop. The arm path is clear.</p>
        <p v-else>You are at the e-stop. The arm is folded. The path and tank equipment are clear.</p>
        <p>Arm permits moves for up to 30 minutes while this client has control.</p>
        <p v-if="agv.state.module_arm_enrolled === false"><a data-ui="agv.arm.enroll" href="/operator-key">Sign in to use Arm.</a></p>
        <p v-if="armConfirmation.plan?.params.pose">
          {{ POSES[armConfirmation.plan.params.pose] }} · Station {{ armConfirmation.plan.params.station }} · Boxes {{ nameOf(armConfirmation.plan.params.collision_scene) }}
          <template v-if="armConfirmation.plan.params.pose === 'travel'"> · Item {{ armConfirmation.plan.params.item_height_mm }} mm · Speed {{ armConfirmation.plan.params.speed_mm_s }} mm/s</template>
        </p>
        <p v-else-if="armConfirmation.plan">
          <template v-if="armConfirmation.plan.tanks_clear_equipment_off">The tanks are clear. The equipment is off for this run.</template>
          Check the TCP, item size and path. Use the taught offsets.
          Confirm to {{ armConfirmation.plan.params.continue_from ? 'continue' : 'start' }} the {{ armConfirmation.plan.params.only ? 'single ' + armConfirmation.plan.params.only : 'loop' }}.
          {{ armConfirmation.plan.params.only ? '' : 'A · ' }}{{ nameOf(armConfirmation.plan.params.project) }} · Station {{ armConfirmation.plan.params.station_a }} · Tank {{ armConfirmation.plan.params.tank_a }}
          <template v-if="!armConfirmation.plan.params.only">
            B · {{ nameOf(armConfirmation.plan.params.place_project) }} · Station {{ armConfirmation.plan.params.station_b }} · Tank {{ armConfirmation.plan.params.tank_b }}
            <template v-for="(row,i) in armConfirmation.plan.params.extra_rows" :key="i">
              {{ 'CDEFGH'[i] }} · {{ nameOf(row.project) }} · Station {{ row.station }} · Tank {{ row.tank }}
            </template>
            · Transfers {{ armConfirmation.plan.params.transfers }}
            <template v-if="armConfirmation.plan.params.via_station && armConfirmation.plan.params.transfers > 1"> · Drive to station {{ armConfirmation.plan.params.via_station }} and back before each new PICK.</template>
          </template>
          <template v-if="!armConfirmation.plan.params.continue_from"> · Grip point (mm, deg) {{ loop.grip }}</template> · {{ loop.weights?.(armConfirmation.plan.params) }}
          · Boxes {{ nameOf(armConfirmation.plan.params.collision_scene) }} · Item {{ armConfirmation.plan.params.item_height_mm }} mm · Fast speed without item {{ armConfirmation.plan.params.fast_speed_mm_s }} mm/s, with item {{ armConfirmation.plan.params.fast_item_speed_mm_s ?? armConfirmation.plan.params.fast_speed_mm_s }} mm/s · Final approach {{ armConfirmation.plan.params.final_approach_mm ?? 100 }} mm · Final speed without item {{ armConfirmation.plan.params.speed_mm_s }} mm/s, with item {{ armConfirmation.plan.params.item_speed_mm_s ?? armConfirmation.plan.params.speed_mm_s }} mm/s
          <template v-if="armConfirmation.plan.params.joint_empty_speed_deg_s"> · Joint speed without item {{ armConfirmation.plan.params.joint_empty_speed_deg_s }} °/s, with item {{ armConfirmation.plan.params.joint_speed_deg_s }} °/s</template>
          <template v-if="armConfirmation.plan.params.vertical_empty_mm"> · Vertical without item {{ armConfirmation.plan.params.vertical_empty_mm }} mm, with item {{ verticalLoaded(armConfirmation.plan.params) }} mm</template>
          <template v-if="armConfirmation.plan.params.blend_mm"> · Smooth moves {{ armConfirmation.plan.params.blend_mm }} mm</template>
          <template v-if="armConfirmation.plan.params.contact_force_n"> · Force mode is on. Contact force {{ armConfirmation.plan.params.contact_force_n }} N · Extra depth {{ armConfirmation.plan.params.contact_extra_mm ?? 5 }} mm</template>
        </p>
        <template v-else-if="robotArm">
          <label for="module-arm-station">Station number · where the AGV stands</label>
          <InputText id="module-arm-station" v-model="armStation" data-ui="agv.arm.station" inputmode="numeric" />
        </template>
        <label for="module-arm-operator">Operator name · your name</label>
        <InputText id="module-arm-operator" v-model="armOperator" data-ui="agv.arm.operator" maxlength="80" autocomplete="off" />
        <div class="controls">
          <OperatorButton explain :motion="Boolean(armConfirmation.plan)" id="confirm-module-arm" data-ui="agv.arm.confirm" label="Confirm and Arm"
            :why="loopBlock || !loop && agv.armReason || (agv.state.module_arm_enrolled === false ? 'Select Sign in again.' : !armOperator.trim() ? 'Enter the operator name.' : stationMissing ? 'Enter the station number.' : '')" @press="confirmArm" />
          <OperatorButton explain id="cancel-module-arm" data-ui="agv.arm.cancel" label="Cancel" @press="armConfirmation = null; armOperator = ''" />
        </div>
      </section>
      <Dialog :visible="Boolean(takeback)" modal append-to="self" @update:visible="closeTakeback">
        <template #header><h3 id="take-back-control-heading">Take back control from {{ ownerLabel(takeback?.executor_owner) }}</h3></template>
        <p>I am at the e-stop and the AGV is stopped. This ends the lease for the module and disarms the AGV.</p>
        <label for="take-back-operator">Operator name · your name</label>
        <InputText id="take-back-operator" v-model="takebackOperator" data-ui="agv.owner.takebackoperator" maxlength="80" autocomplete="off" />
        <div class="controls">
          <OperatorButton explain id="take-back-confirm" data-ui="agv.owner.takebackconfirm" label="Confirm takeback"
            :why="takebackReason || (!takebackOperator.trim() ? 'Enter the operator name.' : '')" @press="confirmTakeback" />
          <OperatorButton explain id="take-back-cancel" data-ui="agv.owner.takebackcancel" label="Cancel" @press="closeTakeback" />
        </div>
      </Dialog>
      <Dialog :visible="Boolean(ackReview)" modal append-to="self" @update:visible="closeAckReset">
        <template #header><h3>Confirm AGV link reset</h3></template>
        <div id="ack-reset-review">
          <p>I am at the e-stop and the AGV is stopped. Stay there while the IPC checks the link. Switch on Arm again after the check.</p>
          <p>The AGV link can still give an old reply.</p>
          <label for="ack-reset-operator">Operator name · your name</label>
          <InputText id="ack-reset-operator" data-ui="agv.ackreset.operator" v-model="ackOperator" maxlength="80" autocomplete="off" />
          <div class="controls">
            <OperatorButton explain id="ack-reset-confirm" data-ui="agv.ackreset.confirm" label="Confirm reset"
              :why="ackResetReason || (!ackOperator.trim() ? 'Enter the operator name.' : '')" @press="confirmAckReset" />
            <OperatorButton outlined id="ack-reset-cancel" data-ui="agv.ackreset.cancel" label="Cancel" @press="closeAckReset" />
          </div>
        </div>
      </Dialog>
    </template>
  </Card>
  <p v-else class="text-sm text-muted-color">{{ ownerSummary }}</p>
</template>
