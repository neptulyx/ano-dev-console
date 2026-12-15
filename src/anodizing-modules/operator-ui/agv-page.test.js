// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { h, nextTick, ref } from 'vue';
import OpenVue from 'openvue/config';
import ConfirmationService from 'openvue/confirmationservice';
import ToastService from 'openvue/toastservice';
import StopBar from './StopBar.vue';
import AgvPage from './AgvPage.vue';
import { useAgv } from './useAgv.js';
import { connectionKey, exportRecord, journalKey, markdown, newSession, sessionKey } from '../app/anodizing_web/web/agv-record.mjs';

const stamp = '2026-11-20T08:00:00.000Z';
const settings = { mode: 'simulator', address: '42 19', channel: '0D' };
const status = {
  mode: 2, max_stations: 3, stopped: true, actual_speed_m_h: 0,
  current_station: 1, target_station: 1, fault_code: 0, obstacle_stop: false,
};
let app;

async function open(respond = () => ({}), simulation = 'on', readState = () => ({ variables: [] })) {
  let agv, sequence = 0;
  document.head.innerHTML = '<meta name="module-token" content="fixture">' +
    `<meta name="module-simulation" content="${simulation}">`;
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('fetch', vi.fn(async (path, options) => {
    const body = options.body && JSON.parse(options.body);
    const response = path === '/api/state' ? readState() : {
      sequence: ++sequence, connected: true, connection_id: 2, stop_generation: 7,
      status, status_age_s: .1, settings, armed: false, log: [], results: {},
      commands: [
        { name: 'query_status', motion: false, label: 'Query status' },
        { name: 'set_speed', motion: true, label: 'Set speed' },
        { name: 'call_station', motion: true, label: 'Call station' },
      ],
      ...await respond(body, path),
    };
    return { ok: !response.error, status: response.error ? 400 : 200, json: async () => response };
  }));
  app = mount({
    setup() {
      agv = useAgv(ref(true));
      return () => h('div', [h(StopBar, { agv, agvPage: true, showOwnership: true }), h(AgvPage, { agv })]);
    },
  }, { attachTo: document.body, global: { plugins: [OpenVue, ConfirmationService, ToastService] } });
  await flushPromises();
  return agv;
}

afterEach(() => {
  app?.unmount();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  localStorage.clear();
});

it('keeps the stop badge concise while retaining report and transport details', async () => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  await open(() => ({ status_age_s: 2.1, executor_link: true }));
  const badge = app.get('#agv-link');
  expect(badge.text()).toBe('Connected · 2 s');
  expect(badge.attributes('aria-label')).toContain('last status report 2.1 s ago');
  expect(app.find('.pause-notice').exists()).toBe(false);
  expect(app.get('#agv-pause-why').text()).toBeTruthy();
});

it('shows the IPC power block when the UR10e dashboard is disconnected', async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  const block = 'The UR10e dashboard does not respond.';
  let urState = { reachable: false, block };
  const urRequests = () => fetch.mock.calls.filter(([path]) => path === '/api/ur-power');
  await open((body, path) => path === '/api/ur-power' ? urState : {});
  expect(urRequests()).toHaveLength(0);

  await app.get('[data-ui="agv.tabs.details"]').trigger('click');
  await flushPromises();
  const panel = app.find('[data-ui="agv.ur.status.panel"]');
  expect(panel.isVisible()).toBe(true);
  expect(panel.text()).toContain('Disconnected');
  expect(panel.text()).toContain(block);
  const [[, options]] = urRequests();
  expect(options.method ?? 'GET').toBe('GET');
  expect(options.body).toBeUndefined();

  urState = { reachable: true, mode: 'IDLE', program_state: 'STOPPED', block: '' };
  await vi.advanceTimersByTimeAsync(1500);
  expect(panel.text()).toContain('Connected');
  expect(panel.text()).not.toContain(block);

  await app.get('[data-ui="agv.bluetooth.wiredtab"]').trigger('click');
  await vi.advanceTimersByTimeAsync(1500);
  expect(urRequests()).toHaveLength(2);
});

it.each([
  [true, 'AGV link: connected'],
  [false, 'AGV link down: retrying (IPC)'],
])('shows only the read-only IPC wire status in the controls and Connection tab', async (connected, label) => {
  await open(() => ({ executor_link: true, executor_reachable: true,
    executor_health: { wired_link_managed: true }, connected,
    stop_unconfirmed: !connected, status: connected ? status : null }), 'off');
  await app.get('[data-ui="agv.tabs.connection"]').trigger('click');
  expect(app.get('#agv-link').text()).toBe(label);
  expect(app.get('[data-ui="agv.link.panel"]').text()).toContain(label);
  expect(app.find('[data-ui="agv.link.connect"]').exists()).toBe(false);
  expect(app.find('[data-ui="agv.link.disconnect"]').exists()).toBe(false);
  expect(app.find('[data-ui="agv.link.transport"]').exists()).toBe(false);
  expect(app.get('[data-ui="agv.stop"]').isVisible()).toBe(true);
});

it('uses the IPC link alarm with hysteresis while keeping stale feedback unavailable', async () => {
  let linkDown = false;
  let stale = true;
  const agv = await open(() => ({ executor_link: true, executor_reachable: true,
    executor_health: { wired_link_managed: true }, wired_link_down: linkDown, stale }), 'off');
  const badge = app.get('#agv-link');
  expect(badge.text()).toMatch(/waiting.*feedback/i);
  expect(app.get('#agv-alarms').text()).not.toMatch(/Link stale|link down/i);
  expect(agv.freshReport).toBeNull();

  linkDown = true;
  await agv.refreshPorts();
  expect(badge.text()).toBe('AGV link down: retrying (IPC)');

  stale = false;
  await agv.refreshPorts();
  expect(badge.text()).toBe('AGV link down: retrying (IPC)');

  linkDown = false;
  await agv.refreshPorts();
  expect(badge.text()).toBe('AGV link: connected');
});

it('debounces the idle link badge and Fault without making expired feedback eligible for control', async () => {
  vi.useFakeTimers({ toFake: ['performance', 'setInterval', 'clearInterval'] });
  const agv = await open(() => ({ executor_link: true, executor_reachable: true,
    executor_health: { wired_link_managed: true, simulated: false }, wired_link_down: false,
    status_time: stamp, status_age_s: 2.9, status: { ...status, paused: true } }), 'off');
  const badge = app.get('#agv-link');
  expect(badge.text()).toBe('AGV link: connected');
  expect(badge.classes()).toContain('p-tag-success');
  expect(app.text()).toContain('No fault');

  await vi.advanceTimersByTimeAsync(200);
  expect(agv.stale).toBe(true);
  expect(agv.freshReport).toBeNull();
  expect(agv.armReason).toMatch(/last status reading/);
  expect(agv.commandReason('call_station', 2)).toMatch(/last status reading/);
  expect(badge.text()).toBe('AGV link: connected');
  expect(badge.classes()).toContain('p-tag-success');
  expect(app.text()).toContain('No fault');

  await vi.advanceTimersByTimeAsync(2000);
  expect(badge.text()).toBe('AGV link down: retrying (IPC)');
  expect(app.text()).not.toContain('No fault');
});

it.each([
  { armed: true },
  { arming: true },
  { executor_job: { state: 'running' } },
  { recipe_active: true },
  { status: { ...status, stopped: false, actual_speed_m_h: 500 } },
])('keeps the 3 s feedback warning when movement is possible (%j)', async extra => {
  vi.useFakeTimers({ toFake: ['performance', 'setInterval', 'clearInterval'] });
  const agv = await open(() => ({ executor_link: true, executor_reachable: true,
    executor_health: { wired_link_managed: true, simulated: false }, wired_link_down: false,
    status_time: stamp, status_age_s: 2.9, ...extra }), 'off');
  await vi.advanceTimersByTimeAsync(200);
  expect(agv.freshReport).toBeNull();
  expect(app.get('#agv-link').text()).toBe('AGV link: waiting for feedback');
  expect(app.text()).not.toContain('No fault');
});

it('requires an in-page confirmation for the current staffed Stop ticket', async () => {
  let generation = 7;
  let ticket = 'staff-ticket-1';
  const calls = [];
  const agv = await open(body => {
    if (body) calls.push(body);
    return { executor_link: true, executor_reachable: true, executor_boot: 'ipc-boot',
      executor_session: 'page-session', stop_generation: generation, stop_unconfirmed: true,
      staff_stop_available: true, staff_stop_ticket: { stop_id: ticket, generation },
      executor_stop: { stop_id: ticket, confirmed: false },
      operator_check: { reason: 'Verify physical location.' } };
  }, 'off');
  const card = app.get('[data-ui="agv.check.panel"]');
  expect(card.get('[data-ui="agv.stop.staff"]').text()).toBe('I see the AGV is stopped');
  expect(card.get('[data-ui="agv.check.unsure"]').isVisible()).toBe(true);
  expect(app.findAll('[data-ui="agv.stop.staff"]')).toHaveLength(1);
  await card.get('[data-ui="agv.stop.staff"]').trigger('click');
  expect(calls).toEqual([]);
  generation++;
  ticket = 'staff-ticket-2';
  await agv.refreshPorts();
  expect(app.find('[data-ui="agv.stop.staff.confirm"]').exists()).toBe(false);
  await card.get('[data-ui="agv.stop.staff"]').trigger('click');
  await card.get('[data-ui="agv.stop.staff.confirm"]').trigger('click');
  await flushPromises();
  expect(calls).toEqual([expect.objectContaining({ action: 'staff_stop', stop_id: 'staff-ticket-2',
    confirmed: true, ticket_generation: 8, executor_boot: 'ipc-boot', stop_generation: 8 })]);
});

it('clears ownership, Arm and staffed Stop successes when a newer Stop is pending', async () => {
  let owner = null, armed = false, stop = null, generation = 7;
  const agv = await open(body => {
    if (body?.action === 'claim_owner') owner = body.owner;
    if (body?.action === 'arm') armed = body.armed;
    if (body?.action === 'staff_stop') stop = { ...stop, confirmed: true, stop_proof: 'staffed' };
    return { executor_link: true, executor_reachable: true, executor_boot: 'ipc-boot',
      executor_session: 'page-session', stop_generation: generation, job_gateway: true, owner, armed,
      stop_unconfirmed: stop?.confirmed === false, executor_stop: stop,
      staff_stop_available: true, staff_stop_ticket: stop && { stop_id: stop.stop_id, generation },
      operator_check: stop ? { reason: 'Verify physical location.' } : null };
  }, 'off');
  await app.get('[data-ui="agv.owner.manual"]').trigger('click');
  await flushPromises();
  expect(app.text()).toContain('Job ownership updated.');
  app.get('#agv-armed').element.click();
  await flushPromises();
  expect(app.text()).toContain('Armed. Movement controls are enabled.');

  armed = false;
  stop = { stop_id: 'staff-ticket-1', confirmed: false };
  generation++;
  await agv.refreshPorts();
  await flushPromises();
  await app.get('[data-ui="agv.stop.staff"]').trigger('click');
  await app.get('[data-ui="agv.stop.staff.confirm"]').trigger('click');
  await flushPromises();
  expect(app.text()).toContain('Staff confirmed the last Stop.');

  owner = null;
  stop = { stop_id: 'staff-ticket-2', confirmed: false };
  generation++;
  await agv.refreshPorts();
  await flushPromises();
  expect(app.text()).toContain('Stop unconfirmed');
  expect(app.text()).not.toMatch(/Stop confirmed by staff|Staff confirmed the last Stop|Job ownership updated|Armed\. Movement controls are enabled/);
});

