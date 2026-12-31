// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import OpenVue from 'openvue/config';
import ConfirmationService from 'openvue/confirmationservice';
import ToastService from 'openvue/toastservice';
import { readFileSync } from 'node:fs';
import { webcrypto } from 'node:crypto';
import App from './App.vue';

let app;
afterEach(() => { app?.unmount(); vi.unstubAllGlobals(); vi.useRealTimers(); localStorage.clear(); });
it('shows the AGV link loss diagnosis and recovery notice', async () => {
  let lineLink = { state: 'lost', since: new Date().toISOString(), hint: 'Check the line connection.' };
  document.head.innerHTML = '<meta name="module-token" content="fixture"><meta name="module-simulation" content="off">';
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('fetch', vi.fn(async path => ({ ok: true, json: async () => path === '/api/operator-auth' ? {} : path === '/api/state' ? { agv: { connection_id: 1, sequence: 1 }, variables: [], line_link: lineLink } : { line_link: lineLink, connected: false, executor_link: true, log: [], results: {}, commands: [] } })));
  app = mount(App, { global: { plugins: [OpenVue, ConfirmationService, ToastService] } });
  await flushPromises();
  expect(app.text()).toContain('AGV link lost');
  expect(app.text()).toContain('Check the line connection.');
  lineLink = { state: 'ok', since: new Date().toISOString() };
  await new Promise(resolve => setTimeout(resolve, 1200));
  await flushPromises();
  expect(app.text()).toContain('AGV link restored at');
});

function openConsole(readAgv, lineLink) {
  document.head.innerHTML = '<meta name="module-token" content="fixture"><meta name="module-simulation" content="off">';
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('fetch', vi.fn(async path => {
    if (path === '/api/operator-auth') return { ok: true, json: async () => ({}) };
    if (path === '/api/state') return { ok: true, json: async () =>
      ({ agv: { connection_id: 1, sequence: 1 }, variables: [], line_link: lineLink }) };
    return { ok: true, json: async () => ({ connected: false, log: [], results: {}, commands: [], ...await readAgv(path) }) };
  }));
  app = mount(App, { global: { plugins: [OpenVue, ConfirmationService, ToastService] } });
}

it('shows Dev mode unknown beside Stop when the first AGV status request fails', async () => {
  openConsole(() => { throw new Error('Service unavailable'); });
  await flushPromises();
  expect(app.get('[data-ui="agv.stop"]').isVisible()).toBe(true);
  expect(app.get('#dev-mode').text()).toBe('Dev mode unknown');
});

it('keeps Dev mode unknown beside Stop after the first local status reply without an IPC link', async () => {
  openConsole(() => ({ connection_id: 0, sequence: 1 }));
  expect(app.get('#dev-mode').text()).toBe('Dev mode unknown');
  await flushPromises();
  expect(app.get('[data-ui="agv.stop"]').isVisible()).toBe(true);
  expect(app.get('#dev-mode').text()).toBe('Dev mode unknown');
});

it('shows the fresh Dev mode sample while the line link alert still reports loss', async () => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  let sequence = 0;
  openConsole(path => ({
    executor_link: true, connection_id: 1, sequence: path.includes('cached') ? ++sequence : sequence,
    executor_reachable: sequence > 1, ipc_status_age_s: 0,
    dev_mode: true,
  }), { state: 'lost' });
  await flushPromises();
  expect(app.get('#dev-mode').text()).toBe('Dev mode unknown');
  await vi.advanceTimersByTimeAsync(600);
  expect(app.get('.line-link-alert').text()).toContain('AGV link lost');
  expect(app.get('#dev-mode').text()).toContain('Dev mode ON');
});

