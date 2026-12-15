// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import OpenVue from 'openvue/config';
import ConfirmationService from 'openvue/confirmationservice';
import ToastService from 'openvue/toastservice';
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

it('shows dev bypass unknown beside Stop when the first AGV status request fails', async () => {
  openConsole(() => { throw new Error('Service unavailable'); });
  await flushPromises();
  expect(app.get('[data-ui="agv.stop"]').isVisible()).toBe(true);
  expect(app.get('#dev-pose-bypass').text()).toBe('Dev bypass unknown');
});

it('keeps dev bypass unknown beside Stop after the first local status reply without an IPC link', async () => {
  openConsole(() => ({ connection_id: 0, sequence: 1 }));
  expect(app.get('#dev-pose-bypass').text()).toBe('Dev bypass unknown');
  await flushPromises();
  expect(app.get('[data-ui="agv.stop"]').isVisible()).toBe(true);
  expect(app.get('#dev-pose-bypass').text()).toBe('Dev bypass unknown');
});

it('shows the fresh dev bypass sample while the line link alert still reports loss', async () => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  let sequence = 0;
  openConsole(path => ({
    executor_link: true, connection_id: 1, sequence: path.includes('cached') ? ++sequence : sequence,
    executor_reachable: sequence > 1, dev_pose_bypass_age_s: 0,
    dev_pose_bypass: { enabled: true, revision: 1, reason: 'request' },
  }), { state: 'lost' });
  await flushPromises();
  expect(app.get('#dev-pose-bypass').text()).toBe('Dev bypass unknown');
  await vi.advanceTimersByTimeAsync(600);
  expect(app.get('.line-link-alert').text()).toContain('AGV link lost');
  expect(app.get('#dev-pose-bypass').text()).toContain('Dev bypass ON');
});

it('shows fresh dev bypass status after a console restart and rejects a late pre-restart reply', async () => {
  vi.useFakeTimers({ toFake: ['performance', 'Date', 'setInterval', 'clearInterval'] });
  const before = { executor_link: true, executor_reachable: true,
    executor_boot: 'same-ipc', console_instance: 'first', connection_id: 2, sequence: 40, dev_pose_bypass_age_s: 2.7,
    dev_pose_bypass: { enabled: false, revision: 0, reason: 'startup' } };
  let releasePorts, snapshot = before;
  openConsole(path => path === '/api/agv?ports=1' ? new Promise(resolve => { releasePorts = resolve; }) : snapshot);
  await flushPromises();
  const banner = () => app.get('#dev-pose-bypass').text();
  expect(banner()).toBe('Dev bypass OFF');
  await vi.advanceTimersByTimeAsync(400);
  expect(banner()).toBe('Dev bypass unknown');
  snapshot = { ...before, console_instance: 'second', connection_id: 1, sequence: 3, dev_pose_bypass_age_s: 0,
    dev_pose_bypass: { enabled: true, revision: 1, reason: 'request' } };
  await vi.advanceTimersByTimeAsync(200);
  expect(banner()).toContain('Dev bypass ON');
  releasePorts({ ...before, sequence: 41, dev_pose_bypass_age_s: 0 });
  await flushPromises();
  expect(banner()).toContain('Dev bypass ON');
});