it('explains a confirmed Stop latch only after recovery is clear', async () => {
  let checking = false;
  const agv = await open(() => ({ executor_link: true, executor_reachable: true,
    executor_health: { wired_link_managed: true }, executor_stop: { confirmed: true },
    recovery_required: checking }), 'off');
  expect(app.get('[aria-label="AGV controls"]').text()).toContain('Stop cleared. Arm to continue.');
  checking = true;
  await agv.refreshPorts();
  expect(app.get('[aria-label="AGV controls"]').text()).not.toContain('Arm to continue.');
});

it('guides the operator to Arm and call the station after a confirmed Stop at the target', async () => {
  await open(() => ({ executor_link: true, executor_reachable: true,
    executor_health: { wired_link_managed: true }, executor_stop: { confirmed: true },
    status: { ...status, paused: true, station_arrival: true, current_station: 1, target_station: 1 } }), 'off');
  const controls = app.get('[aria-label="AGV controls"]');
  expect(controls.text()).toContain('Stop cleared. Arm to continue.');
  expect(controls.text()).toContain('Arm, then call station');
});

it('explains off-marker recovery in the AGV controls before suggesting Arm', async () => {
  await open(() => ({ executor_link: true, executor_reachable: true,
    executor_health: { wired_link_managed: true }, executor_stop: { confirmed: true },
    status: { ...status, paused: true, station_arrival: false } }), 'off');
  const controls = app.get('[aria-label="AGV controls"]').text();
  expect(controls).toContain('AGV paused off a marker.');
  expect(controls).toContain('Re-home');
});

it.each([
  { stop_unconfirmed: true, executor_stop: { confirmed: false } },
  { executor_job: { state: 'running' } },
  { recovery_required: true },
  { operator_check: { reason: 'Verify the physical location.' } },
])('keeps unresolved work ahead of off-marker guidance in the console (%j)', async pending => {
  let current = pending;
  const agv = await open(() => ({ executor_link: true, executor_reachable: true,
    executor_health: { wired_link_managed: true }, executor_stop: { confirmed: true },
    status: { ...status, paused: true, station_arrival: false }, ...current }), 'off');
  const controls = app.get('[aria-label="AGV controls"]');
  expect(controls.text()).not.toContain('Arm, then call station');
  expect(controls.text()).not.toContain('Arm to continue.');
  if (pending.stop_unconfirmed) expect(controls.text()).toContain('Stop unconfirmed');
  current = { stop_unconfirmed: false, executor_job: null, recovery_required: false, operator_check: null };
  await agv.refreshPorts();
  expect(controls.text()).toContain('AGV paused off a marker.');
});

it('requires a current confirmed Stop before giving off-marker instructions', async () => {
  await open(() => ({ executor_link: true, executor_reachable: true,
    executor_health: { wired_link_managed: true },
    status: { ...status, paused: true, station_arrival: false } }), 'off');
  expect(app.get('[aria-label="AGV controls"]').text()).not.toContain('Arm, then call station');
});

it('confirms Call and Resume for the saved paused target', async () => {
  let target = 2;
  const requests = [];
  const agv = await open(body => {
    if (body) requests.push(body);
    return { armed: true, executor_link: true, executor_boot: 'ipc-boot', executor_session: 'page-session',
      executor_health: { wired_link_managed: true, manual_resume: true,
        manual_travel_until: Date.now() / 1000 + 3600, manual_travel_min_battery: 20 },
      status: { ...status, paused: true, station_arrival: true, target_station: target, battery_percent: 80 } };
  }, 'off');
  await app.get('[data-ui="agv.tabs.stations"]').trigger('click');
  expect(app.get('[data-ui="agv.call.resume"]').text()).toBe('Resume');
  expect(agv.commandReason('call_station', 1)).toContain('Paused on the way to station 2. Call 2 first.');
  await app.get('#agv-station-2').trigger('click');
  expect(requests).toEqual([]);
  expect(app.get('[data-ui="agv.call.attestation"]').text()).toMatch(/e-stop.*arm.*folded.*path.*clear/i);
  target = 3;
  await agv.refreshPorts();
  expect(app.find('[data-ui="agv.call.attestation"]').exists()).toBe(false);
  await app.get('[data-ui="agv.call.resume"]').trigger('click');
  expect(app.get('[data-ui="agv.call.confirm"]').text()).toBe('Confirm and resume');
  await app.get('[data-ui="agv.call.confirm"]').trigger('click');
  await flushPromises();
  expect(requests).toEqual([expect.objectContaining({ command: 'call_station', value: 3, resume: true,
    executor_boot: 'ipc-boot', executor_session: 'page-session', stop_generation: 7,
    attestation: { station: 3, id: expect.any(String), confirmed_at: expect.any(Number) } })]);
});

it('keeps the dev bypass visible beside Stop before travel, during recovery and after a restart', async () => {
  const ipc = { executor_link: true, executor_reachable: true, executor_boot: 'first', dev_pose_bypass_age_s: 0 };
  const agv = await open(() => ipc, 'off');
  const banner = () => app.get('#dev-pose-bypass');
  expect(banner().text()).toBe('Dev bypass unknown');
  ipc.dev_pose_bypass = { enabled: true, revision: 1, reason: 'development' };
  await agv.refreshPorts();
  const warning = 'Dev bypass ON. The IPC skips travel pose checks. Homing also skips the UR10e program check.';
  expect(banner().text()).toBe(warning);
  expect(banner().find('button').exists()).toBe(false);
  Object.assign(ipc, { position_lost: true, stop_unconfirmed: true });
  await agv.refreshPorts();
  expect(banner().text()).toBe(warning);
  expect(app.get('#agv-position-lost').text()).toContain('Position lost.');
  expect(app.get('[data-ui="agv.stop"]').isVisible()).toBe(true);
  Object.assign(ipc, { position_lost: false, stop_unconfirmed: false, executor_job: { type: 'station_visit' } });
  await agv.refreshPorts();
  expect(banner().text()).toBe(warning);
  Object.assign(ipc, { executor_boot: 'next', dev_pose_bypass: { enabled: false, revision: 0, reason: 'startup' } });
  await agv.refreshPorts();
  expect(banner().text()).toBe('Dev bypass OFF');
  ipc.executor_reachable = false;
  await agv.refreshPorts();
  expect(banner().text()).toBe('Dev bypass unknown');
  expect(fetch.mock.calls.every(([path, options]) => !options.body && !path.includes('bypass'))).toBe(true);
});

it.each([false, true])('keeps the dev bypass unknown after a poll fails with enabled=%s', async enabled => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  const ipc = { executor_link: true, executor_reachable: true, dev_pose_bypass_age_s: 0,
    dev_pose_bypass: { enabled, revision: 1, reason: 'development' } };
  let deliverPorts;
  await open((body, path) => path === '/api/agv?ports=1' ? new Promise(resolve => {
    deliverPorts = () => resolve(ipc);
  }) : ipc, 'off');
  const banner = () => app.get('#dev-pose-bypass').text();
  await vi.advanceTimersByTimeAsync(1000);
  expect(banner()).toContain(enabled ? 'Dev bypass ON' : 'Dev bypass OFF');

  vi.mocked(fetch).mockResolvedValueOnce({ ok: false, status: 503,
    json: async () => ({ error: 'Status unavailable' }) });
  await vi.advanceTimersByTimeAsync(200);
  expect(banner()).toBe('Dev bypass unknown');

  deliverPorts();
  await flushPromises();
  expect(banner()).toBe('Dev bypass unknown');

  ipc.dev_pose_bypass = { enabled: !enabled, revision: 2, reason: 'development' };
  await vi.advanceTimersByTimeAsync(600);
  expect(banner()).toContain(enabled ? 'Dev bypass OFF' : 'Dev bypass ON');
});

it.each([false, true])('keeps bypass unknown after delayed Stop and stale poll replies with enabled=%s', async enabled => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  const ipc = { executor_link: true, executor_reachable: true, dev_pose_bypass_age_s: 0,
    dev_pose_bypass: { enabled, revision: 1, reason: 'development' } };
  let releaseStop, sequence = 10;
  const agv = await open((body) => {
    const snapshot = { ...ipc, sequence: sequence++ };
    if (body?.command === 'stop') return new Promise(resolve => { releaseStop = () => resolve(snapshot); });
    return snapshot;
  }, 'off');
  const banner = () => app.get('#dev-pose-bypass').text();
  await vi.advanceTimersByTimeAsync(1000);
  expect(banner()).toContain(enabled ? 'Dev bypass ON' : 'Dev bypass OFF');
  const stop = agv.send('stop');
  await flushPromises();
  await vi.advanceTimersByTimeAsync(600);
  vi.mocked(fetch).mockResolvedValueOnce({ ok: false, status: 503,
    json: async () => ({ error: 'Status unavailable' }) });
  await vi.advanceTimersByTimeAsync(600);
  expect(banner()).toBe('Dev bypass unknown');
  releaseStop();
  await stop;
  await flushPromises();
  expect(banner()).toBe('Dev bypass unknown');
  const nextSequence = sequence;
  sequence = 1;
  await vi.advanceTimersByTimeAsync(600);
  expect(banner()).toBe('Dev bypass unknown');
  sequence = nextSequence;
  await vi.advanceTimersByTimeAsync(600);
  expect(banner()).toContain(enabled ? 'Dev bypass ON' : 'Dev bypass OFF');
});

it('counts IPC cache age and elapsed browser time when the dev bypass status expires', async () => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  await open(() => ({ executor_link: true, executor_reachable: true, dev_pose_bypass_age_s: 2.9,
    dev_pose_bypass: { enabled: false, revision: 2, reason: 'development' } }), 'off');
  expect(app.get('#dev-pose-bypass').text()).toBe('Dev bypass OFF');
  await vi.advanceTimersByTimeAsync(200);
  expect(app.get('#dev-pose-bypass').text()).toBe('Dev bypass unknown');
});

it('shows AGV Stop recovery, manual move and position loss', async () => {
  await open(() => ({ executor_link: true, executor_reachable: true, position_lost: true,
    executor_stop: { trigger: { code: 'position_lost', station: 11 } },
    manual_move: { active: false, interrupted: true, station: 1 },
    status: { ...status, command_stop: true } }), 'off');
  const banner = app.get('#agv-position-lost');
  expect(banner.text()).toContain('Position lost at station 11.');
  expect(banner.text()).toContain('Follow the homing steps on the IPC status screen.');
  expect(banner.find('button').exists()).toBe(false);
  expect(app.get('#agv-alarms').text()).toContain('AGV stopped by its own controls');
  expect(app.get('#agv-alarms').text()).not.toContain('Switch the AGV off.');
  expect(app.text()).toContain('Manual move (not from IPC)');
  expect(app.text()).toContain('interrupted, now at station 1');
});

it('keeps the position loss banner until the executor clears the latch', async () => {
  let positionLost = true;
  const agv = await open(() => ({ executor_link: true, executor_reachable: true, position_lost: positionLost,
    executor_stop: { trigger: { code: 'operator_stop' } } }), 'off');
  expect(app.get('#agv-position-lost').text()).toContain('Position lost.');
  expect(app.get('#agv-position-lost').text()).not.toContain('Operator Stop');

  positionLost = false;
  await agv.refreshPorts();
  expect(app.find('#agv-position-lost').exists()).toBe(false);
});