it('shows fresh Dev mode status after a console restart and rejects a late pre-restart reply', async () => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  const before = { executor_link: true, executor_reachable: true,
    executor_boot: 'same-ipc', console_instance: 'first', connection_id: 2, sequence: 40, ipc_status_age_s: 2.7,
    dev_mode: false };
  let releasePorts, snapshot = before;
  openConsole(path => path === '/api/agv?ports=1' ? new Promise(resolve => { releasePorts = resolve; }) : snapshot);
  await flushPromises();
  const banner = () => app.get('#dev-mode').text();
  expect(banner()).toBe('Dev mode OFF');
  await vi.advanceTimersByTimeAsync(400);
  expect(banner()).toBe('Dev mode unknown');
  snapshot = { ...before, console_instance: 'second', connection_id: 1, sequence: 3, ipc_status_age_s: 0,
    dev_mode: true, beep_muted: true };
  await vi.advanceTimersByTimeAsync(200);
  expect(banner()).toContain('Dev mode ON');
  expect(banner()).toContain("Beep muted");
  releasePorts({ ...before, sequence: 41, ipc_status_age_s: 0 });
  await flushPromises();
  expect(banner()).toContain('Dev mode ON');
});

it('keeps one console and one set of Stop controls across enrolled station tabs', async () => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', "setTimeout", "clearTimeout"] });
  history.replaceState({}, '', '/dev/?ui=ids#/tests/calibration');
  document.head.innerHTML = '<meta name="module-token" content=""><meta name="module-simulation" content="off">';
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const auth = { required: true, authorized: false };
  const status = { owner: { stop_targets: [{ kind: 'teacher', job_id: 'fixture' }] }, tank_transfer_configured: true };
  const calls = [];
  vi.stubGlobal('fetch', async (path, options) => {
    if (path === "/station3/api/settings" && !calls.some(([url]) => url === path)) { calls.push([path]); throw Error(); }
    if (path === "/api/operator-auth" && auth.offline) throw Error();
    const body = options.body && JSON.parse(options.body);
    calls.push([path, body]);
    if (path === '/station3/api/settings') return Response.json({ simulation_enabled: false, tank_transfer_configured: false });
    const reply = path === '/api/operator-auth' ? auth : path === '/station3/api/status' ? status :
      path === '/station3/api/teacher-control' ? { stop_unconfirmed: true } :
      path === '/api/state' ? { agv: {}, variables: [] } :
      { executor_link: true, connected: false, log: [], commands: [], results: {} };
    return new Response(JSON.stringify(reply));
  });
  app = mount(App, { attachTo: document.body, global: { plugins: [OpenVue, ConfirmationService, ToastService] } });
  await flushPromises();
  const panel = app.get('[data-ui="safety.panel"]');
  expect(panel.get('[data-ui="agv.stop"]').isVisible()).toBe(true);
  expect(panel.get('[data-ui="operator.enroll"]').attributes('href')).toBe('/operator-key#/calibration');
  expect(location.search).toBe('?ui=ids');
  expect(app.get('[aria-current="page"]').attributes('href')).toBe('#/calibration');
  expect(app.findComponent({ name: 'StationWorkspace' }).exists()).toBe(false);
  expect(calls.some(([path]) => path.startsWith('/station3/'))).toBe(false);
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
  await flushPromises();
  expect(calls.filter(([path, body]) => path === '/api/agv' && body?.command === 'stop')).toHaveLength(1);
  calls.length = 0;
  auth.authorized = true;
  auth.required = false;
  await vi.advanceTimersByTimeAsync(1500);
  await flushPromises();
  expect(app.findComponent({ name: 'StationWorkspace' }).exists()).toBe(false);
  expect(calls.some(([path]) => path.startsWith('/station3/'))).toBe(false);
  auth.required = true;
  await vi.advanceTimersByTimeAsync(1500);
  await flushPromises();
  await vi.advanceTimersByTimeAsync(3000);
  await flushPromises();
  const workspace = app.getComponent({ name: "StationWorkspace" }).element;
  auth.offline = true;
  await vi.advanceTimersByTimeAsync(1500);
  await flushPromises();
  expect(app.getComponent({ name: "StationWorkspace" }).element).toBe(workspace);
  auth.offline = false;
  for (const [route, name] of [['calibration', 'Calibration'], ['teaching', 'Teacher'], ['config', 'Boxes']]) {
    expect(app.get('a[href="#/' + route + '"]').exists()).toBe(true);
    const handoff = 'ano-handoff-' + route;
    if (route === 'teaching') localStorage.setItem(handoff, JSON.stringify({ simulation: true, calibration: 'example.json' }));
    await navigate(route);
    expect(localStorage.getItem(handoff)).toBeNull();
    expect(app.findAll('.layout-wrapper')).toHaveLength(1);
    expect(app.getComponent({ name: name + 'Page' }).exists()).toBe(true);
    if (route !== 'teaching') expect(app.findComponent({ name: 'TeacherPage' }).exists()).toBe(false);
  }
  await navigate('agv');
  expect(calls.some(([path]) => path === '/api/agv?ports=1')).toBe(true);
  expect(panel.get('#agv-stop-teacher').isVisible()).toBe(true);
  expect(panel.get('#agv-tank-transfer').isVisible()).toBe(true);
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', repeat: true }));
  await flushPromises();
  expect(calls.filter(([, body]) => body?.action === 'stop' || body?.command === 'stop')
    .map(([path]) => path).sort()).toEqual(['/api/agv', '/station3/api/tank-transfer', '/station3/api/teacher-control']);
  expect(panel.text()).toContain('Stop unconfirmed');
  expect(panel.text()).toContain('Stop is unconfirmed');
  expect(calls.some(([path]) => path === '/api/status')).toBe(false);
  auth.authorized = false;
  await vi.advanceTimersByTimeAsync(1500);
  await flushPromises();
  expect(app.findComponent({ name: 'StationWorkspace' }).exists()).toBe(false);
  expect(panel.get('[data-ui="agv.stop"]').isVisible()).toBe(true);
  history.replaceState({}, '', '/');
});

