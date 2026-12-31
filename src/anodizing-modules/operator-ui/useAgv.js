import { computed, onMounted, onUnmounted, reactive, shallowRef, ref } from 'vue';
import { request, requestError, simulationEnabled } from './api';
import { commandNumber } from './commandNumber';
import { guidance, learnedRange, ownerLabel, pauseAdvice, refused, teachStations } from './agvFeedback';
import { DEVICE_STOP, REHOME, suspendAwareClock } from '../app/anodizing_web/agv_assets/indicators.mjs';
import {
  badFrame, connectionKey, emptyJournal, eventText, faultText, isoNow, journalKey,
  load, newSession, reads, resultText, save, seconds, sessionKey, stationCallRequired, stationLimit, urgent,
  connectionKeyFor, pauseStationOnly, mergeJournal, savedRadioFields, rememberRadioOverrides, radioRouteError,
} from '../app/anodizing_web/web/agv-record.mjs';

const initialState = { connection_id: 0, sequence: -1, results: {}, log: [] };
const pendingWait = 'Wait for the current request.';
const connectionChanged = 'Connection changed. Check the AGV before trying again.';

export const CHOOSE_OWNER = 'No page has control. Press Select AGV page or Select robot control.';
export const PAUSED_ARM = 'Pause active. Select the AGV page and verify the remembered target before arming.';
export function useAgv(isAgv, pickRoute, operatorReadOnly) {
  const state = shallowRef(initialState);
  const capability = shallowRef(null);
  const report = shallowRef(null);
  const hasReportAge = ref(false);
  const now = suspendAwareClock();
  const clock = ref(now());
  let snapshotRequestedAt = clock.value;
  const stateError = ref('');
  const statusServiceError = ref('');
  const portsServiceError = ref('');
  const serviceError = computed(() => statusServiceError.value || portsServiceError.value);
  const portError = ref('');
  const outcomes = reactive(new Map());
  const latest = ref('');
  const busy = ref(false);
  const stationStarting = ref(false);
  const haltRevision = ref(0);
  const armedHere = ref(false);
  let resetPending = false;
  let firstAgvRead = true;
  let fetching = false;
  let lastPoll = -Infinity;
  let statePoll = false;
  let lastStatePoll = -Infinity;
  let badFrameUntil = 0;
  let retired = false;

  const savedSettings = ref(load(connectionKey, null));
  const initialMode = !simulationEnabled() || savedSettings.value?.mode === 'serial' ? 'serial' : 'simulator';
  const form = reactive({
    mode: initialMode, port: '', ...savedRadioFields(savedSettings.value, initialMode),
    stations: 3, speed: 500, station: 1,
  });
  const session = ref(load(sessionKey, newSession()));
  const savedJournal = load(journalKey, null);
  const journal = ref(savedJournal?.started_at === session.value.started_at && savedJournal.journal
    ? savedJournal.journal : emptyJournal());
  const recordNote = ref('');
  const sound = ref(false);
  let audio;

  const commands = computed(() => new Map((capability.value?.commands ?? []).map(item => [item.name, item])));
  const ports = computed(() => {
    const found = capability.value?.ports ?? [];
    const linked = state.value.connected && state.value.settings?.port;
    return linked && !found.some(port => port.device === linked) ? [{ device: linked }, ...found] : found;
  });
  const age = computed(() => state.value.status_age_s == null ? null :
    state.value.status_age_s + Math.max(0, clock.value - snapshotRequestedAt) / 1000);
  const sampleElapsed = computed(() => Math.max(0, clock.value - snapshotRequestedAt) / 1000);
  const manualTravel = computed(() => state.value.executor_link &&
    (state.value.executor_health?.manual_travel_unlimited === true || Number.isFinite(state.value.executor_health?.manual_travel_until)));
  const isolatedTrack = computed(() => manualTravel.value && state.value.executor_health.manual_travel_isolated_track === true &&
    (state.value.executor_health.manual_travel_unlimited || (performance.timeOrigin + clock.value) / 1000 < state.value.executor_health.manual_travel_until));
  const supervisedRange = computed(() => manualTravel.value ||
    (state.value.executor_link && state.value.executor_health?.simulated === false));
  // One late reply must not lock the page while the AGV stands idle. The IPC needs a report under 3 s before each motion.
  const stale = computed(() => {
    const still = idleLink.value && stationary.value && age.value != null;
    return Boolean(state.value.connected && (state.value.stale && !still ||
      (age.value ?? (state.value.connection_age_s ?? 0) + Math.max(0, clock.value - snapshotRequestedAt) / 1000) >=
        (still ? 10 : supervisedRange.value || state.value.recipe_active || pickRoute?.value ? 3 : 5)));
  });
  const freshReport = computed(() => state.value.connected && !stale.value ? state.value.status : null);
  const recoveryReport = computed(() => hasReportAge.value && Number.isFinite(age.value) ? freshReport.value : null);
  const maximumStation = computed(() => stationLimit(freshReport.value));
  const lowBatteryRemaining = computed(() => freshReport.value && !state.value.stop_unconfirmed &&
    state.value.executor_reachable !== false && !serviceError.value
    ? Math.max(0, (state.value.low_battery_override_remaining_s ?? 0) - (clock.value - snapshotRequestedAt) / 1000) : 0);

  const blockText = (key, raw = state.value[key]) => guidance(state.value.feedback?.[key], raw);
  const executorDownReason = computed(() => blockText('error') ||
    'The IPC on the AGV is not answering. Check AGV power.');
  function staleReason() {
    const elapsed = age.value == null ? 'There is no current status reading.' :
      `The last status reading is ${seconds(age.value)} seconds old.`;
    if (connectionLabel.value === 'AGV link: Late') return `${elapsed} The IPC is trying again.`;
    return `${elapsed} Select Connection. Press Query status. If the AGV does not reply, check the link.`;
  }
  function faultReason(report) {
    if (report.fault_code !== 0) {
      return `${report.fault_code == null ? 'The fault reading is unavailable.' : faultText(report) + '.'} Check the AGV. Clear the fault when safe. Select Connection. Press Query status.`;
    }
    if (report.obstacle_stop !== false) {
      const reason = report.obstacle_stop ? 'The AGV reports an obstacle stop.' : 'The obstacle-stop reading is unavailable.';
      return `${reason} Stay clear. Check the track. The AGV can move when the track is clear.`;
    }
    return '';
  }
  function manualFeedbackReason() {
    const report = freshReport.value;
    if (!report || age.value == null) return staleReason();
    if (report.command_stop === true) return DEVICE_STOP;
    const fault = faultReason(report);
    if (fault) return fault;
    const configured = state.value.executor_health?.manual_travel_min_battery;
    const floor = lowBatteryRemaining.value && (!state.value.job_gateway || state.value.owner === 'agv-page')
      ? 5 : Number.isFinite(configured) ? Math.max(5, configured) : configured;
    const battery = report.battery_percent;
    if (Number.isFinite(floor) && (!Number.isFinite(battery) || battery < floor || battery > 100)) {
      const reading = Number.isFinite(battery) ? `${battery}%` : 'unavailable';
      return `The reported battery is ${reading}. Manual travel requires at least ${floor}%. Charge if needed, then press Query status.`;
    }
    return '';
  }

  const managedLink = computed(() => state.value.executor_health?.wired_link_managed === true);
  const unmanagedLink = computed(() => state.value.executor_health?.wired_link_managed === false ||
    state.value.sequence >= 0 && !state.value.executor_link);
  const closedLinkReason = computed(() => managedLink.value ? 'Wait for the IPC to restore the AGV link.' :
    unmanagedLink.value ? 'The AGV connection is closed. Choose Wired and press Connect.' :
      'Waiting for the IPC to report how the AGV link is managed.');
  const pausedTarget = computed(() => {
    const report = freshReport.value;
    const target = report?.target_station;
    return state.value.executor_health?.manual_resume === true && report?.paused === true &&
      report.mode === 2 && Number.isInteger(target) && target > 0 && target <= maximumStation.value ? target : null;
  });
  const wiredLinkDown = computed(() => state.value.wired_link_down === undefined
    ? !freshReport.value : state.value.wired_link_down || age.value >= 5);
  // The idle display can outlast the three-second control fence.
  const idleLink = computed(() => {
    const s = state.value;
    return managedLink.value && s.connected === true && s.executor_reachable === true && !serviceError.value && !s.error &&
      s.armed === false && !s.arming && !s.executor_job && !s.manual_visit && !s.recipe_active;
  });
  const stationary = computed(() => state.value.status?.stopped === true && state.value.status.actual_speed_m_h === 0);
  const idleWait = computed(() => idleLink.value && stationary.value && state.value.feedback_idle_limit_s === 10 &&
    state.value.link_display_down !== true && age.value >= 3 && age.value < 10 && armReason.value === staleReason());
  const displayReport = computed(() => {
    if (freshReport.value) return freshReport.value;
    const s = state.value;
    return idleLink.value && !pickRoute?.value && s.wired_link_down === false && age.value >= 3 && !wiredLinkDown.value &&
      stationary.value ? s.status : null;
  });
  const connectionState = computed(() => serviceError.value || state.value.error || state.value.executor_reachable === false
    ? 'Link lost' : !state.value.connected ? 'Disconnected' : stale.value ? 'Link stale' : 'Connected');
  const connectionLabel = computed(() => {
    if (managedLink.value) {
      if (serviceError.value || state.value.executor_reachable === false) return 'IPC status unavailable';
      // Only the badge uses the idle limit. Keep the five-second alarm.
      const s = state.value;
      if (idleLink.value && !pickRoute?.value && s.link_display_down !== true && (s.link_display_down === false || s.wired_link_down === false) &&
          (s.feedback_idle_limit_s === 10 || (s.feedback_idle_limit_s == null && stationary.value)) &&
          age.value >= 5 && age.value < 10) return age.value > 5 ? 'AGV link: Late' : 'AGV link: OK';
      if (wiredLinkDown.value) return 'AGV link: Lost';
      return displayReport.value ? 'AGV link: OK' : 'AGV link: waiting for feedback';
    }
    return state.value.connected && age.value != null
      ? `${connectionState.value} · ${Math.round(age.value)} s` : connectionState.value;
  });
  const connectionDetail = computed(() => (managedLink.value ? connectionLabel.value : connectionState.value) + (state.value.connected
    ? age.value == null ? ' · no status report yet' : ` · last status report ${seconds(age.value)} s ago`
    : ''));
  const alarms = computed(() => [
    [managedLink.value ? state.value.executor_reachable && state.value.wired_link_down !== undefined && wiredLinkDown.value &&
      (connectionLabel.value === 'AGV link: Late' ? 'The AGV report is late. The IPC is trying again. Use the e-stop if necessary.' :
        'AGV link down. The IPC is trying again. Use the e-stop if necessary.') :
      stale.value && 'Link stale. The AGV may still be moving. Use its e-stop if needed. Check the radio before moving again.', 'failed'],
    [serviceError.value || blockText('error'), 'failed'],
    [state.value.connected && state.value.status?.fault_code && faultText(state.value.status) +
      '. Check the machine and consult the manual before moving.', 'failed'],
    [state.value.connected && state.value.status?.obstacle_stop === true &&
      'Obstacle on the track. The AGV waits. Stay clear. The AGV can move again.', 'serious'],
  ].filter(([text]) => text).map(([text, tone]) => ({ text, tone })));
  const operatorKeyReason = computed(() => operatorReadOnly?.value ? 'Select Sign in to use the controls.' : '');
  const connectionLocked = computed(() => operatorKeyReason.value || (busy.value ? pendingWait :
    state.value.connected ? 'Disconnect to change link settings.' : ''));
  const connectReason = computed(() => {
    if (!unmanagedLink.value) return closedLinkReason.value;
    if (state.value.bluetooth_block) return blockText('bluetooth_block');
    if (connectionLocked.value) return connectionLocked.value;
    if (state.value.executor_reachable === false) return executorDownReason.value;
    if (!capability.value) return serviceError.value || 'Waiting for the page service.';
    const routeError = radioRouteError(form.mode, form, capability.value.radio_profile);
    if (routeError) return routeError;
    if (form.mode === 'serial' || form.mode === 'wired') {
      if (!capability.value.serial_available) return 'Serial support is unavailable. Open AGV test in the serial app environment.';
      if (form.mode === 'wired' && !capability.value.wired_port) return 'Configure a wired port on the service.';
      if (form.mode === 'serial' && !form.port) return 'Select a serial port. If the list is empty, check the USB plug. Press Refresh ports.';
    } else if (!Number.isFinite(commandNumber(form.stations, 0, 255))) {
      return 'Enter a simulator station count from 0 to 255.';
    }
    return '';
  });
  const armConfirmationRemaining = computed(() => {
    const s = state.value;
    const remaining = Math.min(s.arm_confirmation_remaining_s ?? Infinity, s.module_attestation?.remaining_s ?? Infinity);
    return Number.isFinite(remaining) ? Math.max(0, remaining - sampleElapsed.value) : null;
  });
  const moduleAttestationExpired = computed(() => state.value.module_attestation_expired ||
    (!state.value.list_running && armConfirmationRemaining.value === 0));
  const armed = computed(() => {
    const s = state.value;
    if (!s.armed) return false;
    if (!s.executor_link) return armedHere.value;
    if (!s.connected || s.stale || s.executor_reachable === false || statusServiceError.value ||
        age.value == null || age.value < 0 || age.value >= (s.feedback_active_limit_s ?? 3)) return false;
    if (s.read_only_native_arm === true) return true;
    const leaseExpired = s.executor_health?.protocol !== 1 &&
      Number.isFinite(s.lease_remaining_s) && s.lease_remaining_s <= sampleElapsed.value;
    return !leaseExpired && !moduleAttestationExpired.value;
  });
  const executorReadOnlyReason = computed(() => state.value.executor_link &&
    (state.value.read_only_native_arm === true || state.value.executor_control_compatible === false)
    ? blockText('motion_block') || 'The IPC cannot give you a lease.' : '');
  const devHome = computed(() => {
    const s = state.value;
    if (s.dev_mode === true && s.position_lost && s.executor_reachable && !serviceError.value &&
        s.ipc_status_age_s + sampleElapsed.value < 3) return s.homing?.dev_home;
  });
  const homeOffer = computed(() => outcomes.get('stop')?.started == null && !outcomes.get('stop')?.stopId &&
    !state.value.executor_stop_delivery && !operatorReadOnly?.value && devHome.value?.offer);
  const positionAdvice = computed(() => homeOffer.value
    ? 'Check station 1 in AGV → Overview or on the IPC screen.'
    : 'Follow the steps for station 1 on the IPC screen.');
  const armReason = computed(() => {
    if (operatorKeyReason.value) return operatorKeyReason.value;
    if (state.value.bluetooth_block && !armed.value) return blockText('bluetooth_block');
    if (state.value.executor_link && serviceError.value) return serviceError.value;
    if (!armed.value && state.value.executor_reachable === false) return executorDownReason.value;
    if (!state.value.connected) return closedLinkReason.value;
    if (busy.value || resetPending) return pendingWait;
    if (armed.value) return executorReadOnlyReason.value;
    if (state.value.executor_link) {
      if (state.value.position_lost) return managedLink.value ? positionAdvice.value : REHOME;
      if (state.value.stop_unconfirmed || state.value.executor_stop?.confirmed === false) {
        return 'Stop unconfirmed. Press Unblock first.';
      }
      if (executorReadOnlyReason.value) return executorReadOnlyReason.value;
      if (state.value.executor_staff_stop_ready === false) {
        return blockText('motion_block') || 'The IPC cannot approve a Stop. Check the key for Stop approval on the IPC.';
      }
      if (state.value.job_gateway && !state.value.owner) return CHOOSE_OWNER;
      if (state.value.programme_motion_block && !state.value.calibration_awaiting_arm) return blockText('programme_motion_block');
      if (state.value.operator_check) return blockText('operator_check', state.value.operator_check.reason);
      if (state.value.recovery_required) return blockText('motion_block') || 'A previous operation needs a physical check. Complete Operator check before arming.';
      if (managedLink.value && freshReport.value?.paused === true &&
          (pausedTarget.value === null || state.value.owner && state.value.owner !== 'agv-page')) {
        return PAUSED_ARM;
      }
      if (supervisedRange.value) return manualFeedbackReason();
      return freshReport.value ? '' : staleReason();
    }
    return blockText('motion_block') || (stale.value ? staleReason() : '');
  });

  function setServiceError(error, portsOnly = false) {
    const previous = serviceError.value;
    if (portsOnly || !error) portsServiceError.value = error;
    if (!portsOnly) statusServiceError.value = error;
    if (serviceError.value === previous) return;
    if (isAgv.value) journal.value.events.push({ field: 'page_error', after: Boolean(serviceError.value),
      timestamp: isoNow(), text: serviceError.value ? 'Page lost contact with its service' : 'Page service recovered' });
  }

  function ingest(next) {
    if (!next.settings) return;
    const connection = connectionKeyFor(next);
    const data = journal.value;
    const cursor = data.cursors[connection] ?? { log: 0, events: 0 };
    const entries = next.log.filter(entry => entry.id > cursor.log);
    if (entries.length && entries[0].id > cursor.log + 1) data.log_gap = true;
    data.log.push(...entries.map(entry => ({ ...entry, connection })));
    if (entries.some(entry => entry.direction === 'RX' && entry.decode.error && entry.hex)) badFrameUntil = now() + 5000;
    const events = (next.events ?? []).filter(event => event.id > cursor.events);
    data.events.push(...events.map(event => ({ ...event, connection, text: eventText(event, next.status) })));
    data.cursors[connection] = { log: entries.at(-1)?.id ?? cursor.log, events: events.at(-1)?.id ?? cursor.events };
    data.transports[connection] = next.settings;
    if (next.link_quality) (data.link_quality ??= {})[connection] = next.link_quality;
    const newTx = new Set(entries.map(entry => entry.id));
    for (const [name, result] of [...(next.replaced ?? []), ...Object.entries(next.results)]) {
      const key = `${connection}/${result.tx_id}`;
      if (result.background || !result.tx_id || (!data.commands[key] && !newTx.has(result.tx_id))) continue;
      data.commands[key] = { ...data.commands[key], connection, name, timestamp: result.sent_at, ...result };
    }
  }

  // Only a request started on the current console can introduce a new one.
  // A delayed reply from before the restart must not switch the page back.
  function acceptsReply(next, instanceAtRequest) {
    const current = state.value.console_instance;
    return !retired && (next.console_instance === current || (next.console_instance && current === instanceAtRequest));
  }

  function apply(next, requestedAt) {
    const restarted = next.console_instance !== state.value.console_instance;
    if (!restarted && (next.connection_id < state.value.connection_id || next.sequence <= state.value.sequence)) return false;
    if (restarted) {
      if (report.value?.console_instance !== next.console_instance) report.value = null;
      if (capability.value && capability.value.console_instance !== next.console_instance) capability.value = next;
    }
    const changed = restarted || next.connection_id !== state.value.connection_id;
    if (changed || !next.connected || !next.armed) armedHere.value = false;
    if (changed && next.connected) {
      Object.assign(form, { mode: next.settings.mode, port: next.settings.port ?? '',
        address: next.settings.address ?? '', channel: next.settings.channel ?? '' });
    } else if (!next.connected && state.value.connected) {
      Object.assign(form, savedRadioFields(savedSettings.value, form.mode));
    }
    const wasStale = managedLink.value ? wiredLinkDown.value : stale.value;
    const fault = state.value.status?.fault_code;
    hasReportAge.value = Number.isFinite(next.status_age_s) && next.status_age_s >= 0;
    if (!changed && next.connected) {
      const elapsed = (requestedAt - snapshotRequestedAt) / 1000;
      if (next.status_time && next.status_time === state.value.status_time &&
          next.status_age_s != null && state.value.status_age_s != null) {
        next = { ...next, status_age_s: Math.max(next.status_age_s, state.value.status_age_s + elapsed) };
      }
      if (next.connection_age_s != null && state.value.connection_age_s != null) {
        next = { ...next, connection_age_s: Math.max(next.connection_age_s, state.value.connection_age_s + elapsed) };
      }
    }
    snapshotRequestedAt = requestedAt;
    clock.value = now();
    state.value = next;
    if (isAgv.value) ingest(next);
    if ((!wasStale && (managedLink.value ? wiredLinkDown.value : stale.value)) ||
        (next.status?.fault_code && fault !== next.status.fault_code)) playAlarm();
    for (const [id, item] of outcomes) {
      if (item.stopId) {
        // The first status can establish the connection and confirm Stop before the POST returns.
        if (next.stop_unconfirmed === false && [next.executor_stop, next.executor_stop_history].some(
          report => report?.stop_id === item.stopId && report.confirmed === true)) outcomes.delete(id);
      } else if (item.context && (item.context !== receiptContext(next) || next.stop_unconfirmed ||
          id === 'staff-stop' && technicianFault(next))) {
        outcomes.delete(id);
      } else if (changed && item.generation != null && (restarted || item.generation !== next.connection_id) && id !== 'connect') {
        outcomes.set(id, { direct: { text: connectionChanged, tone: 'failed' } });
      } else if (item.result) {
        const current = next.results[item.name];
        const matching = current?.tx_id === item.result.tx_id ? current :
          next.replaced?.find(([, old]) => old.tx_id === item.result.tx_id)?.[1];
        if (matching) item.result = matching;
      }
    }
    return true;
  }

  function changeTransport(mode) {
    Object.assign(form, { mode, ...savedRadioFields(savedSettings.value, mode) });
    pickPort();
  }

  function pickPort() {
    if (state.value.connected || form.mode !== 'serial') return;
    const listed = device => ports.value.some(port => port.device === device);
    if (listed(form.port)) return;
    const saved = savedSettings.value?.port?.device;
    const described = ports.value.filter(({ description }) => !/^\s*(?:n\/a)?\s*$/i.test(description ?? ''));
    form.port = listed(saved) ? saved : described.length === 1 ? described[0].device : '';
  }

  async function refreshPorts() {
    const requestedAt = now();
    const instance = state.value.console_instance;
    try {
      const next = await request('/api/agv?ports=1');
      if (!acceptsReply(next, instance)) return;
      if (!capability.value || next.console_instance !== capability.value.console_instance || next.sequence > capability.value.sequence) {
        if (!capability.value && !next.connected && next.wired_port) changeTransport('wired');
        capability.value = next;
        portError.value = next.port_error ? 'Ports could not be listed. Reseat the USB plug, then refresh ports.' : '';
        apply(next, requestedAt);
        pickPort();
      }
      setServiceError('', true);
    } catch (error) {
      setServiceError(requestError(error, state.value.connected), true);
    }
  }

  function feedback(id) {
    const item = outcomes.get(id);
    if (id === 'stop' && (state.value.executor_link || item?.stopId) && item?.started == null) {
      const report = state.value.executor_stop_delivery ?? state.value.executor_stop;
      if (item?.stopId && (report?.stop_id !== item.stopId || report.confirmed !== false))
        return { text: 'Stop is unconfirmed. Use the physical e-stops if necessary.', tone: 'failed' };
      if (!report && !state.value.stop_unconfirmed) return item?.direct ?? null;
      const receipt = report?.received ? 'Stop received' : 'Stop receipt unconfirmed';
      const halt = report?.halt_attempted ? 'IPC tried to stop motion' : 'No report of a Stop attempt';
      const outcome = report?.confirmed ? 'Stopped status confirmed' : 'Stop unconfirmed';
      return { text: [receipt, halt, outcome].join(' · '), tone: report?.confirmed ? 'done' : 'failed' };
    }
    if (!item) return null;
    if (item.result) return resultText(item.name, item.result, item.viaEsc, item.requested);
    if (item.started != null) {
      const elapsed = (clock.value - item.started) / 1000;
      return elapsed < 1 ? { text: 'Sending…', tone: 'running', pending: true } :
        { text: `Waiting for the AGV… ${Math.max(0, Math.ceil(item.timeout / 1000 - elapsed))} s`, tone: 'waiting', pending: true };
    }
    if (item.context && (item.context !== receiptContext(state.value) || state.value.stop_unconfirmed)) return null;
    if (item.requiresArmed && !armed.value) return null;
    return item.direct;
  }

  function receiptContext(state) {
    return JSON.stringify([haltRevision.value, state.console_instance, state.connection_id, state.connected, state.executor_reachable,
      state.executor_boot, state.executor_session, state.stop_generation, state.owner, state.armed,
      state.executor_stop?.boot, state.executor_stop?.stop_id, state.executor_stop?.generation,
      state.executor_stop?.confirmed, state.executor_stop?.stop_proof, state.executor_stop?.operator]);
  }

  function technicianFault(state) {
    return state.operator_check?.technician || Object.keys(state.evidence_faults ?? {}).length > 0;
  }

  async function post(body, id, viaEsc = false) {
    if (operatorReadOnly?.value && !(body.action === 'send' && body.command === 'stop')) return;
    const priority = urgent.has(body.command);
    const stop = body.command === 'stop';
    if ((!priority && busy.value) || (priority && !stop && outcomes.get(id)?.started != null)) return;
    if (priority) haltRevision.value++;
    if (!priority) busy.value = true;
    const stationStart = body.command === 'call_station';
    if (stationStart) stationStarting.value = true;
    const haltAtRequest = haltRevision.value;
    // An Arm refusal applies to the owner and Stop record at the time of the request.
    const armContext = body.action === 'arm' && body.armed ? receiptContext(state.value) : undefined;
    const generation = state.value.connection_id;
    const instance = state.value.console_instance;
    if ((state.value.executor_link || stop) && body.command !== 'query_status') {
      body = { ...body, request_id: crypto.randomUUID(), review_cursor: state.value.review_cursor };
      if (body.armed === true || body.command === 'call_station' ||
          ['claim_owner', 'low_battery_override', 'staff_stop', 'wired_speed', 'take_back_control', 'reset_ack', 'clear_stop'].includes(body.action)) {
        body = { executor_boot: state.value.executor_boot, executor_session: state.value.executor_session,
          stop_generation: state.value.stop_generation, executor_owner: state.value.owner ?? null, ...body };
      }
    }
    const timeout = priority ? 4000 : ['wired_speed', 'reset_ack'].includes(body.action) ? 20000 : 8000;
    const pending = reactive({ name: body.command, generation, started: now(), timeout, viaEsc });
    if (stop) pending.stopId = body.request_id;
    latest.value = id;
    outcomes.set(id, pending);
    try {
      const next = await request('/api/agv', { connection_id: generation, ...body }, timeout, stop);
      if (stop && outcomes.get(id) !== pending) return;
      const applied = acceptsReply(next, instance) && apply(next, pending.started);
      const current = state.value;
      if (retired || outcomes.get(id) !== pending) return;
      if (next.console_instance !== current.console_instance || next.connection_id !== current.connection_id ||
          (!['connect', 'reconnect_stop'].includes(body.action) && generation !== current.connection_id)) {
        outcomes.set(id, { stopId: pending.stopId, direct: { text: connectionChanged, tone: 'failed' } });
        return;
      }
      if (stop && next.executor_link) {
        pending.started = null;
      } else if (next.executor_link && body.command === 'call_station') {
        outcomes.delete(id);
      } else if (body.command && body.action !== 'wired_speed') {
        const name = next.urgent_command ?? body.command;
        const sent = next.results[name];
        const observed = current.results[name];
        const result = sent?.tx_id === observed?.tx_id ? observed :
          current.replaced?.find(([, old]) => old.tx_id === sent?.tx_id)?.[1] ?? sent;
        if (!result) throw new Error('Missing command outcome');
        outcomes.set(id, { name, requested: body.command, generation, result, viaEsc });
        const entry = journal.value.commands[`${connectionKeyFor(next)}/${result.tx_id}`];
        if (priority && entry) {
          entry.requested_commands = [...new Set([...(entry.requested_commands ?? []), body.command])];
          persistJournal();
        }
      } else {
        if (body.action === 'connect' && current.connected) {
          const { mode, port } = current.settings;
          savedSettings.value = { mode, port: port ? { device: port,
            description: ports.value.find(item => item.device === port)?.description ?? '' } : null,
          ...rememberRadioOverrides(body, current.settings) };
          save(connectionKey, savedSettings.value);
        }
        if (body.action === 'arm') armedHere.value = Boolean(body.armed && current.armed && next.armed);
        const text = {
          connect: current.connected ? 'Connection opened.' :
            'The link closed. Inspect the connection before trying again.',
          reconnect_stop: current.stop_unconfirmed ? 'Checking for fresh Stop confirmation.' : 'Stop confirmed.',
          disconnect: current.connected ? 'The link changed. Inspect the connection.' : 'Disconnected.',
          arm: state.value.armed !== false && !freshReport.value ? 'Arm state unknown' : armed.value ? (next.executor_link && next.motion_block ? 'Armed. Check the lock before a move.' : 'Armed. Stay clear.') : 'Disarmed.',
          silence: current.silent ? 'Silent link simulation on.' : 'Silent link simulation off.',
          claim_owner: 'Job ownership updated.',
          take_back_control: 'Control taken back. Select a job owner when ready.',
          reset_ack: 'Quiet check complete. Arm before calling a station.',
          clear_stop: 'The IPC cleared the Stop latch.',
          staff_stop: 'Stop confirmed by staff.',
          low_battery_override: current.low_battery_override_remaining_s ? 'Low-battery override enabled.' : 'Low-battery override cleared.',
        };
        const tone = body.action === 'reconnect_stop' && current.stop_unconfirmed ? 'waiting' : 'done';
        if (body.action === 'wired_speed') {
          const speed = next.operator_action?.speed_m_h;
          if (!Number.isInteger(speed)) throw new Error('Missing wired speed read-back');
          text.wired_speed = (body.command === 'set_speed' ? 'Read-back verified · ' : 'Set speed · ') + speed + ' m/h';
        }
        if (['claim_owner', 'arm', 'staff_stop', 'wired_speed', 'take_back_control', 'reset_ack', 'clear_stop'].includes(body.action)) {
          const context = receiptContext(next);
          const receipt = next.executor_stop;
          const matchesStaffed = body.action !== 'staff_stop' ||
            !technicianFault(current) && receipt?.confirmed === true &&
            receipt.stop_proof === 'staffed' && receipt.operator === 'Dev console' &&
            receipt.boot === body.executor_boot && receipt.stop_id === body.stop_id &&
            receipt.generation === body.ticket_generation && next.stop_generation === body.stop_generation;
          if (haltAtRequest !== haltRevision.value || context !== receiptContext(current) ||
              current.stop_unconfirmed || !matchesStaffed ||
              (body.action === 'clear_stop' && current.executor_stop) ||
              (body.action === 'reset_ack' && current.ack_attribution_lost !== false)) {
            outcomes.delete(id);
            return;
          }
          const requiresArmed = body.action === 'arm' && body.armed === true && armed.value;
          outcomes.set(id, { context, requiresArmed, direct: { text: text[body.action], tone } });
        } else {
          outcomes.set(id, { direct: { text: text[body.action], tone } });
        }
      }
      if (!applied) lastPoll = -Infinity;
      return true;
    } catch (error) {
      if (stop && outcomes.get(id) !== pending) return;
      const action = body.command === 'call_station' ? `Call to station ${body.value}` :
        body.command ?
        (commands.value.get(body.command)?.label ?? body.command) : ({
          arm: body.armed ? 'Arm' : 'Disarm', connect: 'Connect', disconnect: 'Disconnect',
          reconnect_stop: 'Reconnect to confirm Stop',
          silence: 'Change link simulation', claim_owner: 'Change job owner', low_battery_override: 'Low-battery override',
          take_back_control: 'Take back control',
          reset_ack: 'Reset AGV link',
          clear_stop: 'Clear Stop',
          staff_stop: 'Confirm observed Stop',
        })[body.action] ?? 'AGV action';
      const text = refused(action, error, requestError(error, state.value.connected));
      if (!error.status || error.status === 403) setServiceError(text);
      const stopId = body.action === 'staff_stop' ? body.stop_id : pending.stopId;
      if (outcomes.get(id) === pending) outcomes.set(id, { stopId, context: armContext, direct: { text, tone: 'failed' } });
      journal.value.log.push({ timestamp: isoNow(), direction: 'Page', hex: '', decode: { error: error.message } });
      lastPoll = -Infinity;
    } finally {
      if (stationStart) stationStarting.value = false;
      if (!priority) busy.value = false;
    }
  }

  function commandReason(name, value) {
    if (name === 'stop') return '';
    if (operatorKeyReason.value) return operatorKeyReason.value;
    if (name === 'call_station' && state.value.halt_pending) return 'Wait for the AGV Stop to finish.';
    if (name === 'resume') return 'Use Call station N for supervised wired travel.';
    if (name === 'set_speed' && (!state.value.executor_link || !state.value.executor_health?.wired_speed_cap_m_h)) {
      return 'This link cannot set the speed. Check the IPC link in Connection.';
    }
    if (name === 'call_station' && freshReport.value?.command_stop === true) return DEVICE_STOP;
    if (state.value.executor_link) {
      if (state.value.executor_reachable === false) return executorDownReason.value;
      if (['read_speed', 'set_speed'].includes(name) && state.value.executor_health?.wired_speed_cap_m_h) {
        const s = state.value;
        if (!s.connected || age.value == null || age.value >= (s.feedback_active_limit_s ?? 3) || !freshReport.value) {
          return 'Wait for a new AGV report. Check the cable if the report is late.';
        }
        if (s.stop_unconfirmed || s.executor_stop?.confirmed === false) {
          return 'Finish the pending Stop first.';
        }
        if (busy.value) return pendingWait;
        if (s.recipe_active || s.programme_motion_block || ['accepted', 'running', 'waiting'].includes(s.executor_job?.state)) {
          return 'Wait for the active job or recipe to finish.';
        }
        if (name === 'read_speed') return '';
        if (!Number.isInteger(value) || value < 500 || value > s.executor_health.wired_speed_cap_m_h) {
          return `Enter a whole number from 500 to ${s.executor_health.wired_speed_cap_m_h} m/h.`;
        }
        if (s.owner !== 'agv-page') return 'The AGV page needs control. Press Select AGV page.';
        if (s.module_arm_enrolled === false) return 'Select Sign in before you change the speed.';
        if (s.recovery_required || s.operator_check || s.manual_visit || s.raw_review_pending) {
          return 'Finish the pending review before setting speed.';
        }
        const report = freshReport.value;
        if (s.armed || s.arming || report.stopped !== true || report.actual_speed_m_h !== 0) {
          return 'Disarm and verify the AGV is stopped before setting speed.';
        }
        if (report.command_stop === true) return DEVICE_STOP;
        if (report.fault_code !== 0 || report.obstacle_stop !== false) return faultReason(report);
        return '';
      }
      if (!['query_status', 'call_station'].includes(name)) return 'The IPC does not support this control. Check Connection.';
      if (name === 'call_station') {
        if (state.value.job_gateway && state.value.armed_for !== 'agv-page') {
          if (state.value.stop_unconfirmed || state.value.executor_stop?.confirmed === false) return 'Stop unconfirmed. Check the Stop record.';
          if (freshReport.value?.paused && !freshReport.value.station_arrival) {
            return pauseAdvice({ state: state.value, freshReport: freshReport.value, serviceError: serviceError.value });
          }
          if (state.value.armed_for) return `Armed for ${ownerLabel(state.value.armed_for)}. Check that the AGV has stopped. Press Disarm.`;
          if (state.value.owner === 'dev-console-robot' && state.value.dev_mode !== true) return 'The Dev console has robot control. Press Release robot control.';
          const select = state.value.owner === 'agv-page' || state.value.dev_mode === true ? '' : 'Press Select AGV page. ';
          return `The AGV is disarmed. ${select}Check that the AGV has stopped. Switch on Arm.`;
        }
        if (manualTravel.value && !state.value.executor_health.manual_travel_unlimited &&
            Date.now() / 1000 >= state.value.executor_health.manual_travel_until) {
          const when = new Date(state.value.executor_health.manual_travel_until * 1000).toLocaleTimeString();
          return `Manual travel ended at ${when} (local time). Check the travel period on the IPC.`;
        }
        if (state.value.programme_motion_block) return blockText('programme_motion_block');
        if (state.value.stop_unconfirmed || state.value.executor_stop?.confirmed === false) {
          return 'Stop unconfirmed. Press Unblock first.';
        }
        if (executorReadOnlyReason.value) return executorReadOnlyReason.value;
        const visit = state.value.manual_visit;
        if (visit && (visit.station !== value || visit.result?.outcome)) {
          return 'Review the previous station visit before starting another.';
        }
      }
    }
    if (!state.value.connected) return closedLinkReason.value;
    if (name === 'pause' && freshReport.value?.mode === 0) return pauseStationOnly;
    if (urgent.has(name)) return '';
    if (busy.value) return pendingWait;
    if (state.value.recipe_active) return 'The recipe is checking AGV status. Follow Current operation on Pick/place.';
    if (reads.has(name)) return '';
    if (state.value.motion_block) return blockText('motion_block');
    if (stale.value || !freshReport.value) return staleReason();
    if (state.value.executor_link && serviceError.value) return serviceError.value;
    if (!armed.value) return 'The AGV is disarmed. Check that the AGV has stopped. Switch on Arm.';
    const { mode, fault_code: fault, obstacle_stop: obstacle } = freshReport.value;
    if (![0, 2].includes(mode)) return 'Select standard or station-call mode in the XBOT app first.';
    if (fault || obstacle) return faultReason(freshReport.value);
    if (name === 'call_station') {
      if (mode !== 2) return stationCallRequired;
      if (managedLink.value && freshReport.value.paused === true) {
        const target = pausedTarget.value;
        if (target == null) return 'Wait for fresh stopped, paused feedback for the remembered target.';
        if (value !== target) return `Paused on the way to station ${target}. Call ${target} first.`;
        if (value === freshReport.value.current_station && freshReport.value.station_arrival !== true) {
          return 'AGV is off its remembered target marker. Re-home the AGV before calling that station.';
        }
      }
      const manualReason = manualTravel.value && manualFeedbackReason();
      if (manualReason) return manualReason;
      const maximum = maximumStation.value;
      if (!maximum || !Number.isInteger(value) || value < 1 || value > maximum) {
        const range = learnedRange(freshReport.value?.max_stations);
        return range ? `${range} ${teachStations}` : 'The learned range is unknown. Press Query status.';
      }
    }
    return '';
  }

  function send(name, id = name, value = null, viaEsc = false, attestation = null) {
    if (name === 'set_speed') return;
    const why = commandReason(name, value);
    if (!why) {
      if (name === 'call_station' && manualTravel.value && !attestation) return;
      const body = { action: 'send', command: name, value };
      if (name === 'call_station' && id === 'resume') body.resume = true;
      if (state.value.executor_link && name === 'read_speed') body.action = 'wired_speed';
      if (attestation) body.attestation = attestation;
      if (commands.value.get(name)?.motion) body.stop_generation = state.value.stop_generation;
      return post(body, id, viaEsc);
    }
  }

  function escape(event) {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    if (!event.repeat) void send('stop', 'stop', null, true);
  }

  function playAlarm() {
    if (!sound.value || !audio || audio.state !== 'running') return;
    const oscillator = audio.createOscillator();
    const gain = audio.createGain();
    gain.gain.value = .08;
    oscillator.frequency.value = 620;
    oscillator.connect(gain).connect(audio.destination);
    oscillator.start();
    oscillator.stop(audio.currentTime + .18);
  }

  function setSound(checked) {
    sound.value = checked;
    if (!checked || !window.AudioContext) return;
    audio ??= new AudioContext();
    void audio.resume().catch(() => {});
  }

  async function refresh() {
    if (fetching || clock.value - lastPoll < 500) return;
    fetching = true;
    lastPoll = clock.value;
    const requestedAt = now();
    const instance = state.value.console_instance;
    try {
      const next = await request('/api/agv?cached=1', null, 3000);
      if (!acceptsReply(next, instance)) return;
      if (apply(next, requestedAt)) setServiceError('');
      if (!retired && isAgv.value && firstAgvRead) {
        firstAgvRead = false;
        if (!state.value.executor_link && state.value.connected && state.value.armed && !armedHere.value) {
          resetPending = true;
          try {
            await post({ action: 'arm', armed: false }, 'armed');
          } finally {
            resetPending = false;
          }
        }
      }
    } catch (error) {
      setServiceError(requestError(error, state.value.connected));
    } finally {
      fetching = false;
    }
  }

  async function refreshState() {
    if (statePoll || clock.value - lastStatePoll < 990) return;
    statePoll = true;
    lastStatePoll = clock.value;
    const requestedAt = now();
    try {
      const response = await request('/api/state', null, 3000);
      if (state.value.console_instance && response.agv?.console_instance !== state.value.console_instance) return;
      const previous = report.value;
      if (!retired && response.agv && (!previous || response.agv.connection_id >= previous.connection_id &&
          response.agv.sequence >= previous.sequence)) {
        const variables = new Map(response.variables.map(item => {
          const prior = previous?.variables.get(item.id);
          // A faster reply must not make an already expired sample appear fresh again.
          if (item.age_ms != null && prior?.age_ms != null && item.read_at != null && item.read_at === prior.read_at &&
              item.source === prior.source && item.source_at === prior.source_at && item.row_id === prior.row_id &&
              item.model_sha256 === prior.model_sha256 &&
              (!item.id.startsWith('agv.') || response.agv.connection_id === previous.connection_id)) {
            item = { ...item, age_ms: Math.max(item.age_ms, prior.age_ms + requestedAt - previous.requestedAt) };
          }
          return [item.id, item];
        }));
        clock.value = now();
        report.value = { ...response.agv, line_link: response.line_link, requestedAt, variables };
      }
      stateError.value = '';
    } catch (error) {
      stateError.value = requestError(error, state.value.connected);
    } finally {
      statePoll = false;
    }
  }

  function persistSession() {
    if (!save(sessionKey, session.value)) recordNote.value = 'Browser storage is unavailable. Download the record before leaving.';
  }

  function persistJournal() {
    if (!isAgv.value && !Object.keys(journal.value.cursors).length) return;
    const stored = load(journalKey, null);
    const storedSession = load(sessionKey, null);
    if (storedSession && storedSession.started_at !== session.value.started_at) return;
    if (stored?.started_at === session.value.started_at) journal.value = mergeJournal(stored.journal, journal.value);
    if (!save(journalKey, { started_at: session.value.started_at, journal: journal.value })) {
      recordNote.value = 'The full log could not be saved. Download JSON before leaving.';
    }
  }

  function storageChanged(event) {
    if (event.key === sessionKey && event.newValue) {
      const previous = session.value.started_at;
      session.value = load(sessionKey, session.value);
      if (session.value.started_at !== previous) journal.value = emptyJournal();
    }
    if (event.key === journalKey && event.newValue) {
      const stored = load(journalKey, null);
      if (stored?.started_at === session.value.started_at) journal.value = mergeJournal(stored.journal, journal.value);
    }
  }

  function newRecord() {
    session.value = newSession();
    journal.value = emptyJournal();
    if (state.value.settings) {
      const connection = connectionKeyFor(state.value);
      journal.value.cursors[connection] = { log: state.value.log.at(-1)?.id ?? 0, events: state.value.events?.at(-1)?.id ?? 0 };
      if (state.value.connected) {
        journal.value.transports[connection] = state.value.settings;
        journal.value.link_quality[connection] = state.value.link_quality;
      }
    }
    sound.value = false;
    recordNote.value = 'New test session started.';
    persistSession();
    persistJournal();
  }

  const livePose = shallowRef(null);
  let nextPose = 0, expiry;
  async function readPose() {
    const start = now(), next = Math.max(start + 150, nextPose + 300);
    nextPose = Infinity;
    const { pose } = await request('/api/robot-joints', null, 800).catch(() => ({}));
    const left = start + pose?.valid_for_ms - now();
    clearTimeout(expiry);
    livePose.value = left > 0 ? pose.joints_rad : null;
    if (livePose.value) expiry = setTimeout(() => livePose.value = null, left);
    nextPose = next;
  }
  function tick() {
    clock.value = now();
    if (pickRoute?.value && !document.hidden && clock.value >= nextPose) void readPose();
    void refresh();
    void refreshState();
  }

  let timer;
  onMounted(() => {
    window.addEventListener('keydown', escape, true);
    window.addEventListener('pagehide', persistJournal);
    window.addEventListener('storage', storageChanged);
    void refresh();
    void refreshState();
    if (isAgv.value) void refreshPorts();
    window.addEventListener('pageshow', tick);
    document.addEventListener('visibilitychange', tick);
    timer = setInterval(tick, 200);
  });
  onUnmounted(() => {
    retired = true;
    clearInterval(timer);
    window.removeEventListener('pageshow', tick);
    document.removeEventListener('visibilitychange', tick);
    window.removeEventListener('keydown', escape, true);
    window.removeEventListener('pagehide', persistJournal);
    window.removeEventListener('storage', storageChanged);
    void audio?.close().catch(() => {});
  });

  function enterAgv() {
    if (!capability.value) void refreshPorts();
    lastPoll = -Infinity;
    void refresh();
  }

  function variableInfo(id) {
    if (!report.value || (id.startsWith('agv.') && report.value.connection_id !== state.value.connection_id)) return null;
    const item = report.value.variables.get(id);
    if (!item || item.age_ms == null) return item;
    const age_ms = item.age_ms + Math.max(0, clock.value - report.value.requestedAt);
    if (item.freshness.kind === 'max_age_ms' && age_ms >= item.freshness.max_age_ms) {
      return { ...item, age_ms, quality: 'stale', value: null };
    }
    return { ...item, age_ms };
  }

  // Changes with each new Stop. A button with this key is replaced, so a started press cannot confirm the new Stop.
  const stopKey = computed(() => [state.value.executor_boot, state.value.executor_session, state.value.stop_generation, state.value.staff_stop_ticket?.stop_id].join('/'));
  return reactive({
    livePose,
    stopKey,
    state, capability, form, commands, ports, age, sampleElapsed, stale, freshReport, recoveryReport, displayReport, managedLink, unmanagedLink, connectionState, connectionLabel, connectionDetail, alarms,
    stationStarting,
    unconfirmedStopId: computed(() => outcomes.get('stop')?.stopId),
    stopStarting: computed(() => outcomes.get('stop')?.started != null),
    connectionLocked, connectReason, armed, armReason, devHome, homeOffer, positionAdvice, idleWait, armConfirmationRemaining, moduleAttestationExpired,
    pausedTarget, executorDownReason, busy, haltRevision, stateError, portError, operatorReadOnly, operatorKeyReason,
    manualTravel, isolatedTrack, supervisedRange, maximumStation, lowBatteryRemaining, variableInfo,
    lineLink: computed(() => report.value?.line_link),
    variables: computed(() => [...(report.value?.variables.values() ?? [])]),
    variable: name => variableInfo('agv.' + name)?.value ?? null,
    session, journal, recordNote, sound, serviceError,
    currentFeedbackId: latest,
    currentFeedback: computed(() => {
      const outcome = feedback(latest.value);
      return latest.value === 'connect' && state.value.connected && outcome?.tone === 'done' ? null : outcome;
    }),
    frameError: computed(() => clock.value < badFrameUntil ? badFrame : ''),
    refreshPorts, changeTransport, blockText, commandReason, send, post, feedback, setSound,
    enterAgv, persistSession, persistJournal, newRecord,
    showOutcome(id, outcome, select) {
      if (select) latest.value = id;
      outcomes.set(id, { direct: outcome });
    },
    retireOutcome(id) {
      if (['running', 'waiting'].includes(outcomes.get(id)?.direct?.tone)) outcomes.delete(id);
    },
  });
}