it('keeps the AGV readouts and ownership visible as tabs switch and persists the selected tab', async () => {
  const hash = location.hash;
  await open(() => ({ job_gateway: true, owner: 'agv-page', calibration_available: true }));
  const overview = app.get('[data-ui="agv.bluetooth.wiredtab"]');
  const connection = app.get('[data-ui="agv.tabs.connection"]');
  expect(overview.attributes('aria-selected')).toBe('true');
  await connection.trigger('click');
  expect(connection.attributes('aria-selected')).toBe('true');
  expect(document.getElementById(connection.attributes('aria-controls')).contains(app.get('[data-ui="agv.link.panel"]').element)).toBe(true);
  for (const id of ['safety.panel', 'agv.status.panel', 'agv.owner.panel', 'agv.movement.arm']) {
    expect(app.get(`[data-ui="${id}"]`).isVisible()).toBe(true);
  }
  expect(location.hash).toBe(hash);
  app.unmount();
  await open(() => ({ job_gateway: true, owner: 'agv-page' }));
  expect(app.get('[data-ui="agv.tabs.connection"]').attributes('aria-selected')).toBe('true');
});

it('shows the switch and status as armed on an executor without job ownership', async () => {
  await open(() => ({ executor_link: true, armed: true }));
  const card = app.get('[data-ui="agv.owner.panel"]');
  expect(card.get('p').text()).toBe('Owner None · Armed');
  expect(card.get('input[role="switch"]').element.checked).toBe(true);
});

it.each([
  [20, undefined, 'green', 'done'],
  [19, undefined, 'red', 'failed'],
  [10, undefined, 'red', 'failed'],
  [9, undefined, 'red', 'failed'],
  [18, 20, 'red', 'failed'],
  [18, 18, 'green', 'done'],
  [25, 30, 'red', 'failed'],
])('uses the same battery severity in Overview and diagnostics at %s%% with floor %s',
  async (battery_percent, battery_floor, tone, colour) => {
    await open(() => ({ executor_link: true, status: { ...status, battery_percent }, battery_floor }));
    const metric = app.get('[data-ui-key="battery"]');
    const card = metric.element.parentElement;
    const warning = card.querySelector('.p-message');
    expect(metric.text()).toBe(battery_percent + '%');
    expect(metric.attributes('data-state')).toBe(colour);
    expect(card.querySelector('small')).toBeNull();
    expect(warning?.textContent ?? null).toBe(tone === 'red' ? 'Low battery. Charge the AGV.' : null);
    if (warning) expect(warning.classList.contains('p-message-error')).toBe(true);
    const diagnostics = app.findAll('.agv-diagnostic').find(row => row.text().startsWith('Battery'));
    expect(diagnostics.get('.agv-meter-mark').attributes('data-tone')).toBe(tone);
  },
);

it('hides the battery reading and warning when the AGV report is stale', async () => {
  await open(() => ({ status: { ...status, battery_percent: 5 }, stale: true }));
  const metric = app.get('[data-ui-key="battery"]');
  expect(metric.text()).toBe('Unknown');
  expect(metric.element.parentElement.querySelector('.p-message')).toBeNull();
});

it('updates both battery history markers when the status floor changes', async () => {
  let floor = 26;
  const agv = await open(() => ({ executor_link: true, battery_floor: floor }));
  const history = app.get('[data-ui="agv.battery.history"]');
  expect(history.get('.battery-history-legend').text()).toContain('26% floor');

  floor = 30;
  await agv.refreshPorts();
  expect(history.get('.battery-history-legend').text()).toContain('30% floor');
  expect(history.findAll('.battery-history-floor').map(marker => marker.element.style.getPropertyValue('--floor')))
    .toEqual(['30%', '30%']);
});

it.each([
  ['moving', { stopped: false, actual_speed_m_h: 100 }, {}],
  ['moving in reverse', { actual_speed_m_h: -100 }, {}],
  ['stopped flag is missing', { stopped: undefined }, {}],
  ['speed is missing', { actual_speed_m_h: null }, {}],
  ['paused', { paused: true }, {}],
  ['armed', {}, { armed: true }],
  ['visit in progress', {}, { executor_job: { state: 'running' } }],
  ['manual move active', {}, { manual_move: { active: true } }],
])('shows only the low battery warning when %s', async (_, readings, flags) => {
  await open(() => ({ ...flags, status: { ...status, battery_percent: 18, ...readings }, battery_floor: 20 }));
  const metric = app.get('[data-ui-key="battery"]');
  expect(metric.attributes('data-state')).toBe('failed');
  expect(metric.element.parentElement.querySelector('.p-message')?.textContent).toBe('Low battery.');
});

it('marks tabs with active warnings and leaves the recovery notice visible on Overview', async () => {
  await open(() => ({
    operator_check: { reason: 'Review the last move.', technician: true },
    bluetooth_block: 'Bluetooth maintenance is active.',
  }));
  expect(app.get('[data-ui="agv.tabs.stations"]').text()).toContain('Warning');
  expect(app.get('[data-ui="agv.bluetooth.tab"]').text()).toContain('Warning');
  expect(app.get('[data-ui="agv.check.panel"]').isVisible()).toBe(true);
});

it('shows running motion as a labelled normal state', async () => {
  await open(() => ({ status: { ...status, stopped: false, actual_speed_m_h: 500 } }));
  const motion = app.get('#agv-motion');
  expect(motion.text()).toBe('Running');
  expect(motion.attributes('data-state')).toBe('running');
});

it('shows the fault code and private description without a supplier page reference', async () => {
  await open(() => ({ status: { ...status, fault_code: 61, fault_description: 'Example guide fault' } }));
  expect(app.text()).toContain('Fault 61 · Example guide fault');
  expect(app.text()).not.toContain('(manual p.');
});

it.each(['on', 'off'])('offers the configured transports with simulation %s', async simulation => {
  localStorage.setItem(connectionKey, JSON.stringify(settings));
  const agv = await open(() => ({ connected: false, status: null, settings: null }), simulation);
  const transport = app.get('[data-ui="agv.link.transport"]');
  await transport.trigger('click');
  const options = [...document.querySelectorAll('[role="option"]')].map(option => option.textContent);
  expect(options).toEqual(simulation === 'on' ? ['Simulator', 'Serial port'] : ['Serial port']);
  expect(agv.form.mode).toBe(simulation === 'on' ? 'simulator' : 'serial');
  expect(fetch.mock.calls.every(([, request]) => request.method === undefined)).toBe(true);
});

it('uses blank profile fields on live serial and remembers only an explicit override', async () => {
  localStorage.setItem(connectionKey, JSON.stringify(settings));
  const port = { device: '/dev/example-radio', description: 'Example adapter' };
  const agv = await open(body => ({
    connected: body?.action === 'connect', connection_id: body?.action === 'connect' ? 3 : 2, status: null,
    settings: { mode: 'serial', port: port.device, address: '26 35', channel: '1B' },
    serial_available: true, ports: [port], radio_profile: { address: true, channel: true },
  }), 'off');
  expect(agv.form.address).toBe('');
  expect(agv.form.channel).toBe('');
  expect(app.get('#agv-address').attributes('placeholder')).toBe('From site profile');
  await app.get('#agv-channel').setValue('1b');
  await app.get('[data-ui="agv.link.connect"]').trigger('click');
  await flushPromises();
  expect(app.get('#agv-connect-outcome').text()).toContain('Connection opened.');
  expect(app.get('#agv-outcome').text()).not.toMatch(/Connection opened|Connected · Serial AGV/);
  const sent = fetch.mock.calls.map(([, options]) => options.body && JSON.parse(options.body)).find(Boolean);
  expect(sent).toMatchObject({ action: 'connect', mode: 'serial', channel: '1b' });
  expect(sent).not.toHaveProperty('address');
  expect(JSON.parse(localStorage.getItem(connectionKey))).toEqual({ mode: 'serial', port, channel: '1B' });
});

it('defaults to the configured status-only wired link while simulation is hidden', async () => {
  const agv = await open(() => ({
    connected: false, status: null, settings: null, wired_port: '/dev/example',
    serial_available: true, motion_block: 'AGV link is status-only.',
  }), 'off');
  await app.get('[data-ui="agv.link.transport"]').trigger('click');
  const options = [...document.querySelectorAll('[role="option"]')].map(option => option.textContent);
  expect(options).toContain('Wired RS-485');
  expect(options).not.toContain('Simulator');
  expect(agv.form.mode).toBe('wired');
  expect(agv.connectReason).toBe('');
  expect(fetch.mock.calls.every(([, options]) => options.method === undefined)).toBe(true);
});

it('renders stable selectors on the actual controls and gives every station its own key', async () => {
  await open();
  expect(app.get('[data-ui="agv.link.transport"]').attributes('role')).toBe('combobox');
  expect(app.get('[data-ui="agv.movement.arm"]').element.tagName).toBe('INPUT');
  const stations = app.findAll('[data-ui="agv.call.station"]');
  expect(stations.length).toBeGreaterThan(1);
  expect(stations.map(button => button.attributes('data-ui-key')))
    .toEqual(stations.map((_, index) => String(index + 1)));
  expect(stations.every(button => button.element.tagName === 'BUTTON')).toBe(true);
  const selectors = app.findAll('[data-ui]').map(element =>
    JSON.stringify([element.attributes('data-ui'), element.attributes('data-ui-key')]));
  expect(new Set(selectors).size).toBe(selectors.length);
});

it('uses the latest stop generation for one movement and leaves an inquiry independent of it', async () => {
  const requests = [];
  let armed = false;
  const agv = await open(body => {
    if (body) requests.push(body);
    if (body?.action === 'arm') armed = body.armed;
    return { armed, stop_generation: armed ? 9 : 7 };
  });
  app.get('#agv-armed').element.click();
  await flushPromises();
  await agv.send('call_station', 'station-2', 2);
  await flushPromises();
  await app.get('#agv-query_status').trigger('click');
  await flushPromises();
  expect(requests[1]).toMatchObject({ command: 'call_station', value: 2, stop_generation: 9 });
  expect(requests[2]).toMatchObject({ command: 'query_status' });
  expect(requests[2]).not.toHaveProperty('stop_generation');
});

it('labels the requested Esc Stop, follows its mapped Pause result, and records it for a Stop checklist step', async () => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date(stamp));
  const requests = [];
  const reply = { tx_id: 4, sent_at: stamp, state: 'confirmed by status', wire_command: 'pause' };
  const agv = await open(body => {
    if (body) requests.push(body);
    if (body?.command === 'stop') {
      return { urgent_command: 'pause', results: { pause: reply },
        log: [{ id: 4, timestamp: stamp, direction: 'TX', hex: '01 02', decode: { command: 'pause', try: 1 } }] };
    }
    return {};
  });
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
  await flushPromises();
  expect(requests).toEqual([expect.objectContaining({ command: 'stop', connection_id: 2 })]);
  expect(agv.feedback('stop').text).toMatch(/Stop sent .*\(Esc\).*AGV reports paused/);
  expect(agv.feedback('stop').text).not.toContain('stopped');

  await app.get('#agv-test-4 button').trigger('click');
  await app.get('#agv-result-4').trigger('click');
  [...document.querySelectorAll('[role="option"]')].find(option => option.textContent === 'Pass')
    .dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
  await flushPromises();
  expect(agv.session.checklist[4].evidence.commands).toEqual([
    expect.objectContaining({ name: 'pause', wire_command: 'pause', requested_commands: ['stop'] }),
  ]);
});

it('keeps Armed off until the service confirms the change', async () => {
  let refuse;
  const agv = await open(body => body?.action === 'arm' ? new Promise(resolve => { refuse = resolve; }) : {});
  const armed = app.get('#agv-armed').element;
  armed.click();
  await flushPromises();
  expect(agv.feedback('armed').text).toBe('Sending…');
  expect(armed.checked).toBe(false);
  expect(app.get('#agv-station-2').element.disabled).toBe(true);

  refuse({ error: 'A robot job is running. Wait for it to finish.' });
  await flushPromises();
  expect(agv.feedback('armed').text).toMatch(/Arm refused.*robot job is running/i);
  expect(armed.checked).toBe(false);
});