async function navigate(route) {
  history.replaceState({}, '', '/dev/#/' + route);
  window.dispatchEvent(new Event('hashchange'));
  await flushPromises();
}

async function openStation(simulation, stop, tab = 'calibration', status = {}, stationStatus) {
  history.replaceState({}, '', '/dev/?tab=/calibration' + (tab === 'teaching' ? '#/teaching' : ''));
  document.head.innerHTML = `<meta name="module-simulation" content="${simulation ? 'off' : 'on'}">`;
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const send = vi.fn(async (path, options) => {
    if (path === '/api/operator-auth') return Response.json({ required: true, authorized: true });
    if (path === '/station3/api/settings') return Response.json({ simulation_enabled: simulation, tank_transfer_configured: true });
    if (path === '/station3/api/status') return stationStatus ? Response.json(stationStatus) : new Promise(() => {});
    if (path.startsWith('/station3/preview/')) return new Response(null, { status: 503 });
    if (path === '/api/agv' && stop) return stop(JSON.parse(options.body).request_id);
    if (path.startsWith('/api/agv?') && status instanceof Promise) return Response.json(await status);
    return Response.json({ agv: {}, variables: [], log: [], commands: [], results: {}, executor_link: true, connection_id: 1, sequence: 1, ...status });
  });
  vi.stubGlobal('fetch', send);
  app = mount(App, { attachTo: document.body, global: { plugins: [OpenVue, ConfirmationService, ToastService] } });
  await flushPromises();
  expect(location.pathname + location.search + location.hash).toBe('/dev/#/' + tab);
  expect(app.get('[aria-current="page"]').attributes('href')).toBe('#/' + tab);
  expect(app.findComponent({ name: tab === 'teaching' ? 'TeacherPage' : 'CalibrationPage' }).exists()).toBe(true);
  return send.mock.calls;
}

