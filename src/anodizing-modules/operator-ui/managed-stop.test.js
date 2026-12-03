// @vitest-environment jsdom
import bridge from '../app/anodizing_web/web/operator-auth.js?raw';
import { afterEach, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import PrimeVue from 'primevue/config';
import ConfirmationService from 'primevue/confirmationservice';
import ToastService from 'primevue/toastservice';
import App from '../../../calibration/src/anodizing-modules/operator-ui/App.vue';

let app, listeners = [];
function installBridge() {
  const addWindow = window.addEventListener.bind(window);
  const addDocument = document.addEventListener.bind(document);
  vi.spyOn(window, 'addEventListener').mockImplementation((type, listener, options) => {
    listeners.push([window, type, listener, options]);
    addWindow(type, listener, options);
  });
  vi.spyOn(document, 'addEventListener').mockImplementation((type, listener, options) => {
    listeners.push([document, type, listener, options]);
    addDocument(type, listener, options);
  });
  window.eval(bridge);
}
afterEach(() => {
  app?.unmount(); app = null;
  for (const [target, type, listener, options] of listeners) target.removeEventListener(type, listener, options);
  listeners = [];
  vi.restoreAllMocks(); vi.unstubAllGlobals(); history.replaceState({}, '', '/');
});

it.each(['/calibration', '/teaching', '/pick-place'])('Escape sends one priority Stop on %s when status is pending or empty', async path => {
  history.replaceState({}, '', path);
  document.head.innerHTML = '<meta name="module-token" content="">';
  document.body.innerHTML = '<button id="gateway-stop"></button><output id="gateway-stop-status"></output>';
  let resolveStatus;
  const status = new Promise(resolve => { resolveStatus = resolve; });
  const calls = [];
  window.fetch = vi.fn(async (url, options = {}) => {
    calls.push([url, options]);
    if (url === '/api/status') return status;
    return new Response(JSON.stringify({ stop_unconfirmed: false }), { status: 200 });
  });
  installBridge();
  document.dispatchEvent(new Event('DOMContentLoaded'));
  app = mount(App, { attachTo: document.body, global: { plugins: [PrimeVue, ConfirmationService, ToastService], stubs: { CalibrationPage: true, TeacherPage: true, PickPlacePage: true } } });
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', repeat: true }));
  await flushPromises();
  expect(calls.filter(([url]) => url === '/api/agv')).toHaveLength(1);
  expect(JSON.parse(calls.find(([url]) => url === '/api/agv')[1].body)).toMatchObject({ action: 'send', command: 'stop' });
  expect(calls.find(([url]) => url === '/api/agv')[1].headers['X-Operator-Enrollment']).toBeUndefined();
  resolveStatus(new Response(JSON.stringify({ owner: { stop_targets: [] } }), { status: 200 }));
  await flushPromises();
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
  await flushPromises();
  expect(calls.filter(([url]) => url === '/api/agv')).toHaveLength(2);
});

it.each([
  ['/calibration', 'calibration', '/api/calibration-control'],
  ['/teaching', 'teacher', '/api/teacher-control'],
  ['/pick-place', 'manual', '/api/manual-control'],
])('Escape sends one AGV Stop during an active job on %s', async (path, kind, endpoint) => {
  history.replaceState({}, '', path);
  document.head.innerHTML = '<meta name="module-token" content="">';
  document.body.innerHTML = '<button id="gateway-stop"></button><output id="gateway-stop-status"></output>';
  const calls = [];
  window.fetch = vi.fn(async (url, options = {}) => {
    calls.push([url, options]);
    const body = url === '/api/status' ? { owner: { stop_targets: [{ kind, job_id: 'fixture' }] } } : { stop_unconfirmed: false };
    return new Response(JSON.stringify(body), { status: 200 });
  });
  installBridge();
  document.dispatchEvent(new Event('DOMContentLoaded'));
  app = mount(App, { attachTo: document.body, global: { plugins: [PrimeVue, ConfirmationService, ToastService], stubs: { CalibrationPage: true, TeacherPage: true, PickPlacePage: true } } });
  await flushPromises();
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', repeat: true }));
  await flushPromises();
  const stops = calls.filter(([url, options]) => options.method === 'POST' && ['/api/agv', '/api/calibration-control', '/api/teacher-control', '/api/manual-control'].includes(url));
  expect(stops).toHaveLength(1);
  expect(stops[0][0]).toBe('/api/agv');
  expect(JSON.parse(stops[0][1].body)).toMatchObject({ action: 'send', command: 'stop' });
  await app.get('#agv-stop-' + kind).trigger('click');
  await flushPromises();
  const jobStops = calls.filter(([url]) => url === endpoint);
  expect(jobStops).toHaveLength(1);
  expect(JSON.parse(jobStops[0][1].body)).toMatchObject({ action: 'stop', job_id: 'fixture' });
});

it('shows an unconfirmed active-job Stop while keeping the HTTP response readable', async () => {
  history.replaceState({}, '', '/teaching');
  document.head.innerHTML = '<meta name="module-token" content="">';
  document.body.innerHTML = '<button id="gateway-stop"></button><output id="gateway-stop-status"></output>';
  const calls = [];
  window.fetch = vi.fn(async (url, options = {}) => {
    calls.push([url, options]);
    const body = url === '/api/status' ? { owner: { stop_targets: [{ kind: 'teacher', job_id: 'fixture' }] } } : { stop_unconfirmed: true };
    return new Response(JSON.stringify(body), { status: 200 });
  });
  installBridge();
  document.dispatchEvent(new Event('DOMContentLoaded'));
  const response = await window.fetch('/api/teacher-control', { method: 'POST', body: JSON.stringify({ action: 'stop' }) });
  expect(response.ok).toBe(false);
  expect(await response.json()).toMatchObject({ stop_unconfirmed: true });
  app = mount(App, { attachTo: document.body, global: { plugins: [PrimeVue, ConfirmationService, ToastService], stubs: { CalibrationPage: true, TeacherPage: true, PickPlacePage: true } } });
  await flushPromises();
  await app.get('#agv-stop-teacher').trigger('click');
  await flushPromises();
  expect(calls.filter(([url]) => url === '/api/agv')).toHaveLength(0);
  expect(calls.filter(([url]) => url === '/api/teacher-control')).toHaveLength(2);
  expect(app.text()).toMatch(/Stop unconfirmed/i);
  expect(app.text()).not.toContain('Stop requested. Check the robot.');
});