it('keeps unconfirmed motion distinct from a stopped report', async () => {
  await open(() => ({ status: { ...status, actual_speed_m_h: 250 } }));
  expect(app.get('#agv-motion').text()).toBe('Running');
});

it('shows the learned legs, callable range, current station and read time', async () => {
  await open(() => ({
    status: { ...status, max_stations: 16, current_station: 4 },
    status_time: '2026-11-26T14:45:06.123',
  }));
  const panel = app.get('[data-ui="agv.call.panel"]');
  expect(panel.text()).toContain('The AGV reports 16 learned legs: stations 1 to 17. It is at station 4 (read 14:45:06).');
  expect(panel.find('[data-ui="agv.call.range.warning"]').exists()).toBe(false);
});

it.each([0, 1])('shows teaching instructions when the AGV reports %i learned legs', async count => {
  await open(() => ({ status: { ...status, max_stations: count } }));
  const guidance = app.get('[data-ui="agv.call.range.warning"]').text();
  expect(guidance).toContain(count === 0 ? 'All station calls blocked.' : 'Calls above station 2 blocked.');
  expect(guidance).toContain('then press Query status.');
});

it('allows both stations when the AGV reports one learned leg', async () => {
  const requests = [];
  let armed = false;
  const agv = await open(body => {
    if (body) requests.push(body);
    if (body?.action === 'arm') armed = body.armed;
    return { armed, status: { ...status, max_stations: 1 } };
  });
  app.get('#agv-armed').element.click();
  await flushPromises();

  expect(agv.commandReason('call_station', 2)).toBe('');
  expect(agv.commandReason('call_station', 3)).toContain('The AGV reports 1 learned leg: stations 1 to 2.');
  expect(app.get('#agv-station-1').text()).toContain('Current');
  expect(app.get('label[for="agv-manual-station"]').text()).toContain('(1–2)');
  await app.get('#agv-station-2').trigger('click');
  await flushPromises();
  expect(requests[1]).toMatchObject({ command: 'call_station', value: 2, stop_generation: 7 });
});

it('sends a manual station call only for a valid raw entry', async () => {
  const calls = [];
  let armed = false;
  await open(body => {
    if (body?.action === 'arm') armed = body.armed;
    if (body?.command === 'call_station') calls.push(body);
    return { armed };
  });
  app.get('#agv-armed').element.click();
  await flushPromises();
  const field = app.get('[data-ui="agv.call.number"]');
  const call = app.get('[data-ui="agv.call.submit"]');

  field.element.select();
  for (const key of '-02') {
    const event = new KeyboardEvent('keypress', { key, bubbles: true, cancelable: true });
    if (field.element.dispatchEvent(event)) {
      field.element.setRangeText(key, field.element.selectionStart, field.element.selectionEnd, 'end');
      await field.trigger('input');
    }
    await nextTick();
  }
  expect.soft(call.element.disabled).toBe(true);
  call.element.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  await flushPromises();
  expect.soft(calls).toHaveLength(0);
  calls.length = 0;

  field.element.select();
  const paste = new Event('paste', { bubbles: true, cancelable: true });
  Object.defineProperty(paste, 'clipboardData', { value: { getData: () => '4.0004999' } });
  if (field.element.dispatchEvent(paste)) await field.setValue('4.0004999');
  await nextTick();
  expect.soft(call.element.disabled).toBe(true);
  call.element.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  await flushPromises();
  expect.soft(calls).toHaveLength(0);
  calls.length = 0;

  field.element.select();
  const key = new KeyboardEvent('keypress', { key: '4', bubbles: true, cancelable: true });
  if (field.element.dispatchEvent(key)) await field.setValue('4');
  await nextTick();
  expect(call.element.disabled).toBe(false);
  call.element.click();
  await flushPromises();
  expect(calls).toEqual([expect.objectContaining({ command: 'call_station', value: 4 })]);
});

it('shows sixteen station calls and a separate Parking call for sixteen learned legs', async () => {
  const requests = [];
  let armed = false, target = 16;
  await open(body => {
    if (body) requests.push(body);
    if (body?.action === 'arm') armed = body.armed;
    if (body?.command === 'call_station') target = body.value;
    return { armed, status: { ...status, max_stations: 16, target_station: target } };
  });
  const grid = app.get('[data-ui="agv.call.grid"]');
  const stations = grid.findAll('[data-ui="agv.call.station"]');
  expect(stations.map(button => button.attributes('data-ui-key')))
    .toEqual(Array.from({ length: 16 }, (_, index) => String(index + 1)));
  expect(stations[15].text()).toContain('Call station 16');
  expect(grid.find('[data-ui="agv.call.parking"]').exists()).toBe(false);
  const parking = app.get('[data-ui="agv.call.parking"]');
  expect(parking.text()).toContain('Parking');
  expect(app.get('[data-ui-key="current"]').text()).toContain('Station 1');
  expect(app.get('[data-ui-key="target"]').text()).toContain('Station 16');

  app.get('#agv-armed').element.click();
  await flushPromises();
  expect([...stations, parking].every(button => !button.element.disabled)).toBe(true);
  await parking.trigger('click');
  await flushPromises();
  expect(requests[1]).toMatchObject({ command: 'call_station', value: 17, stop_generation: 7 });
  expect(app.get('[data-ui-key="target"]').text()).toContain('Parking');
});

it('uses local station labels and a different parking number without widening a shorter learned route', async () => {
  await open(() => ({
    station_profile: { parking_station: 2, station_labels: { 1: 'Load bay' } },
    status: { ...status, max_stations: 1, target_station: 2 },
  }));
  expect(app.get('[data-ui="agv.call.station"][data-ui-key="1"]').text()).toContain('Load bay');
  expect(app.get('[data-ui="agv.call.parking"]').attributes('id')).toBe('agv-station-2');
  expect(app.get('[data-ui-key="current"]').text()).toContain('Load bay');
  expect(app.get('[data-ui-key="target"]').text()).toContain('Parking');
  const unlearned = app.get('[data-ui="agv.call.station"][data-ui-key="17"]');
  expect(unlearned.element.disabled).toBe(true);
  const why = unlearned.attributes('aria-describedby').split(' ')[0];
  expect(app.get('#' + why).text()).toContain('The AGV reports 1 learned leg: stations 1 to 2.');
  expect(app.get('[data-ui="agv.call.range.warning"]').text()).toContain('The AGV reports 1 learned leg: stations 1 to 2.');
});

it('shows a spinner beside a pending connection control without disabling urgent sends', async () => {
  const agv = await open(body => body?.command === 'query_status' ? new Promise(() => {}) : {});
  await app.get('#agv-query_status').trigger('click');
  expect(app.get('#agv-query_status-outcome').text()).toBe('Sending…');
  expect(app.get('#agv-query_status-outcome [role="progressbar"]').exists()).toBe(true);
  expect(agv.commandReason('stop')).toBe('');
});

it('presents the checklist and record with expandable controls and asks before clearing observations', async () => {
  const agv = await open();
  await app.get('#agv-mark-text').setValue('Observed the simulator parked');
  await app.get('#agv-mark').trigger('submit');
  expect(app.get('#agv-event-feed').text()).toContain('Observed the simulator parked');
  expect(app.findAll('[data-ui="agv.record.checklist.toggle"]')).toHaveLength(9);
  await app.findAll('button').find(button => button.text() === 'Recent command results').trigger('click');
  expect(app.get('#agv-command-results table').text()).toContain('Outcome');
  await app.findAll('button').find(button => button.text() === 'Raw TX/RX log').trigger('click');
  expect(app.get('#agv-log table').text()).toContain('Frame');
  await app.get('#agv-new-session').trigger('click');
  const dialog = document.querySelector('[role="alertdialog"]');
  expect(dialog.textContent).toContain('This clears the current checklist, settings and record.');
  [...dialog.querySelectorAll('button')].find(button => button.textContent === 'Cancel').click();
  expect(agv.journal.events).toHaveLength(1);

  await app.get('#agv-new-session').trigger('click');
  [...document.querySelectorAll('[role="alertdialog"] button')]
    .find(button => button.textContent === 'Start new session').click();
  await flushPromises();
  expect(agv.journal.events).toHaveLength(0);
  expect(app.get('#agv-record-note').text()).toContain('New test session started.');
});

it('holds capability-specific instructions until health explicitly names the procedure', async () => {
  let managed;
  const agv = await open(() => ({ executor_link: true, executor_health: { wired_link_managed: managed } }), 'off');
  await app.get('#agv-test-2 button').trigger('click');
  await app.get('#agv-test-3 button').trigger('click');
  expect(app.get('#agv-test-2').text()).toContain('Waiting for executor capability');
  expect(app.get('#agv-test-2').text()).not.toMatch(/Press Pause|staffed Stop/);
  expect(app.get('#agv-test-3').text()).not.toContain('Wired speed');
  expect(app.get('#agv-result-2').attributes('aria-disabled')).toBe('true');
  expect(app.get('#agv-result-3').attributes('aria-disabled')).toBe('true');

  managed = false;
  await agv.refreshPorts();
  await flushPromises();
  expect(app.get('#agv-test-2').text()).toContain('Press Pause separately');
  expect(app.get('#agv-result-2').attributes('aria-disabled')).toBe('false');
});

it('preserves the marked Stop procedure in exports when health changes', async () => {
  let managed = false;
  const agv = await open(() => ({ executor_link: true, executor_health: { wired_link_managed: managed } }), 'off');
  await app.get('#agv-test-2 button').trigger('click');
  await app.get('#agv-notes-2').setValue('Legacy Pause checked');
  await app.get('#agv-result-2').trigger('click');
  [...document.querySelectorAll('[role="option"]')].find(option => option.textContent === 'Pass')
    .dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
  await flushPromises();
  expect(agv.session.checklist[2].result).toBe('Pass');

  managed = true;
  await agv.refreshPorts();
  await flushPromises();
  expect(app.get('#agv-test-2 button').text()).toContain('Not tested');
  expect(app.get('#agv-notes-2').element.value).toBe('');
  await app.get('#agv-notes-2').setValue('Staff observed the halt');
  const report = exportRecord(agv.state, loadSavedSession(), agv.journal);
  expect(report.checklist[2]).toMatchObject({ title: 'Stop and Pause while parked', result: 'Pass',
    notes: 'Legacy Pause checked' });
  expect(report.checklist[2].procedure[1]).toContain('Press Pause separately');
  expect(markdown(report, agv.commands)).toContain('Stop and Pause while parked | Pass');

  const old = loadSavedSession();
  delete old.checklist[2].procedure;
  expect(exportRecord(agv.state, old, agv.journal).checklist[2]).toMatchObject({
    title: 'Procedure not recorded (step 2)', result: 'Pass',
  });
  await app.get('#agv-result-2').trigger('click');
  [...document.querySelectorAll('[role="option"]')].find(option => option.textContent === 'Pass')
    .dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
  await flushPromises();
  expect(agv.session.checklist[2]).toMatchObject({ result: 'Pass', notes: 'Staff observed the halt' });

  function loadSavedSession() {
    return JSON.parse(localStorage.getItem(sessionKey));
  }
});

