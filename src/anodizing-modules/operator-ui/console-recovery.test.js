// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import OpenVue from 'openvue/config';
import Stage from './Stage.vue';
import PickLoop from './PickLoop.vue';
import AgvBluetooth from './AgvBluetooth.vue';
import { indicatorModels, stopReason } from '../app/anodizing_web/agv_assets/indicators.mjs';

vi.mock('@station/api', () => ({ request: async () => ({ projects: [] }) }));
let panel;
beforeEach(() => vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} })));
afterEach(() => { panel?.unmount(); vi.useRealTimers(); vi.unstubAllGlobals(); });
function show(component, props = {}) {
  panel = mount(component, { props, global: { plugins: [OpenVue] } });
}

it('keeps the transfer count when the operator returns to Pick/place', async () => {
  const props = { agv: { state: {} }, draft: {} };
  show(PickLoop, props);
  const count = '[data-ui="loop.transfers"]';
  await panel.get(count).setValue('8');
  panel.unmount();
  show(PickLoop, props);
  expect(panel.get(count).element.value).toBe('8');
});

it('shows the failed camera check for the skipped station', () => {
  const station_errors = [{ project: 'Left', station: 7, reason: 'No arm reference' }];
  show(PickLoop, { agv: { state: { executor_health: { station_errors } } } });
  for (const value of ['Left', '7', 'No arm reference']) expect(panel.text()).toContain(value);
});

it('shows a missing stage service before Start', async () => {
  show(Stage, { ready: true, available: false });
  await panel.get('[data-ui="stage.panel"]').trigger('click');
  expect(panel.text()).toMatch(/stage service.*unavailable/i);
  expect(panel.find('[data-ui="stage.start"]:enabled').exists()).toBe(false);
});

it('clears a Bluetooth status error after the next good read', async () => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  vi.stubGlobal('fetch', vi.fn().mockRejectedValueOnce(new Error()).mockResolvedValue({ ok: true, json: async () => ({}) }));
  show(AgvBluetooth);
  await flushPromises();
  expect(panel.text()).toContain('Read Bluetooth page status refused');
  await vi.advanceTimersByTimeAsync(4000);
  await flushPromises();
  expect(panel.text()).not.toContain('Read Bluetooth page status refused');
});

it('shows each robot Stop reason and removes the duplicate lease row', () => {
  for (const [code, reason] of Object.entries({ ur_emergency_stop: 'UR10e emergency stop',
    ur_protective_stop: 'UR10e protective stop', ur_feedback_lost: 'UR10e safety feedback lost' }))
    expect(stopReason({ code })).toBe(reason);
  expect(indicatorModels({}, null, null, 0)).not.toHaveProperty('heartbeat');
});
