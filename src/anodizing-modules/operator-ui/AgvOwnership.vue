<script setup>
import { computed, nextTick, ref, watch } from 'vue';
import Card from 'primevue/card';
import Dialog from 'primevue/dialog';
import InputText from 'primevue/inputtext';
import Message from 'primevue/message';
import ProgressSpinner from 'primevue/progressspinner';
import ToggleSwitch from 'primevue/toggleswitch';
import OperatorButton from './OperatorButton.vue';
import StateIcon from './StateIcon.vue';
import { ownerLabel } from './agvFeedback';

const { agv, full, agvPage, armReasonId } = defineProps({
  agv: { type: Object, required: true }, full: Boolean, agvPage: Boolean, armReasonId: String,
});
const ownerSummary = computed(() => {
  const owner = ownerLabel(agv.state.owner) ?? 'None';
  const armed = agv.armed ? agv.state.armed_for ? 'Armed for ' + ownerLabel(agv.state.armed_for) : 'Armed' :
    agv.state.executor_reachable === false ? 'Arm state unknown' : 'Disarmed';
  return `Owner ${owner} · ${armed}`;
});
const checkReason = computed(() => {
  const check = agv.state.operator_check;
  return agvPage && !agv.state.stop_unconfirmed && check &&
    (check.technician || (!agv.state.programme_motion_block && check.run_id == null))
    ? 'Finish the Operator check on the left first.' : '';
});
const restoreOwner = computed(() => agv.state.retained_owner_recovery === true);
function ownerBlock(restoring = false) {
  if (checkReason.value && !restoring) return checkReason.value;
  if (agv.operatorReadOnly) return 'Enroll the operator key to change the job owner.';
  if (agv.state.programme_motion_block) return agv.blockText('programme_motion_block');
  if (agv.state.executor_job && ['accepted', 'running', 'waiting'].includes(agv.state.executor_job.state)) {
    return `Job ${agv.state.executor_job.job_id ?? agv.state.executor_job.id ?? 'unknown'} is active. Wait for it to finish or use Stop.`;
  }
  if (agv.state.manual_visit && !restoring) return `The visit to station ${agv.state.manual_visit.station} is still retained. Review its result before changing the job owner.`;
  if (agv.state.stop_unconfirmed) return 'Verify a safe halt before changing the job owner.';
  if (agv.state.owner && !['agv-page', 'calibration'].includes(agv.state.owner)) {
    return `${agv.state.owner} owns the executor. Wait for it to release control or use Take back control when stopped.`;
  }
  return agv.busy ? 'Wait for the current request.' : '';
}
const ownerReason = computed(() => ownerBlock());
const agvOwnerReason = computed(() => ownerBlock(restoreOwner.value));
const armConfirmation = ref(null);
const armOperator = ref('');
const robotOwner = 'dev-console-robot';
const armStation = ref('');
const robotArm = computed(() => agv.state.owner === robotOwner);
const station = computed(() => Number(armStation.value));
const stationMissing = computed(() => robotArm.value &&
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
  if (agv.operatorReadOnly || s.module_arm_enrolled === false) return 'Enroll this browser to take back control.';
  if (s.programme_motion_block || s.recipe_active || ['accepted', 'running', 'waiting'].includes(s.executor_job?.state)) {
    return 'Press Stop first, then take back control.';
  }
  if (s.stop_unconfirmed || s.executor_stop?.confirmed === false) {
    return 'Finish the pending Stop first.';
  }
  if (s.executor_reachable === false || !s.module_lease_id || !agv.freshReport ||
      agv.age >= (s.feedback_active_limit_s ?? 3) || agv.freshReport.stopped !== true || agv.freshReport.actual_speed_m_h !== 0) {
    return 'Wait for fresh, stopped AGV feedback and a current module lease.';
  }
  if (s.raw_review_pending) return 'Finish the raw settings review first.';
  return agv.busy ? 'Wait for the current request.' : '';
});
function closeTakeback() {
  takeback.value = null;
  takebackOperator.value = '';
}
watch([() => JSON.stringify(armReview.value), () => agv.haltRevision], closeTakeback, { flush: 'sync' });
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
  !Number.isFinite(agv.age) || agv.age >= (agv.state.feedback_active_limit_s ?? 3) ||
  agv.freshReport?.stopped !== true || agv.freshReport.actual_speed_m_h !== 0
  ? 'Clear Stop requires an idle, disarmed AGV and fresh feedback at zero speed.' : '');