it('exports unmarked notes under their original procedures after capability changes', async () => {
  let managed = false;
  const agv = await open(() => ({ executor_link: true, executor_health: { wired_link_managed: managed } }), 'off');
  await app.get('#agv-test-2 button').trigger('click');
  await app.get('#agv-notes-2').setValue('Draft legacy Pause observation');
  managed = true;
  await agv.refreshPorts();
  await flushPromises();
  await app.get('#agv-notes-2').setValue('Draft staffed Stop observation');

  const report = exportRecord(agv.state, JSON.parse(localStorage.getItem(sessionKey)), agv.journal);
  expect(report.checklist[2]).toMatchObject({ title: 'Software Stop while parked', notes: 'Draft staffed Stop observation' });
  expect(report.checklist_drafts).toEqual([{
    step: 2, title: 'Stop and Pause while parked', notes: 'Draft legacy Pause observation',
    procedure: expect.arrayContaining([expect.stringContaining('Press Pause separately')]),
  }]);
  const lines = markdown(report, agv.commands);
  expect(lines).toContain('2. Stop and Pause while parked');
  expect(lines).toContain('Draft legacy Pause observation');
  expect(lines).toContain('Draft staffed Stop observation');
});

it('offers the supervised ACK reset only while dev mode and the latch are active', async () => {
  let dev = false, lost = true;
  const requests = [];
  const agv = await open(body => {
    if (body) requests.push(body);
    if (body?.action === 'reset_ack') lost = false;
    return { executor_link: true, executor_reachable: true, job_gateway: true, owner: 'agv-page',
      module_arm_enrolled: true, executor_boot: 'test-boot', executor_session: 'test-session',
      dev_ack_reset: dev, ack_attribution_lost: lost };
  }, 'off');
  expect(app.find('#agv-reset-ack').exists()).toBe(false);
  dev = true;
  await agv.refreshPorts();
  await app.get('#agv-reset-ack').trigger('click');
  expect(requests).toEqual([]);
  expect(app.get('#ack-reset-review').text()).toContain('An old status report');
  await app.get('#ack-reset-operator').setValue('Test operator');
  await app.get('#agv-ack-reset-confirm').trigger('click');
  await flushPromises();
  expect(requests).toEqual([expect.objectContaining({ action: 'reset_ack', confirmed: true,
    operator: 'Test operator', stop_generation: 7 })]);
  expect(app.find('#agv-reset-ack').exists()).toBe(false);
});

it.each([
  ['fresh console', true], ['successful Clear Stop', true], ['lost reply', true], ['reload', true],
  ['second console', true], ['expired feedback', false], ['clear feedback', false],
])('uses fresh feedback for recovery after %s', async (scenario, showPowerInstruction) => {
  let dev = false, stopped = true;
  const requests = [];
  if (scenario === 'expired feedback') vi.useFakeTimers({ toFake: ['performance', 'setInterval', 'clearInterval'] });
  const respond = body => {
    if (body) requests.push(body);
    if (body?.action === 'clear_stop') {
      stopped = false;
      if (scenario === 'lost reply') throw new Error('Lost reply');
    }
    return { executor_link: true, executor_reachable: true, job_gateway: true, owner: 'agv-page',
      module_arm_enrolled: true, executor_boot: 'test-boot', executor_session: 'test-session',
      dev_clear_stop: dev, dev_ack_reset: false, status_time: stamp,
      status: { ...status, command_stop: stopped || scenario !== 'clear feedback' },
      status_age_s: !stopped && scenario === 'expired feedback' ? 4.9 : .1,
      executor_stop: stopped ? { confirmed: true, stop_proof: 'feedback' } : null };
  };
  const agv = await open(respond, 'off');
  expect(app.find('[data-ui="agv.stop.clear"]').exists()).toBe(false);
  if (scenario !== 'fresh console') {
    dev = true;
    await agv.refreshPorts();
    await app.get('[data-ui="agv.stop.clear"]').trigger('click');
    await flushPromises();
    expect(requests).toEqual([expect.objectContaining({ action: 'clear_stop', stop_generation: 7 })]);
    if (scenario === 'lost reply') await agv.refreshPorts();
    expect(app.find('[data-ui="agv.stop.clear"]').exists()).toBe(false);
  }
  if (scenario === 'reload' || scenario === 'second console') {
    const first = app;
    if (scenario === 'reload') first.unmount();
    else localStorage.clear();
    await open(respond, 'off');
    if (scenario === 'second console') first.unmount();
  }
  if (scenario === 'expired feedback') await vi.advanceTimersByTimeAsync(200);
  expect(agv.stale).toBe(scenario === 'expired feedback');
  expect(app.text().split('Switch the AGV off. Switch the AGV on.')).toHaveLength(showPowerInstruction ? 2 : 1);
  expect(app.text()).not.toMatch(/press the green button/i);
});

it.each([
  ['homed', true, false, false, .1, ''],
  ['not homed', false, false, false, 0, 'home'],
  ['not homed with AGV Stop', false, true, false, .1, 'stop'],
  ['not homed with IPC Pause', false, false, true, .1, 'pause'],
  ['below the configured floor', false, false, false, .1, '', 24, 25],
  ['at the configured floor', false, false, false, .1, 'home', 25, 25],
  ['below the hard floor with override', false, false, false, .1, '', 4, 20, 60],
  ['at the hard floor with override', false, false, false, .1, 'home', 5, 20, 60],
  ['missing battery feedback', false, false, false, .1, '', null],
  ['out-of-range battery feedback', false, false, false, .1, '', 101],
  ...[null, undefined, -1, '0', NaN, -Infinity, Infinity, 3, 60].flatMap(age => [
    [`not homed at report age ${age}`, false, false, false, age, ''],
    [`AGV Stop at report age ${age}`, false, true, false, age, ''],
    [`IPC Pause at report age ${age}`, false, false, true, age, ''],
  ]),
])('shows the applicable recovery message when %s', async (
  _name, arrived, commandStop, paused, age, expected, battery = 40, floor = 20, override = 0,
) => {
  const agv = await open(() => ({ executor_link: true, executor_reachable: true,
    executor_health: { wired_link_managed: true, simulated: false },
    status_time: stamp, status_age_s: age, connection_age_s: .1,
    battery_floor: floor, low_battery_override_remaining_s: override,
    status: { ...status, battery_percent: battery, station_arrival: arrived, command_stop: commandStop, paused } }), 'off');
  await agv.refreshPorts();
  const messages = app.text();
  if (expected === 'home') {
    expect(messages).toContain('Press the green button about 1 m before the station 1 double strip.');
  } else {
    expect(messages).not.toContain('Press the green button');
  }
  expect(messages.includes('Switch the AGV off. Switch the AGV on.')).toBe(expected === 'stop');
  expect(messages.includes('Pause active. Verify that the AGV has stopped.')).toBe(expected === 'pause');
});

it('uses the managed Stop and disarmed speed procedures in the checklist', async () => {
  await open(() => ({ executor_link: true, executor_health: { wired_link_managed: true } }), 'off');
  await app.get('[data-ui="agv.record.checklist.toggle"][data-ui-key="2"]').trigger('click');
  await app.get('[data-ui="agv.record.checklist.toggle"][data-ui-key="3"]').trigger('click');
  expect(app.get('#agv-test-2').text()).toContain('staffed Stop');
  expect(app.get('#agv-test-2').text()).not.toContain('Press Pause separately');
  expect(app.get('#agv-test-3').text()).toContain('disarmed');
  expect(app.get('#agv-test-3').text()).not.toContain('Tick Armed');
});

it('labels a low-battery override cleared on owner release in the event feed and report', async () => {
  const agv = await open(() => ({ events: [{
    id: 1, field: 'low_battery_override', reason: 'owner_release', after: 14, timestamp: stamp,
  }] }));
  const label = 'Low-battery override cleared on owner release · 14% battery';
  expect(app.get('[data-ui="agv.record.event.row"]').text()).toContain(label);
  expect(markdown(exportRecord(agv.state, agv.session, agv.journal), agv.commands)).toContain(label);
});

it('preserves the restart delay exactly when displaying and recording it', async () => {
  const session = newSession();
  session.settings['restart-seconds'] = '0.1234567890';
  localStorage.setItem(sessionKey, JSON.stringify(session));
  await open();
  await app.findAll('button').find(button => button.text() === 'Settings as found').trigger('click');

  const field = app.get('#agv-found-restart-seconds');
  expect(field.element.value).toBe('0.1234567890');
  expect(field.attributes('type')).toBe('number');
  expect(field.attributes('step')).toBe('any');
  await field.setValue('0.9876543210');
  expect(JSON.parse(localStorage.getItem(sessionKey)).settings['restart-seconds']).toBe('0.9876543210');
  await field.setValue('');
  expect(JSON.parse(localStorage.getItem(sessionKey)).settings['restart-seconds']).toBe('');
});

it('keeps a flag-only halt result in the waiting state', async () => {
  const { resultText } = await import('../app/anodizing_web/web/agv-record.mjs');
  const result = resultText('pause', { state: 'confirmed by status', confirmed_stopped: false,
    sent_at: '2026-11-20T00:00:00Z' }, false, 'stop');
  expect(result.tone).toBe('waiting');
  expect(result.text).not.toMatch(/reports stopped/i);
});


it('preserves another tab’s observation and command annotation when closing at the same cursor', async () => {
  const staleTab = await open();
  staleTab.persistSession();
  staleTab.persistJournal();
  const firstApp = app;
  const otherTab = await open();
  expect(otherTab.journal.cursors).toEqual(staleTab.journal.cursors);
  otherTab.journal.commands['2/4'] = { connection: '2', name: 'pause', tx_id: 4,
    timestamp: stamp, state: 'sent', sent_at: stamp, requested_commands: ['stop'] };
  await app.get('#agv-mark-text').setValue('Observed a parked vehicle');
  await app.get('#agv-mark').trigger('submit');
  const update = localStorage.getItem(journalKey);
  expect(JSON.parse(update).journal.events).toHaveLength(1);
  app.unmount();
  app = firstApp;
  window.dispatchEvent(new StorageEvent('storage', { key: journalKey, newValue: update }));
  window.dispatchEvent(new Event('pagehide'));
  app.unmount();
  const reloaded = await open();
  expect(reloaded.journal.events.map(event => event.text)).toContain('Observed a parked vehicle');
  expect(reloaded.journal.commands['2/4'].requested_commands).toEqual(['stop']);
});

it('shows a pending executor Stop on status polls before any button response', async () => {
  const agv = await open(() => ({
    executor_link: true, stop_unconfirmed: true, executor_stop: { confirmed: false },
  }));
  expect(app.text()).toContain('Stop unconfirmed');
  expect(agv.armReason).toContain('Stop unconfirmed');
});

it('shows a recovered station visit outcome and requires acknowledgement before another visit', async () => {
  let visit = { id: 'persisted', station: 2, result: { state: 'succeeded', outcome: 'succeeded' } };
  const requests = [];
  const agv = await open(body => {
    if (body) requests.push(body);
    if (body?.action === 'acknowledge_station') visit = null;
    return { executor_link: true, manual_visit: visit };
  });
  expect(app.text()).toContain('Station 2 visit succeeded');
  expect(agv.commandReason('call_station', 3)).toContain('previous station visit');
  await app.get('#agv-acknowledge-station').trigger('click');
  await flushPromises();
  expect(requests.at(-1)).toMatchObject({ action: 'acknowledge_station', job_id: 'persisted' });
});

it('hides the previous visit as soon as a new call starts and displays the active job', async () => {
  const history = { id: 'previous-visit', station: 1 };
  // The server assigns sequence numbers when it takes a snapshot. A poll
  // can complete while the call is pending. Later polls see the active job.
  let accepted, job, sequence = 0;
  const snapshot = () => ({ sequence: ++sequence, executor_link: true, armed: true,
    manual_visit_history: history, executor_job: job });
  const agv = await open(body => {
    if (body?.command !== 'call_station') return snapshot();
    return new Promise(resolve => {
      accepted = () => {
        job = { job_id: 'next-visit', state: 'running' };
        resolve(snapshot());
      };
    });
  });
  await app.get('[data-ui="agv.tabs.stations"]').trigger('click');
  expect(app.text()).toContain('Last acknowledged station visit previous-visit');
  const started = agv.send('call_station', 'station-2', 2);
  await flushPromises();
  expect(accepted).toBeTypeOf('function');
  expect(app.text()).not.toContain('previous-visit');
  await agv.refreshPorts();
  expect(app.text()).not.toContain('previous-visit');
  accepted();
  await started;
  await flushPromises();
  expect(app.text()).toContain('Current job next-visit');
  expect(app.text()).not.toContain('previous-visit');
  await agv.refreshPorts();
  expect(app.text()).toContain('Current job next-visit');
  expect(app.text()).not.toContain('previous-visit');
});

