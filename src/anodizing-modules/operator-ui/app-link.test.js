// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import PrimeVue from 'primevue/config';
import ConfirmationService from 'primevue/confirmationservice';
import ToastService from 'primevue/toastservice';
import App from './App.vue';

let app;
afterEach(() => { app?.unmount(); vi.unstubAllGlobals(); });
it('shows the AGV link loss diagnosis and recovery notice', async () => {
  let lineLink = { state: 'lost', since: new Date().toISOString(), hint: 'Check the line connection.' };
  document.head.innerHTML = '<meta name="module-token" content="fixture"><meta name="module-simulation" content="off">';
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('fetch', vi.fn(async path => ({ ok: true, json: async () => path === '/api/operator-auth' ? {} : path === '/api/state' ? { agv: { connection_id: 1, sequence: 1 }, variables: [], line_link: lineLink } : { line_link: lineLink, connected: false, executor_link: true, log: [], results: {}, commands: [] } })));
  app = mount(App, { global: { plugins: [PrimeVue, ConfirmationService, ToastService] } });
  await flushPromises();
  expect(app.text()).toContain('AGV link lost');
  expect(app.text()).toContain('Check the line connection.');
  lineLink = { state: 'ok', since: new Date().toISOString() };
  await new Promise(resolve => setTimeout(resolve, 1200));
  await flushPromises();
  expect(app.text()).toContain('AGV link restored at');
});