const escape = () => { window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })); return flushPromises(); };
it('keeps owner selection on AGV under the Operator check guard across all tabs', async () => {
  const calls = await openStation(false, null, 'teaching', {
    job_gateway: true, robot_step_available: true, operator_check: { reason: 'Verify physical location.' },
  });
  for (const tab of ['agv', 'calibration', 'teaching', 'pick-place', 'agv']) {
    await navigate(tab);
    if (tab !== 'agv') {
      expect.soft(app.find('[aria-label="Job owner actions"]').exists()).toBe(false);
      continue;
    }
    expect(app.get('#agv-owner-check-reason').text()).toContain('Finish the Operator check');
    for (const action of ['manual', 'robot']) {
      const button = app.get(`[data-ui="agv.owner.${action}"]`);
      expect(button.element.disabled).toBe(true);
      await button.trigger('click');
    }
  }
  expect(calls.some(([, options]) => options.body && JSON.parse(options.body).action === 'claim_owner')).toBe(false);
});

const confirmed = (stop_id, sequence) => ({ executor_link: true, connection_id: 1, sequence,
  stop_unconfirmed: false, executor_stop: { stop_id, confirmed: true, stop_proof: 'feedback' } });
it('accepts the first matching status on Teaching while the AGV Stop reply is pending', async () => {
  let fail, poll;
  const stop = vi.fn(() => new Promise((_, reject) => { fail = reject; }));
  await openStation(false, stop, 'teaching', new Promise(resolve => { poll = resolve; }));
  await navigate('agv');
  await escape();
  await navigate('teaching');
  const [[id]] = stop.mock.calls;
  expect(id).toBeTruthy();
  poll(confirmed(id, 1));
  await flushPromises();
  expect(app.get('#agv-stop-outcome').text()).toContain('Stopped status confirmed');
  fail(Error('Offline'));
  await flushPromises();
  expect(app.get('#agv-stop-outcome').text()).toContain('Stopped status confirmed');
});

it.each([['teaching', 'agv'], ['agv', 'teaching']])('retries a pending Stop from %s on %s', async (from, to) => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date', 'performance'] });
  let finish;
  const stop = vi.fn().mockImplementationOnce(id => new Promise(resolve => { finish = () => resolve(Response.json(confirmed(id, 2))); }))
    .mockRejectedValueOnce(Error('Offline'));
  const status = {};
  const calls = await openStation(false, stop, 'teaching', status);
  await navigate(from);
  await escape();
  await navigate(to);
  await vi.advanceTimersByTimeAsync(600);
  expect(app.get('#agv-stop').attributes('aria-busy')).toBe('true');
  await escape();
  expect(calls.filter(([path]) => path === '/api/agv').map(([, options]) => options.keepalive)).toEqual([true, true]);
  const [[first], [current]] = stop.mock.calls;
  expect(current).toBeTruthy();
  expect(first).not.toBe(current);
  finish();
  await flushPromises();
  Object.assign(status, confirmed(first, 3));
  await vi.advanceTimersByTimeAsync(600);
  expect(app.get('#agv-stop-outcome').text()).toContain('Stop is unconfirmed');
  expect(app.text()).not.toContain('The device reports confirm Stop');
  Object.assign(status, confirmed(current, 4));
  await vi.advanceTimersByTimeAsync(600);
  expect(app.get('#agv-stop-outcome').text()).toContain('Stopped status confirmed');
  expect(app.text()).toContain('The device reports confirm Stop');
});

it('warns on Teaching when the second Stop fails after a confirmed Stop', async () => {
  const stop = vi.fn().mockImplementationOnce(id => Response.json(confirmed(id, 2))).mockRejectedValue(Error('Offline'));
  await openStation(false, stop, 'teaching');
  await escape();
  expect(app.get('#agv-stop-outcome').text()).toContain('Stopped status confirmed');
  await escape();
  expect(app.get('#agv-stop-outcome').text()).toContain('Stop is unconfirmed');
  expect(app.text()).not.toContain('Stopped status confirmed');
  expect(app.text()).not.toContain('The device reports confirm Stop');
  await navigate('agv');
  await app.get('#agv-stop').trigger('click');
  await flushPromises();
  expect(stop).toHaveBeenCalledTimes(3);
  await navigate('teaching');
  expect(app.get('#agv-stop-outcome').text()).toContain('Stop is unconfirmed');
  expect(app.text()).not.toContain('Stopped status confirmed');
  expect(app.text()).not.toContain('The device reports confirm Stop');
});