it('shows the named technician fence and suppresses operator repair of damaged files', async () => {
  const message = 'IPC evidence is missing in .jobs/missing-visit.json. Please call a technician.';
  await open(() => ({ executor_link: true, recovery_ids: ['missing-visit'], recovery_required: true,
    evidence_faults: { '.jobs/missing-visit.json': message }, motion_block: message }));
  expect(app.find('[role="alert"]').exists()).toBe(true);
  expect(app.text()).toContain(message);
  expect(app.find('[data-ui="agv.marker.reconcile"]').exists()).toBe(false);
});

it.each([
  [true, 'station 2', "It's at station 2"],
  [false, 'between stations 2 and 8', "It's between station 2 and station 8"],
])('confirms the observed location and sends the exact accepted value (arrived %s)', async (arrived, location, label) => {
  const requests = [];
  let checking = true;
  await open(body => {
    if (body) requests.push(body);
    if (body?.action === 'operator_check') checking = false;
    return { executor_link: true, executor_boot: 'boot-1', executor_session: 'session-1', review_cursor: 'cursor-7',
      status: { ...status, max_stations: 8, current_station: 2, target_station: 8, station_arrival: arrived, paused: true },
      manual_visit: checking ? { id: 'visit-1', station: 8, result: { outcome: 'unknown' } } : null,
      operator_check: checking ? { reason: 'Reply lost', location, job_id: 'visit-1', basket: null, manual: true } : null };
  });
  expect(app.find('[data-ui="agv.check.operator"]').exists()).toBe(false);
  expect(app.findAll('[data-ui="agv.check.location"]')).toHaveLength(1);
  expect(app.get('[data-ui="agv.check.location"]').text()).toContain(label);
  await app.get('[data-ui="agv.check.location"]').trigger('click');
  await app.get('[data-ui="agv.check.back"]').trigger('click');
  expect(requests).toHaveLength(0);
  await app.get('[data-ui="agv.check.unsure"]').trigger('click');
  expect(app.text()).toContain('ask a technician');
  expect(requests).toHaveLength(0);
  await app.get('[data-ui="agv.check.location"]').trigger('click');
  await app.get('[data-ui="agv.check.abort"]').trigger('click');
  await flushPromises();
  expect(requests.at(-1)).toMatchObject({ action: 'operator_check', choice: 'abort', job_id: 'visit-1',
    basket: null, operator: 'Dev console', location, confirmed: true,
    executor_boot: 'boot-1', executor_session: 'session-1', stop_generation: 7,
    connection_id: 2, request_id: expect.any(String), review_cursor: 'cursor-7' });
  expect(app.find('[data-ui="agv.check.panel"]').exists()).toBe(false);
  expect(app.get('[data-ui="agv.check.success"]').text()).toBeTruthy();
  expect(app.text()).toMatch(/paused/i);
});

it.each([
  ['stale', { stale: true }],
  ['moving', { status: { ...status, current_station: 2, target_station: 2, station_arrival: true, stopped: false } }],
  ['speed', { status: { ...status, current_station: 2, target_station: 2, station_arrival: true, actual_speed_m_h: 1 } }],
  ['mode', { status: { ...status, current_station: 2, target_station: 2, station_arrival: true, mode: 1 } }],
  ['fault', { status: { ...status, current_station: 2, target_station: 2, station_arrival: true, fault_code: 1 } }],
  ['obstacle', { status: { ...status, current_station: 2, target_station: 2, station_arrival: true, obstacle_stop: true } }],
  ['missing arrival', { status: { ...status, current_station: 2, target_station: 2 } }],
  ['mismatched location', { operator_check: { reason: 'Reply lost', location: 'station 3', job_id: 'visit-1', manual: true } }],
  ['not manual', { operator_check: { reason: 'Reply lost', location: 'station 2', job_id: 'visit-1', manual: false } }],
])('does not offer a manual visit resolution with unsafe or inconsistent %s evidence', async (_case, overrides) => {
  await open(() => ({ executor_link: true, executor_session: 'session-1',
    status: { ...status, current_station: 2, target_station: 2, station_arrival: true },
    manual_visit: { id: 'visit-1', station: 2, result: { outcome: 'unknown' } },
    operator_check: { reason: 'Reply lost', location: 'station 2', job_id: 'visit-1', manual: true },
    ...overrides }));
  expect(app.find('[data-ui="agv.check.location"]').exists()).toBe(false);
  expect(app.find('[data-ui="agv.check.abort"]').exists()).toBe(false);
});

it('clears the station confirmation when Stop invalidates reviewed evidence', async () => {
  let generation = 7;
  const agv = await open(() => ({
    executor_link: true, executor_boot: 'boot-1', executor_session: 'session-1',
    stop_generation: generation, review_cursor: 'cursor-' + generation,
    status: { ...status, current_station: 2, target_station: 2, station_arrival: true },
    manual_visit: { id: 'visit-1', station: 2, result: { outcome: 'unknown' } },
    operator_check: { reason: 'Reply lost', location: 'station 2', job_id: 'visit-1', manual: true },
  }));
  await app.get('[data-ui="agv.check.location"]').trigger('click');
  generation++;
  await agv.send('query_status');
  await flushPromises();
  expect(app.find('[data-ui="agv.check.abort"]').exists()).toBe(false);
});

it('clears the station confirmation when fresh evidence changes', async () => {
  let arrived = true;
  const agv = await open(() => ({ executor_link: true, executor_session: 'session-1',
    status: { ...status, max_stations: 8, current_station: 2, target_station: 8, station_arrival: arrived },
    manual_visit: { id: 'visit-1', station: 8, result: { outcome: 'unknown' } },
    operator_check: { reason: 'Reply lost', location: 'station 2', job_id: 'visit-1', manual: true } }));
  await app.get('[data-ui="agv.check.location"]').trigger('click');
  arrived = false;
  await agv.send('query_status');
  await flushPromises();
  expect(app.find('[data-ui="agv.check.abort"]').exists()).toBe(false);
});

it.each([false, true])('only shows an idle operator check when no programme owns the IPC (%s)', async owned => {
  await open(() => ({ executor_link: true, executor_session: 'session-1', programme_motion_block: owned ? 'The programme owns the executor.' : null,
    status: { ...status, current_station: 2, target_station: 2, station_arrival: true },
    operator_check: { reason: 'Lease expired', location: 'station 2', job_id: null, run_id: null, manual: false } }));
  expect(app.find('[data-ui="agv.check.panel"]').exists()).toBe(!owned);
  if (!owned) expect(app.get('[data-ui="agv.check.location"]').text()).toContain("It's at station 2");
});

it('offers re-home at station 1 while preserving the earlier idle check', async () => {
  const requests = [];
  const agv = await open(body => {
    if (body?.action === 'operator_check') requests.push(body);
    return { executor_link: true, executor_session: 'session-1', position_lost: true,
      status: { ...status, station_arrival: true }, executor_stop: { confirmed: true, stop_proof: 'staffed' },
      operator_check: { reason: 'Lease expired', location: 'station 2', manual: false } };
  });
  expect(agv.state.operator_check.location).toBe('station 2');
  expect(app.get('[data-ui="agv.check.panel"]').text()).toContain('Lease expired');
  const location = app.find('[data-ui="agv.check.location"]');
  expect(location.exists()).toBe(true);
  expect(location.text()).toContain("It's at station 1");
  await location.trigger('click');
  const confirm = app.get('[data-ui="agv.check.abort"]');
  expect(confirm.text()).toContain('Confirm re-home');
  await confirm.trigger('click');
  await flushPromises();
  expect(requests).toEqual([expect.objectContaining({ choice: 'abort', location: 'station 1', confirmed: true })]);
});

it('shows the newly observed station and the earlier station separately', async () => {
  await open(() => ({
    operator_check: {
      reason: 'Station move settled after Stop', job_id: 'manual-station-job',
      location: 'station 3', earlier_location: 'station 0', technician: false,
    },
  }));
  const check = app.get('[data-ui="agv.check.panel"]');
  expect(check.text()).toContain('Last observed location station 3');
  expect(check.text()).toContain('Earlier observed location station 0');
});

it('offers only restoration of AGV page ownership during retained-visit recovery', async () => {
  const requests = [];
  await open(body => {
    if (body) requests.push(body);
    return { executor_link: true, job_gateway: true, owner: null, robot_step_available: true,
      executor_boot: 'new-boot', executor_session: 'current-session', stop_generation: 7,
      retained_owner_recovery: true, recovery_required: true,
      manual_visit: { id: 'retained-visit', station: 8, boot: 'old-boot' },
      operator_check: { job_id: 'retained-visit', location: 'station 1', manual: true } };
  });
  const restore = app.get('[data-ui="agv.owner.manual"]');
  expect(restore.text()).toContain('Restore AGV page ownership');
  expect(restore.attributes('disabled')).toBeUndefined();
  expect(app.get('[data-ui="agv.owner.robot"]').attributes('disabled')).toBeDefined();
  expect(app.get('#agv-armed').attributes('disabled')).toBeDefined();
  await restore.trigger('click');
  expect(requests).toEqual([expect.objectContaining({ action: 'claim_owner', owner: 'agv-page',
    executor_boot: 'new-boot', executor_session: 'current-session', executor_owner: null, stop_generation: 7 })]);
});

it('asks for fresh station confirmation while Stop remains available', async () => {
  const requests = [];
  await open(body => {
    if (body) requests.push(body);
    return { armed: true, executor_link: true,
      executor_health: { manual_travel_until: Date.now() / 1000 + 3600, manual_travel_min_battery: 20 },
      status: { ...status, max_stations: 1, battery_percent: 80 } };
  });
  await app.get('#agv-station-2').trigger('click');
  expect(requests.filter(body => body.command === 'call_station')).toHaveLength(0);
  expect(app.get('[data-ui="agv.call.attestation"]').text()).toMatch(/e-stop.*arm.*folded.*path.*clear/i);
  expect(app.get('[data-ui="agv.stop"]').element.disabled).toBe(false);
  await app.get('[data-ui="agv.call.confirm"]').trigger('click');
  await flushPromises();
  expect(requests.at(-1)).toMatchObject({ command: 'call_station', value: 2,
    attestation: { station: 2, id: expect.any(String), confirmed_at: expect.any(Number) } });
});

it('clears pending station confirmation when Stop is pressed', async () => {
  const requests = [];
  await open(body => {
    if (body) requests.push(body);
    return { armed: true, executor_link: true,
      executor_health: { manual_travel_until: Date.now() / 1000 + 3600, manual_travel_min_battery: 20 },
      status: { ...status, battery_percent: 80 } };
  });
  await app.get('#agv-station-2').trigger('click');
  expect(app.find('[data-ui="agv.call.attestation"]').exists()).toBe(true);
  await app.get('[data-ui="agv.stop"]').trigger('click');
  await flushPromises();
  expect(requests.at(-1)).toMatchObject({ command: 'stop' });
  expect(app.find('[data-ui="agv.call.attestation"]').exists()).toBe(false);
  await app.get('#agv-station-2').trigger('click');
  expect(app.find('[data-ui="agv.call.attestation"]').exists()).toBe(true);
});