const ackReview = ref(null);
const ackOperator = ref('');
const ackResetReason = computed(() => {
  const state = agv.state;
  if (agv.operatorReadOnly || state.module_arm_enrolled === false) return 'Enroll the operator key first.';
  if (state.stop_unconfirmed || state.executor_stop?.confirmed === false) return 'Finish the pending Stop first.';
  if (state.armed || state.arming || state.owner !== 'agv-page' || state.recipe_active ||
      state.recovery_required || state.operator_check_required || state.programme_motion_block ||
      ['accepted', 'running', 'waiting', 'queued'].includes(state.executor_job?.state)) {
    return 'Disarm, finish the job or Operator check, and select the AGV page owner.';
  }
  if (state.raw_review_pending) return 'Finish the raw settings review first.';
  if (!agv.freshReport || agv.age >= (state.feedback_active_limit_s ?? 3) ||
      agv.freshReport.stopped !== true || agv.freshReport.actual_speed_m_h !== 0) return 'Wait for fresh, stopped feedback.';
  return agv.busy ? 'Wait for the current request.' : '';
});
function closeAckReset() {
  ackReview.value = null;
  ackOperator.value = '';
}
watch([showAckReset, () => JSON.stringify(armReview.value), () => agv.haltRevision], closeAckReset, { flush: 'sync' });
function confirmAckReset() {
  if (!showAckReset.value || !ackReview.value || ackResetReason.value || !ackOperator.value.trim()) return;
  const review = ackReview.value;
  const operator = ackOperator.value.trim();
  closeAckReset();
  void agv.post({ ...review, action: 'reset_ack', operator, confirmed: true }, 'reset-ack');
}
const armExpiry = computed(() => {
  const current = agv.state.module_attestation;
  if (!current || !agv.armed || agv.moduleAttestationExpired) return null;
  const time = new Date(current.expires_at * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
  const seconds = Math.ceil(agv.armConfirmationRemaining);
  return { time, countdown: `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}` };
});
watch([() => JSON.stringify(armReview.value), () => agv.haltRevision, () => agv.armReason, () => agv.armed], () => {
  armConfirmation.value = null;
  armOperator.value = '';
  armStation.value = '';
}, { flush: 'sync' });

function confirmArm() {
  if (agv.armReason || agv.state.module_arm_enrolled === false || !armConfirmation.value || !armOperator.value.trim() || stationMissing.value) return;
  const { lease_id, ...review } = armConfirmation.value;
  const operator = armOperator.value.trim();
  armConfirmation.value = null;
  armOperator.value = '';
  void agv.post({ action: 'arm', armed: true, ...review,
    module_attestation: { confirmed: true, operator, owner: review.executor_owner, lease_id,
      ...(robotArm.value ? { station: station.value } : {}) } }, 'armed');
}
// A link setting changes on the reported result. Cancel the native switch's immediate toggle.
function requestArm(event) {
  event.preventDefault();
  if (agv.armReason) return;
  if (moduleArm.value && !agv.armed) {
    armConfirmation.value = armReview.value;
    nextTick(() => armHeading.value?.focus());
    return;
  }
  void agv.post({ action: 'arm', armed: !agv.armed }, 'armed');
}
</script>

<template>
  <Card v-if="full" data-ui="agv.owner.panel" class="ownership-card movement [--p-card-body-padding:.75rem]" aria-labelledby="job-owner-title" :data-armed="Boolean(agv.armed)">
    <template #title><h2 id="job-owner-title" class="m-0">Job ownership</h2></template>
    <template #content>
      <p>{{ ownerSummary }}<template v-if="armExpiry"> · confirmation valid until {{ armExpiry.time }} ({{ armExpiry.countdown }} remaining)</template></p>
      <Message v-if="agv.moduleAttestationExpired" severity="warn">The module Arm confirmation expired. Confirm and Arm again.</Message>
      <p v-if="checkReason && agv.state.job_gateway" id="agv-owner-check-reason">{{ restoreOwner ? 'Restore AGV page ownership, then finish Operator check.' : checkReason }}</p>
      <div v-if="agv.state.job_gateway" class="my-[.45rem] grid gap-[.45rem]" role="group" aria-label="Job owner actions">
        <OperatorButton explain fluid outlined data-ui="agv.owner.manual" id="job-owner-agv" :label="restoreOwner ? 'Restore AGV page ownership' : 'Select AGV page'"
          :why="agvOwnerReason" :why-id="checkReason && !restoreOwner ? 'agv-owner-check-reason' : undefined"
          :outcome="agv.feedback('job-owner-agv')" @press="agv.post({ action: 'claim_owner', owner: 'agv-page' }, 'job-owner-agv')" />
        <OperatorButton explain fluid outlined data-ui="agv.owner.robot" v-if="agv.state.robot_step_available && !robotArm"
          label="Select robot control" :why="ownerReason" :outcome="agv.feedback('job-owner-robot')"
          @press="agv.post({ action: 'claim_owner', owner: robotOwner }, 'job-owner-robot')" />
        <OperatorButton explain fluid outlined data-ui="agv.owner.robot.release" v-if="robotArm"
          label="Release robot control" :why="agv.operatorKeyReason || (agv.busy ? 'Wait for the current request.' : '')"
          :outcome="agv.feedback('job-owner-robot')"
          @press="agv.post({ action: 'claim_owner', owner: null }, 'job-owner-robot')" />
        <OperatorButton explain fluid outlined data-ui="agv.owner.release" v-if="agv.state.owner && !externalOwner" id="job-owner-release" label="Release owner" :why="ownerReason" :why-id="checkReason ? 'agv-owner-check-reason' : undefined"
          :outcome="agv.feedback('job-owner-release')" @press="agv.post({ action: 'claim_owner', owner: null }, 'job-owner-release')" />
        <OperatorButton explain fluid outlined data-ui="agv.owner.takeback" v-if="externalOwner" id="take-back-control"
          label="Take back control" :why="takebackReason" :outcome="agv.feedback('take-back-control')" @press="takeback = armReview" />
        <p v-else-if="agv.feedback('take-back-control')" class="outcome" role="status">{{ agv.feedback('take-back-control').text }}</p>
      </div>
      <section v-if="showAckReset" data-ui="agv.ackreset.panel" aria-label="Dev AGV link reset">
        <OperatorButton explain outlined data-ui="agv.ackreset.review" id="reset-ack" label="Reset AGV link"
          :why="ackResetReason" @press="ackReview = armReview" />
        <p>An old status report could still be mistaken for new feedback. Use this only during supervised testing at the e-stop.</p>
      </section>
      <p v-if="agv.feedback('reset-ack')" class="outcome" role="status">{{ agv.feedback('reset-ack').text }}</p>
      <OperatorButton v-if="agvPage && agv.state.dev_clear_stop === true &&
        agv.state.executor_stop?.confirmed === true && agv.state.executor_stop.stop_proof === 'feedback'"
        explain outlined data-ui="agv.stop.clear" id="clear-stop" label="Clear Stop" :why="clearStopReason"
        @press="agv.post({ action: 'clear_stop' }, 'clear-stop')" />
      <p v-if="agv.state.executor_job">Current job {{ agv.state.executor_job.job_id }} · {{ agv.state.executor_job.state }}</p>
      <label for="agv-armed" class="check">
        <ToggleSwitch input-id="agv-armed" :model-value="Boolean(agv.armed)" :disabled="Boolean(agv.armReason)"
          :pt="{ input: { 'data-ui': 'agv.movement.arm', 'aria-describedby': (armReasonId || 'agv-armed-why') + ' agv-armed-outcome', onClick: requestArm } }" />
        Armed
        <i v-if="agv.armReason" class="pi pi-lock text-sm text-muted-color" aria-hidden="true" />
      </label>
      <small v-if="!armReasonId" id="agv-armed-why" class="outcome">{{ agv.armReason ? (agv.armed ? 'Disarm' : 'Arm') + ' blocked. ' + agv.armReason : '' }}</small>
      <p id="agv-armed-outcome" class="outcome" :data-state="agv.feedback('armed')?.tone">
        <ProgressSpinner v-if="agv.feedback('armed')?.pending" class="field-spinner" aria-hidden="true" />
        <StateIcon v-else :tone="agv.feedback('armed')?.tone" />{{ agv.feedback('armed')?.text }}
      </p>
      <section v-if="armConfirmation" data-ui="agv.arm.attestation" aria-labelledby="module-arm-heading">
        <h3 id="module-arm-heading" ref="armHeading" tabindex="-1">Arm for {{ ownerLabel(armConfirmation.executor_owner) }}</h3>
        <p>I am at the e-stop, the arm is folded, and the path and tank equipment are clear.</p>
        <p>This confirmation covers the module’s moves for up to 30 minutes while it holds control.</p>
        <p v-if="agv.state.module_arm_enrolled === false"><a data-ui="agv.arm.enroll" href="/operator-key">Enroll this browser again to confirm Arm for a module.</a></p>
        <template v-if="robotArm">
          <label for="module-arm-station">Station number</label>
          <InputText id="module-arm-station" v-model="armStation" data-ui="agv.arm.station" inputmode="numeric" />
        </template>
        <label for="module-arm-operator">Operator name</label>
        <InputText id="module-arm-operator" v-model="armOperator" data-ui="agv.arm.operator" maxlength="80" autocomplete="off" />
        <div class="controls">
          <OperatorButton explain id="confirm-module-arm" data-ui="agv.arm.confirm" label="Confirm and Arm"
            :why="agv.armReason || (agv.state.module_arm_enrolled === false ? 'Enroll this browser again.' : !armOperator.trim() ? 'Enter the operator name.' : stationMissing ? 'Enter the station number.' : '')" @press="confirmArm" />
          <OperatorButton explain id="cancel-module-arm" data-ui="agv.arm.cancel" label="Cancel" @press="armConfirmation = null; armOperator = ''" />
        </div>
      </section>
      <Dialog :visible="Boolean(takeback)" modal append-to="self" @update:visible="closeTakeback">
        <template #header><h3 id="take-back-control-heading">Take back control from {{ ownerLabel(takeback?.executor_owner) }}</h3></template>
        <p>I am at the e-stop and the AGV is stopped. This will end the module’s lease and disarm the AGV.</p>
        <label for="take-back-operator">Operator name</label>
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
          <p>I am at the e-stop and the AGV is stopped. Stay there during the quiet check. Arm is required again afterwards.</p>
          <p>An old status report could still be mistaken for new feedback.</p>
          <label for="ack-reset-operator">Operator name</label>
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