it('sends transfer Stop once before status and keeps both priority requests alive while pending', async () => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date', 'performance'] });
  const calls = await openStation(false, () => new Promise(() => {}));
  expect(app.get('#agv-tank-transfer').isVisible()).toBe(true);
  await escape();
  expect(calls.filter(([path, options]) => path === '/station3/api/tank-transfer' &&
    options.body && JSON.parse(options.body).action === 'stop')).toHaveLength(1);
  await vi.advanceTimersByTimeAsync(600);
  await escape();
  expect(calls.filter(([path]) => path === '/api/agv').map(([, options]) => options.keepalive)).toEqual([true, true]);
});

it.each([false, true])('uses IPC simulation %s independently of AGV simulation', async simulation => {
  await openStation(simulation);
  await app.get('[data-ui="calibration.step.select"][data-ui-key="results"]').trigger("click");
  expect(app.text().includes('Simulate calibration')).toBe(simulation);
  expect((await import('./api')).simulationEnabled()).toBe(!simulation);
});

it('shows a lost station link on AGV and keeps priority Stop available', async () => {
  await openStation(false);
  await navigate('agv');
  const { request } = await import('@station/api');
  window.fetch.mockImplementationOnce(async () => Response.json({}, { status: 403 }));
  await expect(request('/api/status')).rejects.toMatchObject({ status: 403 });
  await flushPromises();
  expect(app.text()).toContain('The IPC is not connected. Check that it is on. Then reload the console.');
  expect(app.get('[data-ui="agv.stop"]').isVisible()).toBe(true);
});

it('clears Arm when Tool box loses the model between good polls', async () => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  const calls = await openStation(false, null, 'teaching', {}, { owner: {} });
  const { armed, setArm } = await import('@station/operatorArm');
  expect(app.find('#operator-arm').exists()).toBe(false); // Teaching on the IPC has no motion.
  setArm(true);
  await navigate('config');
  expect(armed.value).toBe(false);
  await vi.waitFor(() => expect(app.text()).toContain('Model unavailable.'));
  expect(app.find('iframe').exists()).toBe(false);
  await vi.advanceTimersByTimeAsync(1000);
  await flushPromises();
  const status = '/station3/api/status', model = '/station3/preview/ur10e-model.json';
  expect(calls.map(([path]) => path).filter(path => path === status || path === model)).toEqual([status, model, status]);
  await navigate('teaching');
  expect(armed.value).toBe(false);
  history.replaceState({}, '', '/');
});

it('keeps the pending Stop and routes inline editor Escape to priority and active job Stop', async () => {
  const stop = vi.fn(() => new Promise(() => {}));
  const calls = await openStation(false, stop, 'calibration', {}, {
    owner: { stop_targets: [{ kind: 'teacher', job_id: 'fixture' }] }, allow_manual: true,
  });
  const panel = app.get('[data-ui="safety.panel"]');
  await panel.get('#agv-stop').trigger('click');
  vi.stubGlobal('crypto', webcrypto);
  const web = '../../../calibration/src/anodizing-modules/vendor/ur10e-handeye/src/ur_handeye/web/';
  vi.stubGlobal('operatorFetch', async (path, options) => path.includes('/preview/')
    ? new Response(readFileSync(web + path.split('/').pop())) : fetch(path, options));
  await navigate('config');
  const host = app.get('[data-ui="boxes.editor"]').element;
  expect(panel.get('#agv-stop').attributes('aria-busy')).toBe('true');
  for (const count of [2, 3]) {
    if (count === 3) await vi.waitFor(() => expect(host.shadowRoot?.getElementById('pose-read')?.disabled).toBe(true), { timeout: 4000 });
    const target = count === 2 ? host : host.shadowRoot.getElementById('length');
    for (const repeat of [false, true]) target.dispatchEvent(new KeyboardEvent('keydown',
      { key: 'Escape', repeat, bubbles: true, composed: true, cancelable: true }));
    await flushPromises();
    expect(stop).toHaveBeenCalledTimes(count);
  }
  expect(calls.filter(([path]) => path === '/station3/api/teacher-control')
    .map(([, options]) => JSON.parse(options.body))).toEqual(Array(2).fill({ job_id: 'fixture', action: 'stop' }));
  expect(panel.get('#agv-stop').isVisible()).toBe(true);
  expect(panel.get('#agv-stop').attributes('aria-busy')).toBe('true');
  history.replaceState({}, '', '/');
});