it('shows both stations, the supervised deadline and draft battery floor for one learned leg', async () => {
  const deadline = Date.now() / 1000 + 3600;
  const agv = await open(() => ({ armed: true, executor_link: true,
    executor_health: { manual_travel_until: deadline, manual_travel_min_battery: 20 },
    status: { ...status, max_stations: 1, battery_percent: 80 } }));
  expect(agv.commandReason('call_station', 2)).toBe('');
  expect(app.get('#agv-station-2').element.disabled).toBe(false);
  expect(app.text()).toContain('The AGV reports 1 learned leg: stations 1 to 2.');
  expect(app.text()).toContain('Manual travel deadline');
  expect(app.text()).toContain('DRAFT battery floor 20%');
  expect(app.get('#agv-station-3').element.disabled).toBe(true);
});

it.each([[0, 0], [255, 255]])('uses the shared range for %i reported wired legs', async (legs, maximum) => {
  const agv = await open(() => ({ armed: true, executor_link: true,
    executor_health: { simulated: false }, status: { ...status, max_stations: legs } }));
  expect(agv.maximumStation).toBe(maximum);
  expect(agv.commandReason('call_station', maximum + 1)).not.toBe('');
});

it('explains the visual checks before each line-tape call', async () => {
  await open(() => ({ armed: true, executor_link: true,
    executor_health: { manual_travel_until: Date.now() / 1000 + 3600,
      manual_travel_min_battery: 20, manual_travel_isolated_track: true },
    status: { ...status, battery_percent: 80 } }));
  expect(app.get('[data-ui="agv.call.window"]').text()).toContain(
    'Supervised folded-arm travel on the line tape. Tank-clear and equipment-off signals are not connected yet: check the path and the tank equipment by eye before each call.');
});

it('shows the full per-call confirmation in the station dialog', async () => {
  await open(() => ({ armed: true, executor_link: true,
    executor_health: { manual_travel_until: Date.now() / 1000 + 3600,
      manual_travel_min_battery: 20, manual_travel_isolated_track: true },
    status: { ...status, battery_percent: 80 } }));
  await app.get('#agv-station-2').trigger('click');
  expect(app.get('[data-ui="agv.call.attestation"]').text()).toContain(
    'I am at the e-stop, the arm is folded, and the path and tank equipment are clear.');
  expect(app.text()).toMatch(/UR10e/i);
});

it('shows the armed owner and client jobs from the IPC gateway', async () => {
  await open(() => ({
    executor_link: true, job_gateway: true, owner: 'calibration', armed_for: 'calibration', armed: true,
    executor_job: { job_id: 'current-visit', client_name: 'calibration', state: 'running' },
    recent_jobs: [{ job_id: 'earlier-visit', client_name: 'demo-module', state: 'succeeded' }],
    recent_raw: [{ id: 'raw-speed', command: 'set_speed', client_name: 'diagnostics', utc: stamp, outcome: 'verified' }],
    raw_settings: [{ id: 'raw-speed', before: 1250, after: 500 }],
  }));
  expect(app.get('[data-ui="agv.raw.activity"]').text()).toContain('diagnostics');
  expect(app.get('[data-ui="agv.raw.settings"]').text()).toContain('1250 → 500 m/h');
  expect(app.text()).toContain('Armed for Calibration module');
  expect(app.text()).toContain('current-visit');
  expect(app.text()).toContain('demo-module');
  expect(app.text()).toContain('earlier-visit');
});

it('labels the station and preserves the API explanation and next step on refusal', async () => {
  await open(body => body?.command === 'call_station' ? {
    error: 'bare fixture reason', code: 'station_range',
    message: 'The AGV reports 1 learned leg: stations 1 to 2.',
    hint: 'Teach the missing legs, then press Query status.',
  } : { executor_link: true, armed: true, status: { ...status, max_stations: 1 } });
  await app.get('#agv-station-2').trigger('click');
  await flushPromises();
  expect(app.get('#agv-station-2-outcome').text()).toContain(
    'Call to station 2 refused. The AGV reports 1 learned leg: stations 1 to 2. Teach the missing legs, then press Query status.');
});

it('marks a retained station report as last known and shows how to get a first report', async () => {
  await open(() => ({ status: null, connected: false }));
  expect(app.text()).toContain('Station count unknown: on the AGV page choose Wired, Connect, then Query status.');
  app.unmount();

  await open(() => ({ status: null, connected: false, wired_station: {
    value: 1, current_station: 2, observed_at: '2026-11-26T14:45:06.123', stale: true,
  } }));
  expect(app.get('[data-ui="agv.call.panel"]').text()).toContain(
    'The AGV reports 1 learned leg: stations 1 to 2. It was at station 2 (read 14:45:06). Last known. Press Query status for a new reading.');
});

it('requires a named module Arm confirmation and sends the reviewed owner and lease', async () => {
  const requests = [];
  await open(body => {
    if (body) requests.push(body);
    return { executor_link: true, job_gateway: true, owner: 'inspection', module_lease_id: 'reviewed-lease',
      module_arm_enrolled: true, executor_boot: 'fixture-boot', executor_session: 'fixture-session' };
  });
  await app.get('[data-ui="agv.movement.arm"]').trigger('click');
  expect(app.get('[data-ui="agv.arm.attestation"]').text()).toMatch(/inspection.*e-stop.*arm.*folded.*path.*tank.*30 minutes/is);
  expect(requests).toEqual([]);
  await app.get('[data-ui="agv.arm.operator"]').setValue('shift operator');
  await app.get('[data-ui="agv.arm.confirm"]').trigger('click');
  await flushPromises();
  expect(requests.at(-1)).toMatchObject({ action: 'arm', armed: true,
    module_attestation: { confirmed: true, operator: 'shift operator', owner: 'inspection', lease_id: 'reviewed-lease' } });
});

it('shows the module confirmation deadline, countdown and expiry explanation', async () => {
  await open(() => ({ executor_link: true, job_gateway: true, owner: 'inspection', armed_for: 'inspection', armed: true,
    module_attestation: { owner: 'inspection', expires_at: 1795689600, remaining_s: 125 } }));
  expect(app.text()).toMatch(/Armed for inspection.*confirmation valid until/i);
  expect(app.text()).toContain('2:05');
});

it.each([
  ['feedback', { status_age_s: 2.3 }],
  ['lease', { lease_remaining_s: .8 }],
  ['Arm confirmation', { arm_confirmation_remaining_s: .8 }],
  ['read-only reported Arm', { executor_control_compatible: false, arm_confirmation_remaining_s: .8 }],
  ['named module confirmation', {
    module_attestation: { owner: 'inspection', expires_at: 1795689600, remaining_s: .8 },
  }],
  ['read-only native Arm', {
    executor_control_compatible: false, read_only_native_arm: true, job_gateway: false, owner: null, armed_for: null,
    lease_remaining_s: 0, arm_confirmation_remaining_s: 0,
  }],
])('updates the Arm display for %s while polling waits for a reply', async (name, extra) => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  let pendingPoll = false;
  await open(() => pendingPoll ? new Promise(() => {}) : ({
    executor_link: true, executor_reachable: true, executor_control_compatible: true,
    executor_health: { protocol: 2, simulated: false }, feedback_active_limit_s: 3,
    job_gateway: true, owner: 'inspection', armed_for: 'inspection', armed: true,
    lease_remaining_s: 10, arm_confirmation_remaining_s: 10, ...extra,
  }), 'off');
  const panel = app.get('[data-ui="agv.owner.panel"]');
  expect(panel.attributes('data-armed')).toBe('true');
  if (extra.module_attestation) expect(panel.text()).toContain('confirmation valid until');

  pendingPoll = true;
  await vi.advanceTimersByTimeAsync(1000);
  if (name === 'read-only native Arm') {
    expect(panel.attributes('data-armed')).toBe('true');
    await vi.advanceTimersByTimeAsync(2200);
  }
  expect(panel.attributes('data-armed')).toBe('false');
  expect(panel.text()).toContain('Disarmed');
  expect(panel.text()).not.toContain('confirmation valid until');
  if (extra.module_attestation) expect(panel.text()).toContain('confirmation expired');
});

it.each([14, 20, 65])('shows the low-battery control only below the floor at %s%%', async (battery) => {
  await open(() => ({
    executor_link: true, job_gateway: true, owner: 'agv-page',
    executor_health: { manual_travel_min_battery: 20, low_battery_override_s: 900 },
    low_battery_review_id: 'a'.repeat(64),
    status: { ...status, battery_percent: battery },
  }));
  expect(app.find('[data-ui="agv.lowbattery.enable"]').exists()).toBe(battery < 20);
});

it('hides the override control when the IPC approval key is unavailable', async () => {
  await open(() => ({
    executor_link: true, job_gateway: true, owner: 'agv-page',
    executor_health: { manual_travel_min_battery: 20, low_battery_override_s: null },
    status: { ...status, battery_percent: 14 },
  }));
  expect(app.find('[data-ui="agv.lowbattery.enable"]').exists()).toBe(false);
});

it('confirms low-battery authority in-page and counts down from the executor snapshot', async () => {
  let grant = 0;
  await open(body => {
    if (body?.action === 'low_battery_override') grant = body.enabled ? 720 : 0;
    return {
      executor_link: true, job_gateway: true, owner: 'agv-page',
      executor_health: { manual_travel_min_battery: 20, low_battery_override_s: 900 },
      low_battery_review_id: 'a'.repeat(64),
      low_battery_override_remaining_s: grant, status: { ...status, battery_percent: 14 },
    };
  });
  await app.get('[data-ui="agv.lowbattery.enable"]').trigger('click');
  expect(app.get('[data-ui="agv.lowbattery.confirmation"]').text()).toMatch(/14%.*20%.*15 min/);
  expect(fetch.mock.calls.some(([, opts]) => opts.body?.includes('low_battery_override'))).toBe(false);
  await app.get('[data-ui="agv.lowbattery.confirm"]').trigger('click');
  await flushPromises();
  const override = fetch.mock.calls.map(([, opts]) => opts.body && JSON.parse(opts.body))
    .find(body => body?.action === 'low_battery_override');
  expect(override).toMatchObject({ battery_percent: 14, low_battery_review_id: 'a'.repeat(64) });
  expect(app.get('[data-ui="agv.lowbattery.tag"]').text()).toContain('Low-battery override · 12 min left');
  await app.get('[data-ui="agv.lowbattery.cancel"]').trigger('click');
  await flushPromises();
  expect(app.find('[data-ui="agv.lowbattery.tag"]').exists()).toBe(false);
});

it('requires a new confirmation after a feedback gap at the same battery percentage', async () => {
  let review = 'a'.repeat(64);
  const agv = await open(() => ({
    executor_link: true, job_gateway: true, owner: 'agv-page',
    executor_health: { manual_travel_min_battery: 20, low_battery_override_s: 900 },
    low_battery_review_id: review, status: { ...status, battery_percent: 14 },
  }));
  await app.get('[data-ui="agv.lowbattery.enable"]').trigger('click');
  expect(app.find('[data-ui="agv.lowbattery.confirmation"]').exists()).toBe(true);
  review = 'b'.repeat(64);
  agv.enterAgv();
  await flushPromises();
  expect(app.find('[data-ui="agv.lowbattery.confirmation"]').exists()).toBe(false);
  await app.get('[data-ui="agv.lowbattery.enable"]').trigger('click');
  await app.get('[data-ui="agv.lowbattery.confirm"]').trigger('click');
  const override = fetch.mock.calls.map(([, opts]) => opts.body && JSON.parse(opts.body))
    .find(body => body?.action === 'low_battery_override');
  expect(override).toMatchObject({ battery_percent: 14, low_battery_review_id: review });
});

