// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import OpenVue from 'openvue/config';
import PowerCard from './PowerCard.vue';

let app;
afterEach(() => { app?.unmount(); vi.unstubAllGlobals(); vi.useRealTimers(); });

async function open(state, props = {}, answer = () => ({ ok: true, status: 200, json: async () => ({}) })) {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  document.head.innerHTML = '<meta name="module-token" content="fixture">';
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('fetch', vi.fn(async (path, options) => options.body ? answer(JSON.parse(options.body))
    : { ok: Boolean(state), status: state ? 200 : 503, json: async () => state ?? { error: 'UR10e status is unavailable.' } }));
  app = mount(PowerCard, { props, attachTo: document.body, global: { plugins: [OpenVue] } });
  await flushPromises();
}
const button = action => app.get('#agv-power-' + action);
const enabled = () => ['arm_on', 'arm_brakes', 'arm_off', 'ur_off', 'ipc_off'].filter(action => !button(action).element.disabled);
const sent = () => fetch.mock.calls.filter(([, options]) => options.body).map(([path, options]) => [path, JSON.parse(options.body)]);
const idle = { text: 'Arm on, brakes locked', mode: 'IDLE', program_state: 'STOPPED', reason: '',
  actions: ['arm_brakes', 'arm_off', 'ur_off', 'ipc_off'] };

it('shows the UR10e state and enables only the possible buttons', async () => {
  await open(idle);
  expect(app.text()).toContain('UR10e: Arm on, brakes locked');
  expect(enabled()).toEqual(idle.actions);
  await button('arm_off').trigger('click');
  expect(sent()).toEqual([['/api/ur-power', { action: 'arm_off' }]]);
});

it.each([['arm_brakes', 'Keep clear of the arm'], ['ur_off', 'Only the pendant'], ['ipc_off', 'turn off the AGV']])(
  'asks once before %s', async (action, text) => {
    await open(idle);
    await button(action).trigger('click');
    expect(sent()).toEqual([]);
    expect(app.get('[data-ui="agv.power.review"]').text()).toContain(text);
    await button('cancel').trigger('click');
    expect(app.find('[data-ui="agv.power.review"]').exists()).toBe(false);
    await button(action).trigger('click');
    await button('confirm').trigger('click');
    expect(sent()).toEqual([['/api/ur-power', { action }]]);
  });

it('shows the reason of the IPC and of a refusal', async () => {
  const reason = 'Set the UR10e to Remote on the pendant.';
  await open({ ...idle, reason, actions: ['ur_off', 'ipc_off'] }, {}, () => ({ ok: false, status: 400, json: async () => ({ error: 'Disarm first.' }) }));
  expect(app.get('#agv-power-note').text()).toBe(reason);
  await button('ipc_off').trigger('click');
  await button('confirm').trigger('click');
  await flushPromises();
  expect(app.get('#agv-power-note').text()).toBe('Disarm first.');
});

it.each([[null, {}, 'No power report. Check the IPC link.'], [idle, { readOnly: true }, 'Select Sign in']])(
  'locks every button without data or enrollment', async (state, props, note) => {
    await open(state, props);
    expect(enabled()).toEqual([]);
    expect(app.get('#agv-power-note').text()).toContain(note);
  });