it('shows the shared loop in Pick/place and sends Escape through priority Stop without another Arm', async () => {
  const calls = await openStation(false, null, 'calibration', {
    job_gateway: true, loop_available: true, module_arm_enrolled: true, owner: 'dev-console-robot',
    pick_place_loop: { job_id: 'loop-shared', params: { project: 'Left', place_project: 'Right',
      station_a: 2, station_b: 3, tank_a: 7, tank_b: 8, transfers: 2 },
      job: { state: 'running', checkpoint: { loop: { source: 'A', target: 'B', step: 'pick', completed: 0 } } } },
  });
  await navigate('pick-place');
  expect(app.get('.run-status').html()).toContain('loop-shared');
  await navigate('teaching');
  await navigate('pick-place');
  expect(app.get('.run-status').text()).toContain('Transfer 1 of 2. PICK at station 2 · Tank 7');
  await escape();
  const posts = calls.filter(([, options]) => options.body).map(([path, options]) => [path, JSON.parse(options.body)]);
  expect(posts.filter(([, body]) => body.command === 'stop')).toEqual([['/api/agv', expect.objectContaining({action:'send'})]]);
  expect(posts.some(([, body]) => ['claim_owner', 'arm'].includes(body.action))).toBe(false);
});

import PickPlacePage from '@station/PickPlacePage.vue';
import { useTankTransfer } from '@station/useTankTransfer';

it('allows only a read-only role check without Arm', async () => {
  const calls = [];
  localStorage.setItem('operator-tab.pick-place','single');
  localStorage.setItem('ano-pick-place-form',JSON.stringify({project:'test'}));
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('fetch', vi.fn(async (path, options) => {
    if (options?.body) calls.push(JSON.parse(options.body));
    return {ok:true, json:async()=>({})};
  }));
  app = mount(PickPlacePage, {props:{owner:{},transfer:useTankTransfer(()=>false)},
    global:{plugins:[OpenVue,ConfirmationService,ToastService]}});
  await flushPromises();
  const check = () => app.get('[data-ui="pick.single.prepare"]').trigger('click');
  await check();
  await flushPromises();
  expect(calls).toMatchObject([{action:'prepare',reuse_taught_offset:true}]);
  expect(app.get('[data-ui="pick.single.action"]').element.disabled).toBe(true);
});

it('shows the protective stop and the pendant step on Pick/place', async () => {
  await openStation(false, null, 'teaching', {
    executor_link: true, stop_unconfirmed: true,
    executor_stop: { confirmed: false, trigger: { code: 'ur_protective_stop', station: 2 } },
  });
  await navigate('pick-place');
  const alarms = app.get('#agv-alarms').text();
  expect(alarms).toContain('UR10e protective stop');
  expect(alarms).toContain('pendant');
});

it('drops the last payload when IPC status goes stale', async () => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  let sequence = 0, age = 0;
  const payload = [1.25, 10, -20, 55];
  openConsole(() => ({ executor_link: true, executor_reachable: true,
    connection_id: 1, sequence: ++sequence, ipc_status_age_s: age, arm_payload: payload }));
  await flushPromises();
  const shown = app.vm.$.provides.armPayload;
  expect(shown.value).toEqual(payload);
  age = 10;
  await vi.advanceTimersByTimeAsync(600);
  expect(shown.value).toBeNull();
});