it('shows timestamped Bluetooth BMS current and temperatures on the battery panel', async () => {
  await open(() => ({
    executor_link: true,
    battery_bms: {
      current_a: -0.9, min_temperature_c: 27, max_temperature_c: 28, status_raw: 16,
      observed_at: Date.parse('2026-12-01T07:42:50Z') / 1000,
    },
  }));
  const panel = app.get('[data-ui="agv.battery.history"]');
  expect(panel.text()).toContain('−0.9 A');
  expect(panel.text()).toContain('27–28 °C');
  expect(panel.text()).toContain('Bluetooth BMS sample');
  expect(panel.text()).toContain('Raw status 16');
});

it('reviews wired speed while disarmed and shows the verified setting', async () => {
  const requests = [];
  await open(body => {
    if (body) requests.push(body);
    return { executor_link: true, job_gateway: true, owner: 'agv-page',
      module_arm_enrolled: true, executor_boot: 'test-boot', executor_session: 'test-session',
      executor_health: { wired_speed_cap_m_h: 1500 },
      ...(body?.action === 'wired_speed' ? { operator_action: { action: 'wired_speed', speed_m_h: 1000 } } : {}) };
  });
  await app.get('[data-ui="agv.tabs.speed"]').trigger('click');
  await app.get('#agv-speed-1000').trigger('click');
  expect(requests).toEqual([]);
  expect(app.get('#wired-speed-review').text()).toContain('1000');
  await app.get('#wired-speed-operator').setValue('Test operator');
  await app.get('#agv-wired-speed-confirm').trigger('click');
  await flushPromises();
  expect(requests).toEqual([expect.objectContaining({ action: 'wired_speed', command: 'set_speed', value: 1000,
    confirmed: true, operator: 'Test operator', stop_generation: 7, executor_owner: 'agv-page' })]);
  expect(app.text()).toContain('Read-back verified · 1000 m/h');
});

it('requires confirmation naming the reviewed module before taking control back', async () => {
  const requests = [];
  let owner = 'inspection';
  await open(body => {
    if (body) requests.push(body);
    if (body?.action === 'take_back_control') owner = null;
    return { executor_link: true, job_gateway: true, owner,
      module_lease_id: owner ? 'reviewed-lease' : null, module_arm_enrolled: true, executor_boot: 'test-boot', executor_session: 'test-session',
      executor_health: { take_back_control: true } };
  });
  await app.get('#agv-take-back-control').trigger('click');
  expect(app.get('#take-back-control-heading').text()).toContain('inspection');
  expect(requests).toEqual([]);
  await app.get('#take-back-operator').setValue('Test operator');
  await app.get('#agv-take-back-confirm').trigger('click');
  await flushPromises();
  expect(requests).toEqual([expect.objectContaining({ action: 'take_back_control', confirmed: true,
    operator: 'Test operator', module_lease_id: 'reviewed-lease', executor_owner: 'inspection', stop_generation: 7 })]);
  expect(app.find('#agv-take-back-control').exists()).toBe(false);
  expect(app.text()).toContain('Control taken back. Select a job owner when ready.');
});

it('offers speed writes only through the IPC gateway', async () => {
  await open();
  await app.get('[data-ui="agv.tabs.speed"]').trigger('click');
  expect(app.find('#agv-speed-500').exists()).toBe(false);
  expect(app.text()).not.toContain('4000 m/h');
});

it('waits for explicit unmanaged link capability before offering connection controls', async () => {
  let managed;
  const agv = await open(() => ({ connected: false, executor_link: true, executor_reachable: true,
    executor_health: { wired_link_managed: managed } }), 'off');
  await app.get('[data-ui="agv.tabs.connection"]').trigger('click');
  expect(app.find('[data-ui="agv.link.connect"]').exists()).toBe(false);
  expect(app.find('[data-ui="agv.link.disconnect"]').exists()).toBe(false);
  expect(app.find('[data-ui="agv.link.transport"]').exists()).toBe(false);
  expect(agv.armReason).not.toContain('press Connect');
  managed = false;
  await agv.refreshPorts();
  expect(app.find('[data-ui="agv.link.connect"]').exists()).toBe(true);
});

it('expires pre-suspend Dev console feedback before the next response', async () => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  let pausedPoll = false;
  const agv = await open(() => pausedPoll ? new Promise(() => {}) : ({
    executor_link: true, executor_reachable: true, executor_health: { wired_link_managed: true },
  }), 'off');
  expect(agv.freshReport).not.toBeNull();
  pausedPoll = true;
  vi.setSystemTime(Date.now() + 10000);
  await vi.advanceTimersByTimeAsync(200);
  expect(agv.freshReport).toBeNull();
});

it.each([['reviewed', true], ['other', false]])(
  'shows the staffed Stop success only for the reviewed ticket (%s)', async (returnedTicket, accepted) => {
    let receipt = { boot: 'ipc-boot', stop_id: 'reviewed', generation: 7, confirmed: false };
    const agv = await open(body => {
      if (body?.action === 'staff_stop') receipt = { ...receipt, stop_id: returnedTicket, confirmed: true,
        stop_proof: 'staffed', operator: 'Dev console' };
      return { executor_link: true, executor_reachable: true, executor_boot: 'ipc-boot',
        executor_session: 'page-session', stop_unconfirmed: !receipt.confirmed, executor_stop: receipt,
        staff_stop_available: true, staff_stop_ticket: { stop_id: 'reviewed', generation: 7 },
        operator_check: { reason: 'Verify physical location.' } };
    }, 'off');
    await agv.post({ action: 'staff_stop', stop_id: 'reviewed', stop_generation: 7,
      ticket_generation: 7, confirmed: true }, 'staff-stop');
    expect(agv.feedback('staff-stop')).toEqual(accepted ? { text: 'Stop confirmed by staff.', tone: 'done' } : null);
  });

it('keeps the staffed observation as history when a technician fault arrives', async () => {
  let receipt = { boot: 'ipc-boot', stop_id: 'reviewed', generation: 7, confirmed: false };
  let fault = false;
  const agv = await open(body => {
    if (body?.action === 'staff_stop') receipt = { ...receipt, confirmed: true,
      stop_proof: 'staffed', operator: 'Dev console' };
    return { executor_link: true, executor_reachable: true, executor_boot: 'ipc-boot',
      executor_session: 'page-session', stop_unconfirmed: !receipt.confirmed, executor_stop: receipt,
      evidence_faults: fault ? { journal: 'Damaged evidence. Call a technician.' } : {} };
  }, 'off');
  await agv.post({ action: 'staff_stop', stop_id: 'reviewed', stop_generation: 7,
    ticket_generation: 7, confirmed: true }, 'staff-stop');
  expect(agv.feedback('staff-stop')?.tone).toBe('done');
  fault = true;
  await agv.refreshPorts();
  await flushPromises();
  expect(agv.feedback('staff-stop')).toBeNull();
  expect(app.text()).toContain('Staff confirmed the last Stop.');
  expect(app.text()).toContain('Damaged evidence. Call a technician.');
});

it.each([
  ['feedback', { status_age_s: 2.3 }],
  ['lease', { lease_remaining_s: .8 }],
  ['Arm confirmation', { arm_confirmation_remaining_s: .8 }],
  ['module confirmation', { module_attestation: { owner: 'inspection', expires_at: 1795689600, remaining_s: .8 } }],
])('clears the Arm success message when %s expires while polling waits', async (name, extra) => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  let armed = false, pendingPoll = false;
  const agv = await open(body => {
    if (pendingPoll) return new Promise(() => {});
    if (body?.action === 'arm') armed = body.armed;
    return { executor_link: true, executor_reachable: true, executor_control_compatible: true,
      executor_health: { protocol: 2, simulated: false }, feedback_active_limit_s: 3,
      job_gateway: true, owner: 'inspection', armed_for: 'inspection', armed,
      lease_remaining_s: 10, arm_confirmation_remaining_s: 10, ...extra };
  }, 'off');
  await agv.post({ action: 'arm', armed: true }, 'armed');
  await flushPromises();
  expect(app.text()).toContain('Armed. Movement controls are enabled.');
  pendingPoll = true;
  await vi.advanceTimersByTimeAsync(1000);
  expect(app.get('[data-ui="agv.owner.panel"]').attributes('data-armed')).toBe('false');
  expect(app.text()).not.toContain('Armed. Movement controls are enabled.');
});

it('preserves fresh native Arm on a failed ports request while blocking operator controls', async () => {
  const agv = await open(() => ({ executor_link: true, executor_reachable: true,
    executor_health: { protocol: 2 }, read_only_native_arm: true, armed: true,
    lease_remaining_s: 0, arm_confirmation_remaining_s: 0 }), 'off');
  const panel = app.get('[data-ui="agv.owner.panel"]');
  expect(panel.text()).toContain('Armed');
  vi.mocked(fetch).mockRejectedValueOnce(new Error('ports unavailable'));
  await agv.refreshPorts();
  await flushPromises();
  expect(panel.text()).toContain('Armed');
  expect(panel.get('input[role="switch"]').element.checked).toBe(true);
  expect(panel.get('input[role="switch"]').element.disabled).toBe(true);
});

it('disables the switch for fresh read-only native Arm without a lease', async () => {
  await open(() => ({ executor_link: true, executor_reachable: true, executor_control_compatible: false,
    executor_health: { protocol: 2 }, read_only_native_arm: true, armed: true,
    lease_remaining_s: 0, arm_confirmation_remaining_s: 0 }), 'off');
  const control = app.get('[data-ui="agv.owner.panel"] input[role="switch"]');
  expect(control.element.checked).toBe(true);
  expect(control.element.disabled).toBe(true);
});

it.each([
  [false, true, false],
  [true, false, true],
])('only displays feedback Stop confirmation for a confirmed, nonpending Stop (confirmed %s)', async (confirmed, pending, visible) => {
  await open(() => ({ executor_link: true, stop_unconfirmed: pending,
    executor_stop: { confirmed, stop_proof: 'feedback' } }), 'off');
  expect(app.text().includes('Feedback confirmed Stop.')).toBe(visible);
});

it('blocks an otherwise available Arm control when the ports request fails', async () => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  const agv = await open(() => ({ executor_link: true, executor_reachable: true,
    executor_control_compatible: true, executor_health: { protocol: 2 }, armed: true,
    lease_remaining_s: 10, arm_confirmation_remaining_s: 10 }), 'off');
  const control = app.get('[data-ui="agv.owner.panel"] input[role="switch"]');
  expect(control.element.checked).toBe(true);
  expect(control.element.disabled).toBe(false);
  vi.mocked(fetch).mockRejectedValueOnce(new Error('ports unavailable'));
  await agv.refreshPorts();
  await flushPromises();
  expect(control.element.checked).toBe(true);
  expect(control.element.disabled).toBe(true);
});

it('discards old station data when a restarted console reuses the connection number', async () => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  let sample = { console_instance: 'first', connection_id: 1, sequence: 70 };
  let station = 2;
  const agv = await open(() => ({ ...sample, executor_link: true, status_age_s: 0 }), 'off',
    () => ({ agv: sample, variables: [{ id: 'agv.current_station', value: station }] }));
  expect(agv.variable('current_station')).toBe(2);
  sample = { console_instance: 'second', connection_id: 1, sequence: 3 };
  station = 1;
  await vi.advanceTimersByTimeAsync(600);
  expect(agv.variable('current_station')).toBeNull();
  await vi.advanceTimersByTimeAsync(400);
  expect(agv.variable('current_station')).toBe(1);
});
